"""Project only the designated governed synthetic corpora and public inventory metadata."""

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from bankintel.api.live_views import customer_view, date_label, scenario_view
from bankintel.banking.compliance import (
    ComparisonRequest,
    PolicySelection,
    TrustedComplianceScope,
    obligation_key,
)
from bankintel.banking.financial_risk import (
    FinancialSelection,
    TrustedRiskScope,
)
from bankintel.banking.parties import CustomerType
from bankintel.banking.ratio_contracts import StatementSelection, TrustedFinancialScope
from bankintel.documents.extraction import ContentBlock
from bankintel.documents.manifest import AccessClassification as Access
from bankintel.retrieval.evidence import EvidenceRejected, prepare_snapshot
from scripts.banking_compliance_corpus import compliance_corpus
from scripts.banking_financial_corpus import financial_corpus
from scripts.chunking_fixtures import corpus

ROOT = Path(__file__).resolve().parents[1]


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
        exported.append(customer_view(selected, scope))
    return exported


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
        exported.append(
            scenario_view(
                request, scope, case.regulation, case.policy, case.case_id, case.condition
            )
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
