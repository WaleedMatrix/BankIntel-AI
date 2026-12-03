"""Project only the designated governed synthetic corpora and public inventory metadata."""

import argparse
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from bankintel.banking.compliance import (
    ComparisonRequest,
    PolicySelection,
    TrustedComplianceScope,
    assess_compliance_gaps,
    obligation_key,
)
from bankintel.banking.evidence import Evidence, SyntheticSource
from bankintel.banking.financial_risk import (
    FinancialAnalysisRequest,
    FinancialSelection,
    TrustedRiskScope,
    assess_financial_risk,
)
from bankintel.banking.parties import CustomerType
from bankintel.banking.quantities import Count
from bankintel.banking.ratio_contracts import StatementSelection, TrustedFinancialScope
from bankintel.banking.ratio_formulas import FORMULAS
from bankintel.banking.reporting import AnalyticalReport, create_analytical_report
from bankintel.banking.requirements import RequirementTerms
from bankintel.documents.extraction import ContentBlock
from bankintel.documents.manifest import AccessClassification as Access
from bankintel.documents.manifest import DateFact
from bankintel.retrieval.evidence import EvidenceRejected, prepare_snapshot
from scripts.banking_compliance_corpus import compliance_corpus
from scripts.banking_financial_corpus import financial_corpus
from scripts.chunking_fixtures import corpus

ROOT = Path(__file__).resolve().parents[1]
OPERATORS = {"lt": "<", "le": "≤", "eq": "=", "ge": "≥", "gt": ">"}


