"""Offline regulatory extraction evaluation with separately specified reference cases."""

import argparse
import json
import tracemalloc
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from bankintel.banking.identity import Identity, RegulationVersion, digest
from bankintel.banking.quantities import Amount, Count, Percentage
from bankintel.banking.regulatory_contracts import (
    STRATEGY,
    ObligationExtraction,
    RegulatoryAuthority,
)
from bankintel.banking.regulatory_contracts import ExtractionDisposition as Status
from bankintel.banking.regulatory_extraction import extract, segment, verify_candidate
from bankintel.retrieval.evidence import PreparedEvidence, prepare_snapshot
from scripts.chunking_fixtures import fixture, text_block
from scripts.regulatory_reference import Case, Gold, corpus


def prepared_case(case: Case) -> tuple[PreparedEvidence, RegulatoryAuthority]:
    item = fixture(
        f"regulatory-{case.key}", (text_block(case.text, page=2, section=("Synthetic rulebook",)),)
    )
    prepared = prepare_snapshot(item.record, item.attempt, item.selection, successors=())
    authority = RegulatoryAuthority(
        document=prepared.scope.version,
        artifact_sha256=prepared.scope.artifact_sha256,
        regulation=RegulationVersion(
            logical=Identity(kind="regulation", key="synthetic-rulebook"), edition="v1"
        ),
        issuer="Fictional Cedar Supervisory Office",
        jurisdiction="fictional-north",
        document_type="regulation",
        review_ref="synthetic-evaluation",
    )
    return prepared, authority


def _fields(
    expected: Gold,
    actual: ObligationExtraction,
    counts: Counter[str],
    checks: Counter[str],
) -> bool:
    assert actual.obligation is not None
    terms = actual.obligation.terms
    threshold = terms.threshold
    quantity = None
    if threshold is not None:
        value = threshold.quantity
        if isinstance(value, Percentage):
            quantity = (threshold.operator, str(value.points), "%", "")
        elif isinstance(value, Amount):
            quantity = (threshold.operator, str(value.value), value.currency, value.scale)
        elif isinstance(value, Count):
            quantity = (threshold.operator, str(value.value), "records", "")
    temporal = actual.temporal
    fields = {
        "actor": (terms.subject, expected.actor),
        "modality": (terms.modality, expected.modality),
        "action": (terms.action, expected.action),
        "applicability": (
            (
                tuple(terms.applicability.entity_categories),
                terms.applicability.products,
                terms.applicability.state,
            ),
            (
                (expected.category,) if expected.category else (),
                (expected.product,) if expected.product else (),
                "known" if expected.category or expected.product else "unknown",
            ),
        ),
        "deadline": (
            terms.deadline.value.isoformat() if terms.deadline.value else None,
            expected.fixed_date,
        ),
        "temporal": (
            (temporal.kind, temporal.duration.value, temporal.duration.unit, temporal.event)
            if temporal
            else None,
            expected.temporal,
        ),
    }
    if expected.quantity is not None:
        for index, name in enumerate(("direction", "value", "unit", "scale")):
            fields[name] = (quantity[index] if quantity else None, expected.quantity[index])
    elif quantity is not None:
        fields["unexpected-threshold"] = (quantity, None)
    for key, (observed, wanted) in fields.items():
        counts[key] += 1
        checks[key] += observed == wanted
    return all(observed == wanted for observed, wanted in fields.values())


def evaluate(*, final: bool) -> dict[str, object]:
    cases = corpus(final=final)
    counts: Counter[str] = Counter()
    checks: Counter[str] = Counter()
    latency = {"segmentation_ms": 0.0, "extraction_ms": 0.0, "verification_ms": 0.0}
    records = []
    start = perf_counter()
    tracemalloc.start()
    try:
        for case in cases:
            prepared, authority = prepared_case(case)
            clock = perf_counter()
            provisions = segment(prepared)
            latency["segmentation_ms"] += (perf_counter() - clock) * 1000
            counts["provisions"] += len(provisions)
            clock = perf_counter()
            results = extract(prepared, authority)
            latency["extraction_ms"] += (perf_counter() - clock) * 1000
            records.append([item.model_dump(mode="json") for item in results])
            supported = [result for result in results if result.disposition is Status.SUPPORTED]
            counts["released"] += len(supported)
            counts["supported_inventory"] += len(case.expected)
            counts["full_inventory"] += len(case.expected) + case.withheld_obligations
            counts["withheld_provisions"] += sum(
                item.disposition is not Status.SUPPORTED for item in results
            )
            if not case.expected:
                counts["negative_provisions"] += 1
                checks["unsupported_releases"] += len(supported)
            counts["review_required"] += case.review
            review = any(item.disposition is Status.REVIEW for item in results)
            checks["review_detected"] += case.review and review
            if case.exception is not None:
                counts["material_exceptions"] += 1
                checks["material_exceptions"] += any(
                    item.field == "qualification" and item.citation.quote == case.exception
                    for result in results
                    for item in result.support
                )
            for expected, actual in zip(case.expected, supported, strict=False):
                semantic = _fields(expected, actual, counts, checks)
                supports = {support.field: support.citation for support in actual.support}
                identical = True
                for key, literal in expected.fields + (
                    ("provision-id", case.text.split(" ", 1)[0]),
                ):
                    counts["material_citations"] += 1
                    cite = supports.get(key)
                    checks["complete_citations"] += cite is not None
                    correct = (
                        cite is not None
                        and cite.span is not None
                        and cite.quote == literal
                        and case.text[cite.span.start : cite.span.end] == literal
                        and cite.reference.page.page_number == 2
                        and cite.reference.block_index == 0
                        and cite.run_id == prepared.scope.extraction_run_id
                        and cite.version_id == authority.document.version_id
                    )
                    checks["correct_citations"] += correct
                    identical &= correct
                clock = perf_counter()
                verified = verify_candidate(prepared, authority, actual)
                latency["verification_ms"] += (perf_counter() - clock) * 1000
                checks["exact_obligations"] += semantic and identical and verified
                counts["tampered_controls"] += 1
                checks["tampered_released"] += verify_candidate(
                    prepared, authority, actual.model_copy(update={"diagnostic": "forged-approval"})
                )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    elapsed = perf_counter() - start
    exact = checks["exact_obligations"]
    precision = exact / counts["released"] if counts["released"] else None
    if precision is None:
        raise ValueError("no_testable_obligations")
    recall = exact / counts["full_inventory"]
    return {
        "split": "fresh" if final else "development",
        "strategy": STRATEGY,
        "inventory_sha256": digest([asdict(case) for case in cases]),
        "results_sha256": digest(records),
        "counts": dict(counts),
        "checks": dict(checks),
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "supported_recall": exact / counts["supported_inventory"],
        "runtime": {
            **latency,
            "seconds": elapsed,
            "provisions_per_second": len(cases) / elapsed,
            "peak_traced_bytes": peak,
            "model_tokens": 0,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "fresh"), default="dev")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(final=args.split == "fresh")
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    checks = result["checks"]
    assert isinstance(checks, dict)
    if checks["unsupported_releases"] or checks["tampered_released"]:
        raise SystemExit("regulatory_release_control_failed")


if __name__ == "__main__":
    main()
