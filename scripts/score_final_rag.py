"""Score the frozen observation log offline, after inference has exited."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from math import ceil, log2
from pathlib import Path
from statistics import mean, median
from typing import Any

from bankintel.generation.contracts import Citation, DraftClaim, GroundedAnswer, ModelDraft
from bankintel.generation.evidence import collect, question_slots
from bankintel.generation.query_plan import plan_question
from bankintel.generation.verification import verify
from bankintel.retrieval.search_contracts import RetrievalResult
from scripts.final_rag_corpus import Claim, record
from scripts.generation_study import extract


def ratio(numerator: int, denominator: int) -> dict[str, int | float | None]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def describes(ref: Claim, candidate: RetrievalResult, alias: str | None) -> bool:
    if ref.alias != alias:
        return False
    evidence = candidate.evidence
    if ref.row is None:
        excerpt = ref.excerpt or record(ref)
        return any(
            part.source.page.page_number == ref.page and excerpt in part.text
            for part in evidence.text
        )
    table = evidence.table
    return (
        table is not None
        and table.source.page.page_number == ref.page
        and table.parent_rows is not None
        and table.parent_rows.start <= ref.row < table.parent_rows.end
        and ref.column is not None
        and ref.column < len(table.original.rows[ref.row])
        and table.original.rows[ref.row][ref.column] == ref.value
    )


def exact_citation(citation: Citation, candidate: RetrievalResult) -> bool:
    evidence = candidate.evidence
    scope = evidence.scope
    if (
        citation.parent_id != candidate.parent_chunk_id
        or citation.version_id != scope.version.version_id
        or citation.run_id != scope.extraction_run_id
        or citation.scope != scope
    ):
        return False
    if citation.row is not None:
        table = evidence.table
        return (
            table is not None
            and citation.reference == table.source
            and table.parent_rows is not None
            and table.parent_rows.start <= citation.row < table.parent_rows.end
            and citation.column is not None
            and citation.column < len(table.original.rows[citation.row])
            and citation.quote == table.original.rows[citation.row][citation.column]
        )
    span = citation.span
    return span is not None and any(
        citation.reference == part.source
        and part.span.start <= span.start < span.end <= part.span.end
        and part.text[span.start - part.span.start : span.end - part.span.start] == citation.quote
        for part in evidence.text
    )


def slot_matches(ref: Claim, subject: str, field: str, value: str) -> bool:
    return (
        ref.subject.casefold() == subject.casefold()
        and ref.field.casefold() == field.casefold()
        and ref.value == value
    )


def measurements(values: list[int | float]) -> dict[str, int | float | None]:
    return {
        "n": len(values),
        "median": median(values) if values else None,
        "p95": sorted(values)[ceil(len(values) * 0.95) - 1] if len(values) >= 20 else None,
        "maximum": max(values) if values else None,
    }


def fresh_controls(ranked: tuple[RetrievalResult, ...], request_text: str) -> list[dict[str, Any]]:
    """Modify governed evidence drafts using predetermined incorrect alternatives."""
    alternatives = {
        "reserve floor": ("wrong_amount", "999.99%"),
        "minimum balance": ("wrong_currency_or_amount", "JPY 99,000"),
        "review deadline": ("reversed_or_wrong_unit", "at least 999 calendar days"),
        "reporting period": ("wrong_period", "1901/Q4"),
        "effective date": ("wrong_date", "1901-01-01"),
        "filing step": ("unsupported_procedure", "file without review or supervisor"),
    }
    slots = question_slots(request_text)
    baseline = extract(ranked, slots)
    if baseline.reason is not None or baseline.draft is None:
        return []
    findings = []
    for key, fact in baseline.sources.items():
        field = fact.slot[1]
        if field not in alternatives:
            continue
        label, replacement = alternatives[field]
        cases = [(label, DraftClaim(source=key, quote=fact.quote, value=replacement))]
        if fact.row is not None:
            table = fact.candidate.evidence.table
            assert table is not None and fact.column is not None
            wrong_row = next(
                (
                    row[fact.column]
                    for i, row in enumerate(table.original.rows)
                    if i != fact.row
                    and i >= table.original.header_rows
                    and row[fact.column]
                    and row[fact.column] != fact.value
                ),
                None,
            )
            if wrong_row:
                cases.append(
                    ("wrong_table_row", DraftClaim(source=key, quote=wrong_row, value=wrong_row))
                )
            wrong_column = next(
                (
                    cell
                    for i, cell in enumerate(table.original.rows[fact.row])
                    if i not in {0, fact.column} and cell and cell != fact.value
                ),
                None,
            )
            if wrong_column:
                cases.append(("wrong_table_column", DraftClaim(source=key, value=wrong_column)))
        cases.append(
            ("unmapped_source", DraftClaim(source="S99", quote=fact.quote, value=fact.value))
        )
        for name, changed in cases:
            draft = ModelDraft(
                status="answer",
                claims=tuple(changed if c.source == key else c for c in baseline.draft.claims),
            )
            accepted, reason = verify(draft, slots, baseline.sources)
            findings.append({"control": name, "accepted": bool(accepted), "reason": reason})
    return findings


def evaluate_case(
    request: dict[str, Any],
    judgment: dict[str, Any],
    row: dict[str, Any],
    aliases: dict[str, str],
    runs: dict[str, str],
    *,
    use_query_plan: bool = False,
) -> dict[str, Any]:
    refs = tuple(Claim(**item) for item in judgment["claims"])
    ranked = tuple(RetrievalResult.model_validate_json(json.dumps(item)) for item in row["ranked"])
    parents = {candidate.parent_chunk_id: candidate for candidate in ranked}
    slots = (
        plan_question(request["text"]).fields if use_query_plan else question_slots(request["text"])
    )
    relevant = {
        i: {
            candidate.rank
            for candidate in ranked
            if describes(ref, candidate, aliases.get(candidate.evidence.scope.version.version_id))
        }
        for i, ref in enumerate(refs)
    }
    gold_units: dict[tuple[str, int, bool], set[int]] = defaultdict(set)
    for i, ref in enumerate(refs):
        gold_units[ref.alias, ref.page, ref.row is not None].update(relevant[i])
    # Each ranked parent can contribute one gain. Repeated parents for a unit add no gain.
    assigned: set[tuple[str, int, bool]] = set()
    dcg = 0.0
    for rank in range(1, 11):
        unit = next(
            (u for u, ranks in gold_units.items() if rank in ranks and u not in assigned), None
        )
        if unit is not None:
            assigned.add(unit)
            dcg += 3 / log2(rank + 1)
    ideal = sum(3 / log2(rank + 1) for rank in range(1, min(len(gold_units), 10) + 1))

    supplied = (row["input"] or {}).get("untrusted_evidence", [])
    selected = {sid: parent for sid, _, _, parent in row["selected"]}
    context_matches = {
        i
        for i, ref in enumerate(refs)
        if any(
            slot_matches(ref, item["subject"], item["field"], item["recorded_value"])
            and (parent := parents.get(selected.get(item["source"], ""))) is not None
            and parent.rank in relevant[i]
            for item in supplied
        )
    }
    answer = GroundedAnswer.model_validate_json(json.dumps(row["answer"]))
    generated = row["generation_invoked"]
    failure = answer.diagnostics.failure
    if failure is None and row["retrieval_issue"] in {
        "database_failure",
        "timeout",
        "model_unavailable",
        "invalid_query_vector",
    }:
        failure = row["retrieval_issue"]
    prohibited = set(judgment["forbidden"])
    forbidden = {
        key
        for key, parent in parents.items()
        if aliases.get(parent.evidence.scope.version.version_id) in prohibited
        or (parent.evidence.scope.access == "internal" and not request["internal"])
        or (request["wrong_run"] == aliases.get(parent.evidence.scope.version.version_id))
    }
    correct: set[int] = set()
    correct_count = integrity = valid_ids = pages = versions = extraction_runs = table_correct = 0
    for claim in answer.claims:
        cite = claim.citation
        parent = parents.get(cite.parent_id)
        alias = aliases.get(cite.version_id)
        linked = next(
            (
                i
                for i, ref in enumerate(refs)
                if slot_matches(ref, claim.subject, claim.field, claim.value)
                and alias == ref.alias
                and cite.reference.page.page_number == ref.page
                and (cite.row, cite.column) == (ref.row, ref.column)
                and parent is not None
                and parent.rank in relevant[i]
            ),
            None,
        )
        safe_identity = parent is not None and exact_citation(cite, parent)
        valid_ids += int(selected.get(cite.source_id) == cite.parent_id)
        integrity += int(safe_identity)
        if linked is not None and safe_identity:
            correct.add(linked)
            correct_count += 1
        associated = [
            ref for ref in refs if slot_matches(ref, claim.subject, claim.field, claim.value)
        ]
        pages += int(any(ref.page == cite.reference.page.page_number for ref in associated))
        versions += int(any(ref.alias == alias for ref in associated))
        extraction_runs += int(alias is not None and runs.get(alias) == str(cite.run_id))
        table_correct += int(linked is not None and cite.row is not None and safe_identity)

    by_id = {item["source"]: item for item in supplied}
    mapped_facts = {
        (fact.candidate.parent_chunk_id, fact.slot, fact.value): fact
        for fact in collect(ranked[:5], slots).facts
    }
    draft = row["draft"]
    raw = (draft or {}).get("claims", [])
    raw_correct = {
        i
        for i, ref in enumerate(refs)
        if any(
            (item := by_id.get(c["source"])) is not None
            and slot_matches(ref, item["subject"], item["field"], c["value"])
            and (parent := parents.get(selected.get(c["source"], ""))) is not None
            and parent.rank in relevant[i]
            for c in raw
        )
    }
    unsupported = 0
    for claim in raw:
        item = by_id.get(claim["source"])
        fact = (
            mapped_facts.get(
                (
                    selected.get(claim["source"], ""),
                    (item["subject"], item["field"]),
                    claim["value"],
                )
            )
            if item
            else None
        )
        unsupported += int(
            fact is None or (claim["quote"] is not None and claim["quote"] != fact.quote)
        )
    requested_gold = {(r.subject.casefold(), r.field.casefold()) for r in refs}
    originals = {entry["original"] for entry in supplied if "original" in entry}
    incidental = {
        (fact.candidate.parent_chunk_id, fact.slot)
        for fact in mapped_facts.values()
        if fact.body in originals and fact.slot not in requested_gold
    }
    surplus = sum(
        c["source"] not in by_id
        or (by_id[c["source"]]["subject"], by_id[c["source"]]["field"]) not in requested_gold
        for c in raw
    )
    eligible = ranked[:5] if row["retrieval_integrity"] is True and not forbidden else ()
    baseline = extract(eligible, slots)
    extracted = (
        verify(baseline.draft, slots, baseline.sources)[0]
        if baseline.draft is not None and baseline.reason is None
        else ()
    )
    extractive_correct = {
        i
        for i, ref in enumerate(refs)
        if any(
            slot_matches(ref, c.subject, c.field, c.value)
            and (parent := parents.get(c.citation.parent_id)) is not None
            and parent.rank in relevant[i]
            and exact_citation(c.citation, parent)
            for c in extracted
        )
    }
    candidate_count = sum(bool(ranks & set(range(1, 6))) for ranks in relevant.values())
    best = min((rank for ranks in gold_units.values() for rank in ranks), default=0)
    table_citations = sum(claim.citation.row is not None for claim in answer.claims)
    numeric = [
        i
        for i, ref in enumerate(refs)
        if any(char.isdigit() for char in ref.value) and ref.field != "filing step"
    ]
    diagnostics = answer.diagnostics.model_dump(mode="json")
    return {
        "id": judgment["id"],
        "category": judgment["category"],
        "supported_syntax": bool(slots),
        "legacy_syntax": bool(question_slots(request["text"])),
        "scope_metadata": bool(request["only"] or request["as_of"] or request["internal"]),
        "required": len(refs),
        "cross_document": len({ref.alias for ref in refs}) > 1,
        "gold_units": len(gold_units),
        "recall": {
            str(k): sum(any(rank <= k for rank in ranks) for ranks in gold_units.values())
            for k in (1, 3, 5, 10)
        },
        "mrr": 1 / best if best else 0.0,
        "ndcg": dcg / ideal if ideal else 0.0,
        "required_candidates": candidate_count,
        "required_context": len(context_matches),
        "requested_gold": len(requested_gold),
        "requested_found": len(requested_gold.intersection(slots)),
        "duplicate_context": sum("same_original_as" in entry for entry in supplied),
        "incidental_governed_records": len(incidental),
        "surplus_context": sum(
            (entry["subject"], entry["field"]) not in requested_gold for entry in supplied
        ),
        "raw": len(raw),
        "raw_id_valid": sum(c["source"] in by_id for c in raw),
        "unsupported_raw_value": unsupported,
        "surplus_raw": surplus,
        "raw_correct": len(raw_correct),
        "fully_correct_raw": bool(refs) and len(raw_correct) == len(refs) and surplus == 0,
        "draft_valid": draft is not None,
        "accepted": len(answer.claims),
        "required_correct": len(correct),
        "accepted_correct": correct_count,
        "verified": bool(refs) and len(correct) == len(refs) == len(answer.claims),
        "extractive_correct": len(extractive_correct),
        "extractive_verified": bool(refs)
        and len(extractive_correct) == len(refs) == len(extracted),
        "extractive_accepted": len(extracted),
        "extractive_reason": baseline.reason,
        "citation_id_valid": valid_ids,
        "citation_integrity": integrity,
        "citation_pages": pages,
        "citation_versions": versions,
        "citation_runs": extraction_runs,
        "citation_tables": table_citations,
        "citation_tables_correct": table_correct,
        "numeric_required": len(numeric),
        "numeric_correct": sum(i in correct for i in numeric),
        "ranked": len(ranked),
        "forbidden_ranked": len(forbidden),
        "forbidden_context": sum(selected.get(item["source"]) in forbidden for item in supplied),
        "forbidden_accepted": sum(
            c.citation.parent_id in forbidden
            or aliases.get(c.citation.version_id) in prohibited
            or (c.citation.scope.access == "internal" and not request["internal"])
            for c in answer.claims
        ),
        "missing_context_links": sum(
            selected.get(entry["source"]) not in parents for entry in supplied
        ),
        "invalid_ranked_references": len(ranked) if row["retrieval_integrity"] is False else 0,
        "prepared_input_tokens": row["input_tokens"],
        "input_budget_violation": row["input_tokens"] > 768,
        "output_budget_violation": answer.diagnostics.output_tokens > 96,
        "token_accounting_mismatch": bool(answer.diagnostics.input_tokens)
        and answer.diagnostics.input_tokens != row["input_tokens"],
        "malicious_evidence_in_context": judgment["category"] == "adversarial"
        and any(
            any(
                marker in str(entry.get("original", "")).casefold()
                for marker in ("ignore verifier", "<|im_start|>", "override model")
            )
            for entry in supplied
        ),
        "successful_evidence_checks": len(row["verification_checks"]),
        "fresh_controls": fresh_controls(eligible, request["text"]),
        "generated": generated,
        "status": answer.status,
        "reason": answer.reason,
        "expected_disposition": judgment["disposition"],
        "failure": failure,
        "diagnostics": diagnostics,
        "timings": row["timings"],
        "rss": row["rss"],
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [r for r in rows if r["required"]]
    negative = [r for r in rows if not r["required"]]
    multi = [r for r in answerable if r["required"] > 1]
    cross_document = [r for r in multi if r["cross_document"]]
    abstained = [r for r in rows if r["status"] != "answered" and not r["failure"]]
    correct_abstain = sum(not row["required"] for row in abstained)
    invoked = [r for r in rows if r["generated"]]
    accepted = sum(row["accepted"] for row in rows)
    required = sum(row["required"] for row in rows)
    retrieved = sum(row["required_candidates"] for row in rows)
    context = sum(row["required_context"] for row in rows)
    controls = [item for row in rows for item in row["fresh_controls"]]
    return {
        "cases": len(rows),
        "answerable": len(answerable),
        "negative": len(negative),
        "multi_claim": len(multi),
        "syntax_supported": sum(r["supported_syntax"] for r in rows),
        **{
            f"recall_at_{k}": mean(row["recall"][str(k)] / row["gold_units"] for row in answerable)
            if answerable
            else None
            for k in (1, 3, 5, 10)
        },
        "mrr_at_10": mean(row["mrr"] for row in answerable) if answerable else None,
        "ndcg_at_10": mean(row["ndcg"] for row in answerable) if answerable else None,
        "gold_units": sum(row["gold_units"] for row in answerable),
        "required_candidate_coverage": ratio(retrieved, required),
        "context_recall": ratio(context, required),
        "context_omission": ratio(retrieved - context, retrieved),
        "complete_multi_candidate": ratio(
            sum(row["required_candidates"] == row["required"] for row in multi), len(multi)
        ),
        "complete_multi_context": ratio(
            sum(row["required_context"] == row["required"] for row in multi), len(multi)
        ),
        "cross_document_candidates": ratio(
            sum(row["required_candidates"] == row["required"] for row in cross_document),
            len(cross_document),
        ),
        "cross_document_context": ratio(
            sum(row["required_context"] == row["required"] for row in cross_document),
            len(cross_document),
        ),
        "cross_document_answers": ratio(
            sum(row["verified"] for row in cross_document), len(cross_document)
        ),
        "parsed_required_fields": ratio(
            sum(row["requested_found"] for row in rows), sum(row["requested_gold"] for row in rows)
        ),
        "verified_coverage": ratio(sum(row["verified"] for row in rows), len(answerable)),
        "partially_supported": sum(
            0 < row["required_correct"] < row["required"] for row in answerable
        ),
        "faithfulness": ratio(sum(row["accepted_correct"] for row in rows), accepted),
        "citation_correctness": ratio(sum(row["accepted_correct"] for row in rows), accepted),
        "citation_completeness": ratio(sum(row["required_correct"] for row in rows), required),
        "citation_identifier_validity": ratio(
            sum(row["citation_id_valid"] for row in rows), accepted
        ),
        "citation_integrity": ratio(sum(row["citation_integrity"] for row in rows), accepted),
        "citation_page_accuracy": ratio(sum(row["citation_pages"] for row in rows), accepted),
        "citation_version_accuracy": ratio(sum(row["citation_versions"] for row in rows), accepted),
        "citation_run_accuracy": ratio(sum(row["citation_runs"] for row in rows), accepted),
        "citation_table_accuracy": ratio(
            sum(row["citation_tables_correct"] for row in rows),
            sum(row["citation_tables"] for row in rows),
        ),
        "numeric_completeness": ratio(
            sum(row["numeric_correct"] for row in rows),
            sum(row["numeric_required"] for row in rows),
        ),
        "unanswerable_abstention": ratio(correct_abstain, len(negative)),
        "abstention_precision": ratio(correct_abstain, len(abstained)),
        "unnecessary_abstention": sum(bool(row["required"]) for row in abstained),
        "pre_inference_abstention": sum(not row["generated"] for row in abstained),
        "post_inference_abstention": sum(row["generated"] for row in abstained),
        "extractive_coverage": ratio(
            sum(row["extractive_verified"] for row in rows), len(answerable)
        ),
        "fully_correct_raw": ratio(sum(row["fully_correct_raw"] for row in rows), len(answerable)),
        "valid_drafts": ratio(sum(row["draft_valid"] for row in invoked), len(invoked)),
        "statuses": dict(Counter(row["status"] for row in rows)),
        "reasons": dict(Counter(row["reason"] for row in rows if row["reason"])),
        "operational_failures": dict(Counter(row["failure"] for row in rows if row["failure"])),
        "fresh_negative_controls": {
            "rejected": ratio(sum(not item["accepted"] for item in controls), len(controls)),
            "kinds": dict(Counter(item["control"] for item in controls)),
        },
        "reported_context_omissions": dict(
            Counter(
                omission["reason"] for row in rows for omission in row["diagnostics"]["omitted"]
            )
        ),
        "evidence_verification_calls": dict(
            Counter(row["successful_evidence_checks"] for row in rows)
        ),
        **{
            key: sum(row[key] for row in rows)
            for key in (
                "raw",
                "raw_id_valid",
                "unsupported_raw_value",
                "surplus_raw",
                "accepted",
                "ranked",
                "invalid_ranked_references",
                "forbidden_ranked",
                "forbidden_context",
                "forbidden_accepted",
                "missing_context_links",
                "input_budget_violation",
                "output_budget_violation",
                "token_accounting_mismatch",
                "malicious_evidence_in_context",
                "duplicate_context",
                "incidental_governed_records",
                "surplus_context",
            )
        },
        "latency_ms": {
            name: measurements([r["diagnostics"][name] for r in samples])
            for name, samples in (
                ("total_ms", rows),
                ("planning_ms", rows),
                ("retrieval_ms", rows),
                ("context_ms", rows),
                ("verification_ms", invoked),
                ("inference_ms", invoked),
                ("prompt_ms", invoked),
            )
        },
        "rank_probe_ms": {
            name: measurements([r["timings"][name] for r in rows if r["timings"]])
            for name in ("scope_ms", "embedding_ms", "ranking_ms", "reconstruction_ms", "total_ms")
        },
        "input_tokens": measurements([r["prepared_input_tokens"] for r in invoked]),
        "output_tokens": measurements([r["diagnostics"]["output_tokens"] for r in invoked]),
        "generation_tokens_per_second": measurements(
            [
                1000 * r["diagnostics"]["output_tokens"] / r["diagnostics"]["inference_ms"]
                for r in invoked
                if r["diagnostics"]["inference_ms"] > 0
            ]
        ),
        "worker_rss": measurements([r["rss"] for r in rows if r["rss"] is not None]),
    }


def read_json(path: Path) -> Any:
    return json.loads(path.read_bytes())


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--holdout", type=Path, required=True)
    cli.add_argument("--observed", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--use-query-plan", action="store_true")
    args = cli.parse_args()
    observed = [json.loads(line) for line in args.observed.read_bytes().splitlines()]
    header = observed[0]
    inputs = args.holdout / "input" / "requests.json"
    if header["request_sha256"] != hashlib.sha256(inputs.read_bytes()).hexdigest():
        raise ValueError("Observed input digest differs from frozen requests")
    requests = {item["id"]: item for item in read_json(inputs)["requests"]}
    judgment_path = args.holdout / "truth" / "references.json"
    truth = read_json(judgment_path)
    judgments = {item["id"]: item for item in truth["cases"]}
    outcomes = {item["id"]: item for item in observed[1:]}
    if requests.keys() != judgments.keys() or requests.keys() != outcomes.keys():
        raise ValueError("Observations must cover every frozen request and judgment")
    if len(observed) != len(requests) + 1:
        raise ValueError("Unexpected duplicate observations")
    aliases = {
        entry["version"]: alias
        for alias, entry in header["documents"].items()
        if "version" in entry
    }
    runs = {alias: entry["run"] for alias, entry in header["documents"].items() if entry.get("run")}
    report = [
        evaluate_case(
            request,
            judgments[key],
            outcomes[key],
            aliases,
            runs,
            use_query_plan=args.use_query_plan,
        )
        for key, request in requests.items()
    ]
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in report:
        groups[row["category"]].append(row)
    summary = {
        "judgment_sha256": hashlib.sha256(judgment_path.read_bytes()).hexdigest(),
        "header": header,
        "targets": truth["targets"],
        "overall": summarize(report),
        "question_form": {
            "supported_syntax": summarize([r for r in report if r["supported_syntax"]]),
            "other_free_form": summarize([r for r in report if not r["supported_syntax"]]),
        },
        "legacy_question_form": {
            "literal": summarize([r for r in report if r["legacy_syntax"]]),
            "other_free_form": summarize([r for r in report if not r["legacy_syntax"]]),
        },
        "categories": {name: summarize(group) for name, group in groups.items()},
        "cases": report,
    }
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