def exact(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def date_label(fact: DateFact | None) -> str:
    if fact is None:
        return "Unknown"
    return fact.value.isoformat() if fact.value else fact.state.value.replace("_", " ").title()


def source(evidence: Evidence) -> str:
    if not isinstance(evidence, SyntheticSource):
        raise ValueError("Only authored synthetic banking evidence is allowed")
    return f"{evidence.dataset}/{evidence.record_key}@{evidence.generator_version}"


def report_summary(report: AnalyticalReport) -> dict[str, Any]:
    return {
        "id": report.identity,
        "summary": report.summary,
        "access": report.access,
        "review": report.review_required,
        "limitations": report.limitations,
        "missing": report.missing_information,
        "evidence": [source(evidence) for evidence in report.evidence],
    }


def customers() -> list[dict[str, Any]]:
    parties, periods, statements, _ = financial_corpus()
    exported = []
    for party in parties:
        earlier, later = (
            StatementSelection(
                statement=next(
                    item
                    for item in statements
                    if item.customer == party.identity and item.period == period.identity
                ),
                period=period,
                accounting_basis="standalone_commercial_v1",
            )
            for period in periods
        )
        selected = FinancialSelection(customer=party, current=later, opening=earlier)
        scope = TrustedRiskScope(TrustedFinancialScope(frozenset({Access.INTERNAL})), (selected,))
        request = FinancialAnalysisRequest(selection_id=selected.key, include_deterioration=True)
        result = assess_financial_risk(request, scope)
        assert selected.opening is not None
        previous = selected.model_copy(update={"current": selected.opening, "opening": None})
        prior_scope = type(scope)(scope.financial, (previous,))
        prior = assess_financial_risk(
            request.model_copy(
                update={"selection_id": previous.key, "include_deterioration": False}
            ),
            prior_scope,
        )
        prior_ratios = {item.formula: exact(item.display) for item in prior.calculations}
        ratios = []
        for item in result.calculations:
            if item.period is not None and item.period.identity != selected.current.period.identity:
                continue
            formula = FORMULAS[(item.formula, item.formula_version)]
            ratios.append(
                {
                    "id": item.formula,
                    "name": formula.name,
                    "status": item.status,
                    "display": exact(item.display),
                    "prior": prior_ratios.get(item.formula),
                    "unit": formula.unit,
                    "code": item.code,
                    "identity": item.identity,
                    "version": item.formula_version,
                    "operands": [
                        {
                            "role": operand.role,
                            "field": operand.field,
                            "value": exact(operand.value.amount.value),
                            "currency": operand.value.amount.currency,
                            "scale": operand.value.amount.scale,
                            "period": operand.period.identity.key,
                            "statement": operand.statement.version_id,
                            "evidence": source(operand.value.evidence),
                        }
                        for operand in item.operands
                    ],
                    "numerator": formula.numerator_definition,
                    "denominator": formula.denominator_definition,
                    "limitation": formula.limitation,
                }
            )
        snapshots = []
        for period in periods:
            statement = next(
                record
                for record in statements
                if record.customer == party.identity and record.period == period.identity
            )
            fields = Counter(line.field for line in statement.lines)
            snapshots.append(
                {
                    "id": period.identity.key,
                    "label": (period.fiscal_label or period.identity.key).replace("fy-", "FY "),
                    "end": date_label(period.end),
                    "statement": statement.version.version_id,
                    "balances": {
                        line.field: exact(line.value.amount.units)
                        for line in statement.lines
                        if fields[line.field] == 1
                        and line.value.amount.currency == party.reporting_currency
                        and (line.period is None or line.period == period.identity)
                    },
                }
            )
        exported.append(
            {
                "id": party.identity.key,
                "name": party.display_name,
                "sector": party.sector or "Unknown",
                "type": party.customer_type,
                "currency": party.reporting_currency,
                "periods": snapshots,
                "ratios": ratios,
                "indicators": [
                    {
                        "category": item.category,
                        "status": item.status,
                        "operator": OPERATORS[item.operator],
                        "threshold": exact(item.threshold),
                        "value": exact(item.value),
                        "unit": item.unit,
                        "calculation": item.calculation_ids[0] if item.calculation_ids else None,
                    }
                    for item in result.indicators
                ],
                "rule": result.registry.version,
                "report": report_summary(create_analytical_report(request, scope)),
            }
        )
    return exported


def terms(value: RequirementTerms, authority: str, version: str) -> dict[str, Any]:
    threshold = value.threshold
    frequency = value.review_frequency
    threshold_text = "Not specified"
    if threshold is not None:
        if not isinstance(threshold.quantity, Count):
            raise ValueError("Unexpected threshold in the approved demo corpus")
        threshold_text = f"{OPERATORS[threshold.operator]} {threshold.quantity.value}"
    return {
        "action": value.action,
        "modality": value.modality,
        "applicability": ", ".join(
            item.value.replace("_", " ").title() for item in value.applicability.entity_categories
        )
        or value.applicability.state.replace("_", " ").title(),
        "threshold": threshold_text,
        "frequency": f"Every {frequency.value} {frequency.unit.replace('_', ' ')}(s)"
        if frequency
        else "Not specified",
        "effective": date_label(value.effective_dates.effective_from),
        "deadline": date_label(value.deadline),
        "exceptions": value.exceptions,
        "authority": authority,
        "evidence": [source(item) for item in value.evidence],
        "version": version,
    }


def scenarios() -> list[dict[str, Any]]:
    exported = []
    for case in compliance_corpus():
        request = ComparisonRequest(
            obligation_id=obligation_key(case.regulation),
            as_of=date(2026, 6, 1),
            category=CustomerType.SMALL_BUSINESS,
        )
        scope = TrustedComplianceScope(
            frozenset({Access.PUBLIC, Access.INTERNAL}),
            (case.regulation,),
            (PolicySelection(requirement=case.policy),) if case.policy else (),
        )
        result = assess_compliance_gaps(request, scope)
        regulation, policy = case.regulation, case.policy
        name = regulation.terms.subject.replace("-", " ").title()
        exported.append(
            {
                "id": case.case_id,
                "name": f"{name} · {case.case_id[-2:]}",
                "status": result.status,
                "condition": case.condition,
                "asOf": request.as_of.isoformat(),
                "regulation": terms(
                    regulation.terms, regulation.issuer, regulation.version.version_id
                ),
                "policy": terms(
                    policy.terms, policy.authority or "Not specified", policy.version.version_id
                )
                if policy
                else None,
                "fields": [item.model_dump(mode="json") for item in result.fields],
                "report": report_summary(create_analytical_report(request, scope)),
            }
        )
    return exported


def documents() -> list[dict[str, Any]]:
    exported: list[dict[str, Any]] = []
    # Keep preview footprints bounded. The fixtures themselves remain authoritative.
    for case in corpus():
        manifest = case.record.manifest
        if manifest.provenance.kind != "synthetic":
            raise ValueError("A non-synthetic preview is outside the export boundary")
        limitations = []
        blocks: tuple[ContentBlock, ...]
        try:
            prepared = prepare_snapshot(case.record, case.attempt, case.selection, successors=())
        except EvidenceRejected as issue:
            eligibility = "withheld"
            limitations.append(str(issue))
            blocks = ()
            trusted_tables: tuple[int, ...] = ()
        else:
            eligibility = "eligible"
            blocks = prepared.result.blocks
            trusted_tables = prepared.trusted_tables
            limitations.extend(flag.value for flag in prepared.scope.extraction_flags)
            if prepared.scope.review_required:
                limitations.append("Extraction evidence required review")
        pages = []
        for index, block in enumerate(blocks):
            if block.table is not None and index not in trusted_tables:
                limitations.append("Untrusted table structure withheld")
                continue
            if block.text is not None and len(block.text) > 1300:
                limitations.append("Long blocks omitted from this preview")
                continue
            if block.table is not None and len(block.table.rows) > 22:
                limitations.append("Large table omitted from this preview")
                continue
            pages.append(
                {
                    "page": block.source_page.page_number,
                    "section": " / ".join(block.section_path),
                    "method": block.method,
                    "excerpt": block.text,
                    "rows": block.table.rows if block.table else [],
                    "headers": block.table.header_rows if block.table else 0,
                    "notes": block.table.footnotes if block.table else [],
                    "reference": f"{case.attempt.run_id} · block {index}",
                }
            )
        has_tables = any(block.table is not None for block in case.attempt.result.blocks)
        kind = "Financial table" if has_tables else "Policy fixture"
        exported.append(
            {
                "id": case.name,
                "title": case.name.replace("-", " ").title(),
                "kind": kind,
                "origin": "BankIntel synthetic extraction corpus",
                "classification": manifest.access.value.title(),
                "version": manifest.version.version_id,
                "status": case.attempt.result.status,
                "eligibility": eligibility,
                "count": case.attempt.result.page_count,
                "source": str(case.attempt.run_id),
                "pages": pages,
                "limitations": sorted(set(limitations)),
                "lineage": manifest.version.document.document_key,
                "effective": date_label(manifest.dates.effective_from),
            }
        )
    inventory = json.loads((ROOT / "reports/sbp-source-inventory.json").read_text(encoding="utf-8"))
    record = next(item for item in inventory["candidates"] if item["acquisition"] == "pending")
    exported.append(
        {
            "id": "sbp-inventory",
            "title": record["title"],
            "kind": "Inventory metadata",
            "origin": "State Bank of Pakistan",
            "classification": "Public",
            "version": record["version"]["version_key"],
            "status": "not_evaluated",
            "eligibility": "withheld",
            "count": None,
            "source": record["source_url"],
            "lineage": "sbp-inventory",
            "effective": record.get("effective", {}).get("value", "Unknown"),
            "pages": [],
            "limitations": [
                "Local use and redistribution are unreviewed for this inventory entry."
            ],
        }
    )
    return exported


def export(path: Path, recordings: Path | None) -> None:
    docs = documents()
    workflows = []
    citation = None
    if recordings is not None:
        data = json.loads(recordings.read_text(encoding="utf-8"))
        workflows = data["workflows"]
        claim = data["grounding"]
        raw = claim["citation"]
        if raw["scope"]["provenance"]["kind"] != "synthetic":
            raise ValueError("Only the approved synthetic research record is exportable")
        ref = raw["reference"]
        page = ref["page"]["page_number"]
        identity = f"{raw['run_id']} · block {ref['block_index']}"
        if raw["span"]:
            identity += f" · characters {raw['span']['start']}–{raw['span']['end']}"
        doc_id = "cedar-reserve-recording"
        citation = {
            "document": doc_id,
            "page": page,
            "value": claim["value"],
            "quote": raw["quote"],
            "reference": identity,
        }
        docs.insert(
            0,
            {
                "id": doc_id,
                "title": "Cedar reserve floor",
                "kind": "Policy fixture",
                "origin": "Task 502 synthetic research recording",
                "classification": raw["scope"]["access"].title(),
                "version": raw["version_id"],
                "status": raw["scope"]["extraction_status"],
                "eligibility": "eligible",
                "count": page,
                "source": raw["run_id"],
                "lineage": doc_id,
                "effective": raw["scope"]["dates"]["effective_from"].get("value") or "Unknown",
                "limitations": [],
                "pages": [
                    {
                        "page": page,
                        "section": " / ".join(ref["section_path"]),
                        "method": ref["method"],
                        "excerpt": raw["quote"],
                        "rows": [],
                        "headers": 0,
                        "notes": [],
                        "reference": identity,
                    }
                ],
            },
        )
    snapshot = {
        "schema": 1,
        "customers": customers(),
        "scenarios": scenarios(),
        "documents": docs,
        "workflows": workflows,
        "citation": citation,
        "toolCount": 8,
    }
    path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recordings", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "apps/web/lib/snapshot.json")
    args = parser.parse_args()
    export(args.output, args.recordings)
