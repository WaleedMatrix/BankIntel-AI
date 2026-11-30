"""Generate and validate the governed Task 401 corpus entirely offline."""

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from bankintel.banking.evidence import SyntheticSource
from bankintel.banking.identity import ReplayRegistry, digest
from bankintel.banking.validation import Validation, validate_facility, validate_statement
from scripts.banking_compliance_corpus import compliance_corpus
from scripts.banking_financial_corpus import DATASET, SEED, VERSION, financial_corpus
from scripts.banking_reference import DOCUMENT_CELLS, FINANCIAL_ISSUES, OCR_SPANS, REVIEW_DOCUMENTS
from scripts.final_rag_corpus import Document, pdf


def documents() -> tuple[Document, ...]:
    return (
        Document(
            "financial",
            (("Synthetic Marlow financial fixture",),),
            table=(
                ("Policy", "Minimum Balance", "Reporting Period"),
                ("Marlow", "GBP 2,501.25", "FY-2026"),
                ("Kestrel", "GBP 2,502.15", "FY-2026"),
            ),
        ),
        Document(
            "qualified",
            (("Synthetic Marlow qualified fixture",),),
            table=(
                ("Policy", "Minimum Balance", "Reporting Period", "Notes"),
                ("Marlow", "GBP 8,901.25", "FY-2026", "Pilot accounts only"),
                ("Kestrel", "GBP 3,200.00", "FY-2026", ""),
            ),
            internal=True,
        ),
        Document(
            "review-policy",
            (("The marlow filing step is file pilot records.",),),
            mode="ocr",
        ),
    )


def _bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii")


def evaluate(out: Path) -> dict[str, object]:
    customers, periods, statements, facilities = financial_corpus()
    scenarios = compliance_corpus()
    registry = ReplayRegistry()
    for customer in customers:
        registry.add(customer.identity.logical_id, customer)
    for period in periods:
        registry.add(period.identity.logical_id, period)
    period_by_id = {period.identity: period for period in periods}
    outcomes: dict[str, Validation] = {}
    for index, statement in enumerate(statements):
        registry.add(statement.version.version_id, statement)
        assert isinstance(statement.source, SyntheticSource)
        outcomes[statement.source.record_key] = validate_statement(
            statement,
            customers[index // len(periods)],
            period_by_id[statement.period],
        )
    for index, facility in enumerate(facilities):
        registry.add(facility.version.version_id, facility)
        outcomes[facility.version.logical.key] = validate_facility(
            facility,
            customers[index % len(customers)],
            period_by_id[facility.period],
        )
    for scenario in scenarios:
        registry.add(scenario.regulation.version.version_id, scenario.regulation)
        if scenario.policy is not None:
            registry.add(scenario.policy.version.version_id, scenario.policy)
    sources = [customer.source for customer in customers]
    sources.extend(
        period.source for period in periods if isinstance(period.source, SyntheticSource)
    )
    amounts = [line.value for statement in statements for line in statement.lines]
    for facility in facilities:
        amounts.extend((facility.principal, facility.outstanding))
        if facility.debt_service is not None:
            amounts.extend((facility.debt_service.principal, facility.debt_service.interest))
    sources.extend(value.evidence for value in amounts if value.evidence.kind == "synthetic_record")
    for scenario in scenarios:
        for record in (scenario.regulation, scenario.policy):
            if record:
                sources.extend(
                    ref for ref in record.terms.evidence if ref.kind == "synthetic_record"
                )
    sources.extend(
        statement.source for statement in statements if statement.source.kind == "synthetic_record"
    )
    sources.extend(
        facility.source for facility in facilities if facility.source.kind == "synthetic_record"
    )
    correct_source_count = sum(
        ref.dataset == DATASET and ref.generator_version == VERSION for ref in sources
    )
    reference = {
        "financial_issues": FINANCIAL_ISSUES,
        "document_cells": DOCUMENT_CELLS,
        "required_review": REVIEW_DOCUMENTS,
        "ocr_spans": OCR_SPANS,
    }
    observed = {
        key: tuple((issue.code.value, issue.field) for issue in result.issues)
        for key, result in outcomes.items()
    }
    mismatches = sorted(
        key
        for key in set(observed) | FINANCIAL_ISSUES.keys()
        if observed.get(key) != FINANCIAL_ISSUES.get(key, ())
    )
    payloads = {
        "financial.json": _bytes(
            {
                "customers": [item.model_dump(mode="json") for item in customers],
                "periods": [item.model_dump(mode="json") for item in periods],
                "statements": [item.model_dump(mode="json") for item in statements],
                "facilities": [item.model_dump(mode="json") for item in facilities],
            }
        ),
        "compliance.json": _bytes(
            [
                {
                    "case_id": s.case_id,
                    "condition": s.condition,
                    "regulation": s.regulation.model_dump(mode="json"),
                    "policy": s.policy.model_dump(mode="json") if s.policy else None,
                }
                for s in scenarios
            ]
        ),
        "references.json": _bytes(reference),
        "documents.json": _bytes([asdict(doc) for doc in documents()]),
        **{f"{doc.alias}.pdf": pdf(doc) for doc in documents()},
    }
    manifest = {
        "generator": DATASET,
        "generator_version": VERSION,
        "schema_version": 1,
        "seed": SEED,
        "generated_at": "2026-11-30T00:00:00Z",
        "synthetic": True,
        "classification": "internal",
        "export_policy": "explicit_approval_required",
        "limitations": ["fictional_records", "no_predictive_or_legal_labels", "no_human_review"],
        "cases": {
            "financial": sorted(outcomes),
            "compliance": [s.case_id for s in scenarios],
            "documents": [doc.alias for doc in documents()],
        },
        "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in payloads.items()},
    }
    summary: dict[str, object] = {
        "manifest_sha256": digest(manifest),
        "counts": {
            "customers": len(customers),
            "periods": len(periods),
            "statements": len(statements),
            "facilities": len(facilities),
            "obligations": len(scenarios),
            "policy_requirements": sum(s.policy is not None for s in scenarios),
            "documents": len(documents()),
        },
        "scenario_counts": dict(Counter(s.condition for s in scenarios)),
        "financial_records": len(outcomes),
        "expected_invalid": len(FINANCIAL_ISSUES),
        "observed_invalid": sum(not result.valid for result in outcomes.values()),
        "observed_valid": sum(result.valid for result in outcomes.values()),
        "validation_outcomes": observed,
        "mismatches": mismatches,
        "accounting_checks": sum(item.accounting_checks for item in outcomes.values()),
        "currency_checks": sum(item.currency_checks for item in outcomes.values()),
        "period_checks": sum(item.period_checks for item in outcomes.values()),
        "structured_provenance_checks": [correct_source_count, len(sources)],
        "document_evidence_validation": "test_banking_document_evidence.py",
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, data in {
        **payloads,
        "manifest.json": _bytes(manifest),
        "validation.json": _bytes(summary),
    }.items():
        (out / name).write_bytes(data)
    if mismatches or correct_source_count != len(sources):
        raise RuntimeError("banking_reference_mismatch")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    result = evaluate(parser.parse_args().out)
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "validation_outcomes"},
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
