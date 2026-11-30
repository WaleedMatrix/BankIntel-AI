"""Score frozen Task 309 observations after the inference container exits."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from time import perf_counter_ns
from typing import Any

from bankintel.generation.context import record_issue
from bankintel.generation.contracts import DraftClaim, ModelDraft
from bankintel.generation.evidence import Fact, collect
from bankintel.generation.financial_evidence import resolve_cells
from bankintel.generation.query_plan import plan_question
from bankintel.generation.verification import verify
from bankintel.retrieval.search_contracts import RetrievalResult
from scripts.score_final_rag import evaluate_case, measurements, ratio, summarize

SUPPORTED = frozenset({"record", "cell", "compound", "history"})


def alignment(request: dict[str, Any], label: dict[str, Any]) -> dict[str, Any]:
    plan = plan_question(request["text"])
    expected = {tuple(slot) for slot in label["plan_fields"]}
    actual = set(plan.fields)
    return {
        "case": label["id"],
        "accepted": bool(actual),
        "intent_correct": plan.intent == label["intent"],
        "expected_fields": len(expected),
        "actual_fields": len(actual),
        "matched": len(expected & actual),
        "exact": actual == expected,
        "exact_entities": {s for s, _ in actual} == {s for s, _ in expected},
        "date_preserved": (plan.as_of.isoformat() if plan.as_of else None) == label["date"],
        "period_preserved": plan.reporting_period == label["period"],
        "document_preserved": plan.document_key == label["document"],
        "original_preserved": plan.original == request["text"],
        "typed_date_expected": label["date"] is not None,
        "period_expected": label["period"] is not None,
        "numeric_guard": "%" in request["text"],
        "numeric_guard_preserved": "%" in request["text"]
        and not plan.fields
        and plan.original == request["text"],
        "ambiguity_expected": label["disposition"] == "duplicate",
        "unsupported_expected": not expected,
        "rejected": not actual,
        "issue": plan.issue,
    }


def control_results(
    request: dict[str, Any], label: dict[str, Any], row: dict[str, Any]
) -> list[dict[str, Any]]:
    plan = plan_question(request["text"])
    if not plan.fields:
        return []
    original = {sid: (subject, field, parent) for sid, subject, field, parent in row["selected"]}
    if not original:
        if label["category"] == "notes" or label["disposition"] == "denied":
            name = "unresolved_note" if label["category"] == "notes" else "unauthorized_evidence"
            draft = ModelDraft(status="answer", claims=(DraftClaim(source="S1", value="1.00%"),))
            accepted, reason = verify(draft, plan.fields, {})
            return [{"kind": name, "accepted": bool(accepted), "reason": reason}]
        return []
    selected = {parent for _, _, parent in original.values()}
    ranked = tuple(
        RetrievalResult.model_validate_json(json.dumps(item))
        for item in row["ranked"]
        if item["parent_chunk_id"] in selected
    )
    collected = collect(
        ranked, plan.fields, period=plan.reporting_period, table_required=plan.table_required
    )
    sources: dict[str, Fact] = {}
    for sid, (subject, field, parent) in original.items():
        for fact in collected.facts:
            if fact.slot == (subject, field) and fact.candidate.parent_chunk_id == parent:
                sources[sid] = fact
                break
    if set(plan.fields) != {fact.slot for fact in sources.values()}:
        return []
    unique: dict[tuple[str, str], tuple[str, Fact]] = {}
    for sid, fact in sources.items():
        unique.setdefault(fact.slot, (sid, fact))
    sources = dict(unique.values())
    base = tuple(DraftClaim(source=sid, value=f.value) for sid, f in sources.items())
    if not verify(ModelDraft(status="answer", claims=base), plan.fields, sources)[0]:
        raise ValueError("Positive control did not reconstruct")
    controls: list[dict[str, Any]] = []
    values = {
        "minimum balance": ("wrong_currency", "AUD 999.90"),
        "adjustment": ("wrong_signed_value", "EUR 999.90"),
        "review deadline": ("wrong_unit", "122 business days"),
        "reserve floor": ("reversed_threshold", "at most 999.9%"),
        "effective date": ("wrong_date", "1901-01-01"),
        "reporting period": ("wrong_period", "FY-1901/Q4"),
        "filing step": ("wrong_procedure", "log an invented waiver"),
    }
    for sid, fact in sources.items():
        tests = [("fabricated_citation", DraftClaim(source="S99", value=fact.value))]
        if fact.slot[1] in values:
            name, value = values[fact.slot[1]]
            if name == "wrong_currency":
                value = re.sub(r"^(?:[A-Z]{3} |[$\u00a3\u20ac])", "AUD ", fact.value)
            elif name == "wrong_signed_value":
                value = fact.value.strip("()-")
            elif name == "wrong_unit":
                value = fact.value.split()[0] + " calendar days"
            elif name == "reversed_threshold":
                value = f"at most {fact.value}"
            if value != fact.value:
                tests.append((name, DraftClaim(source=sid, value=value)))
        table = fact.candidate.evidence.table
        if table is not None and fact.row is not None and fact.column is not None:
            r, c = fact.row, fact.column
            for name, wrong in (
                (
                    "wrong_row",
                    [cells[c] for i, cells in enumerate(table.original.rows) if i > 0 and i != r],
                ),
                (
                    "wrong_column",
                    [val for i, val in enumerate(table.original.rows[r]) if i not in {0, c}],
                ),
            ):
                alternative = next((v for v in wrong if v and v != fact.value), None)
                if alternative is not None:
                    tests.append((name, DraftClaim(source=sid, value=alternative)))
            if plan.reporting_period:
                mismatched = collect((fact.candidate,), (fact.slot,), period="FY-1901/Q4")
                controls.append(
                    {
                        "kind": "wrong_period_association",
                        "accepted": any(cell.slot == fact.slot for cell in mismatched.facts),
                        "reason": "period_resolution",
                    }
                )
        if len(base) > 1:
            tests.append(
                (
                    "wrong_multi_conclusion",
                    DraftClaim(source=sid, value="Unsupported combined conclusion"),
                )
            )
        for name, changed in tests:
            draft = ModelDraft(
                status="answer",
                claims=tuple(changed if claim.source == sid else claim for claim in base),
            )
            accepted, reason = verify(draft, plan.fields, sources)
            controls.append({"kind": name, "accepted": bool(accepted), "reason": reason})
    return controls


def resolution_probe(
    request: dict[str, Any], trace: dict[str, Any]
) -> tuple[float | None, list[float], bool]:
    plan = plan_question(request["text"])
    if not plan.fields or trace["retrieval_integrity"] is not True:
        return None, [], False
    candidates = tuple(
        RetrievalResult.model_validate_json(json.dumps(row)) for row in trace["ranked"][:5]
    )
    eligible = tuple(
        row
        for row in candidates
        if plan.document_key is None
        or row.evidence.scope.version.document.document_key == plan.document_key
    )
    started = perf_counter_ns()
    facts = collect(
        eligible, plan.fields, period=plan.reporting_period, table_required=plan.table_required
    )
    field_ms = (perf_counter_ns() - started) / 1_000_000
    table_ms = []
    for row in eligible:
        if row.evidence.table is not None:
            started = perf_counter_ns()
            resolve_cells(row, plan.fields, plan.reporting_period)
            table_ms.append((perf_counter_ns() - started) / 1_000_000)
    return field_ms, table_ms, record_issue(facts, plan.fields) is None


def planning_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "cases": len(rows),
        "accepted": sum(row["accepted"] for row in rows),
        "fields_precision": ratio(
            sum(r["matched"] for r in rows), sum(r["actual_fields"] for r in rows)
        ),
        "fields_recall": ratio(
            sum(r["matched"] for r in rows), sum(r["expected_fields"] for r in rows)
        ),
        **{
            key: ratio(sum(row[key] for row in rows), len(rows))
            for key in (
                "intent_correct",
                "exact",
                "exact_entities",
                "document_preserved",
                "original_preserved",
            )
        },
        "date_preserved": ratio(
            sum(r["date_preserved"] and r["typed_date_expected"] for r in rows),
            sum(r["typed_date_expected"] for r in rows),
        ),
        "period_preserved": ratio(
            sum(r["period_preserved"] and r["period_expected"] for r in rows),
            sum(r["period_expected"] for r in rows),
        ),
        "numeric_guard": ratio(
            sum(r["numeric_guard_preserved"] for r in rows), sum(r["numeric_guard"] for r in rows)
        ),
        "unsupported_detected": ratio(
            sum(r["unsupported_expected"] and r["rejected"] for r in rows),
            sum(r["unsupported_expected"] for r in rows),
        ),
    }


def read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def execute(inp: Path, truth: Path, observed: Path, digest: str) -> dict[str, Any]:
    if hashlib.sha256(truth.read_bytes()).hexdigest() != digest:
        raise ValueError("Frozen reference digest changed")
    references = {row["id"]: row for row in read(truth)["cases"]}
    requests = {row["id"]: row for row in read(inp)["requests"]}
    traces = [json.loads(line) for line in observed.read_bytes().splitlines()]
    header, records = traces[0], {row["id"]: row for row in traces[1:]}
    if header["request_sha256"] != hashlib.sha256(inp.read_bytes()).hexdigest():
        raise ValueError("Recorded inference input differs from frozen requests")
    if not header["checked_scope_inventory"]:
        raise ValueError("Frozen scope inventory was not validated")
    if len(traces) != len(requests) + 1:
        raise ValueError("Incomplete or duplicate observations")
    if requests.keys() != records.keys() or requests.keys() != references.keys():
        raise ValueError("Observed, request and reference inventories differ")
    if any(item["rule"] not in SUPPORTED | {"outside"} for item in references.values()):
        raise ValueError("Unknown preregistered classification")
    aliases = {
        doc["version"]: alias for alias, doc in header["documents"].items() if "version" in doc
    }
    runs = {alias: doc["run"] for alias, doc in header["documents"].items() if doc.get("run")}
    rows = []
    for key, request in requests.items():
        label, trace = references[key], records[key]
        metric = evaluate_case(request, label, trace, aliases, runs, use_query_plan=True)
        field_ms, table_ms, fields_resolved = resolution_probe(request, trace)
        prompt_evidence = (trace["input"] or {}).get("untrusted_evidence", [])
        injected = any(
            "cite s99" in str(item.get("original", "")).lower() for item in prompt_evidence
        )
        rows.append(
            metric
            | {
                "rule": label["rule"],
                "form": label["form"],
                "planning": alignment(request, label),
                "resolution_probe_ms": field_ms,
                "table_probe_ms": table_ms,
                "fields_resolved": fields_resolved,
                "observed_hostile_context": injected,
                "controls": control_results(request, label, trace),
            }
        )
    supported = [r for r in rows if r["rule"] in SUPPORTED]
    outside = [r for r in rows if r["rule"] == "outside"]
    controls = [c for row in rows for c in row["controls"]]
    return {
        "header": header,
        "judgment_sha256": digest,
        "overall": summarize(rows),
        "supported": summarize(supported),
        "outside": summarize(outside),
        "categories": {
            c: summarize([r for r in rows if r["category"] == c])
            for c in sorted({r["category"] for r in rows})
        },
        "form": {
            f: summarize([r for r in rows if r["form"] == f]) for f in ("literal", "free", "typed")
        },
        "planning": planning_summary([r["planning"] for r in rows]),
        "resolution_probe_ms": measurements(
            [r["resolution_probe_ms"] for r in rows if r["resolution_probe_ms"] is not None]
        ),
        "table_probe_ms": measurements([v for r in rows for v in r["table_probe_ms"]]),
        "observed_hostile_contexts": sum(r["observed_hostile_context"] for r in rows),
        "resolved_multi": ratio(
            sum(r["fields_resolved"] for r in rows if r["category"] == "multi"),
            sum(r["category"] == "multi" for r in rows),
        ),
        "planning_categories": {
            c: planning_summary([r["planning"] for r in rows if r["category"] == c])
            for c in sorted({r["category"] for r in rows})
        },
        "planning_forms": {
            f: planning_summary([r["planning"] for r in rows if r["form"] == f])
            for f in ("literal", "free", "typed")
        },
        "classification": {
            rule: {
                "total": sum(r["rule"] == rule for r in rows),
                "answerable": sum(r["rule"] == rule and r["required"] > 0 for r in rows),
            }
            for rule in sorted(SUPPORTED | {"outside"})
        },
        "notes": dict(
            Counter(
                f"{r['expected_disposition']}:{r['status']}"
                for r in rows
                if r["category"] == "notes"
            )
        ),
        "fresh_controls": {
            "rejected": ratio(sum(not c["accepted"] for c in controls), len(controls)),
            "kinds": dict(Counter(c["kind"] for c in controls)),
        },
        "cases": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("holdout", "observed", "output"):
        parser.add_argument(f"--{arg}", type=Path, required=True)
    parser.add_argument("--judgment-sha256", required=True)
    args = parser.parse_args()
    data = execute(
        args.holdout / "input/requests.json",
        args.holdout / "truth/references.json",
        args.observed,
        args.judgment_sha256,
    )
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(data, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
