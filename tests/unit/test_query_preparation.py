from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from bankintel.documents.extraction import ExtractionMethod, QualityFlag, Table
from bankintel.generation.context import record_issue
from bankintel.generation.contracts import Abstention, DraftClaim, ModelDraft
from bankintel.generation.evidence import collect
from bankintel.generation.financial_evidence import financial_value, resolve_cells
from bankintel.generation.query_plan import QueryPlan, plan_question
from bankintel.generation.service import GroundedGeneration
from bankintel.generation.verification import verify
from bankintel.retrieval.contracts import Span
from bankintel.retrieval.search_contracts import RetrievalResult
from bankintel.retrieval.service import RetrievalService
from scripts.evaluate_final_rag import scoped_request
from scripts.evaluate_query_preparation import CASES
from tests.unit.test_grounded_generation import FakeGenerator, request, scope_for, stage_for
from tests.unit.test_rerank import candidate, table_candidate


def table(
    rows: tuple[tuple[str, ...], ...],
    *,
    headers: int = 0,
    method: ExtractionMethod = ExtractionMethod.NATIVE,
    flags: tuple[QualityFlag, ...] = (),
    notes: tuple[str, ...] = (),
) -> RetrievalResult:
    hit = table_candidate("synthetic query preparation")
    source = hit.evidence.table
    assert source is not None
    resolved = source.model_copy(
        update={
            "original": Table(rows=rows, header_rows=headers, footnotes=notes),
            "parent_rows": Span(start=1, end=len(rows)),
            "source": source.source.model_copy(update={"method": method, "page_flags": flags}),
        }
    )
    return hit.model_copy(update={"evidence": hit.evidence.model_copy(update={"table": resolved})})


def test_development_query_annotations_and_constraints() -> None:
    for case in CASES:
        plan = plan_question(case.text)
        assert plan.original == case.text
        assert plan.intent == case.intent
        assert plan.fields == case.expected
        assert plan.as_of == (date.fromisoformat(case.date) if case.date else None)
        assert plan.reporting_period == case.period
        assert plan.document_key == case.document
        assert plan.table_required == case.table
        assert QueryPlan.model_validate_json(plan.model_dump_json()) == plan
    assert plan_question("").issue == "unsupported"
    assert plan_question("State the " + "a" * 121 + " reserve floor?").issue == "unsupported"


@pytest.mark.parametrize(
    "proposed",
    [
        {"permitted_access": ["internal"]},
        {"extraction_run_id": "00000000-0000-0000-0000-000000000000"},
        {"fields": [["pine", "maximum balance"]]},
        {"fields": [["pine", "reserve floor"], ["pine", "reserve floor"]]},
        {"intent": "authorize"},
        {"table_required": True},
        {"document_key": "../../private"},
    ],
)
def test_corrupt_or_privileged_plans_rejected(proposed: dict[str, object]) -> None:
    base = plan_question("What is the Pine reserve floor?").model_dump(mode="json")
    import json

    with pytest.raises(ValidationError):
        QueryPlan.model_validate_json(json.dumps(base | proposed))


def test_native_unstyled_header_preserves_source_and_exact_financial_cells() -> None:
    rows = (
        ("Policy", "Minimum balance", "Signed adjustment", "Reporting period"),
        ("Osprey", "GBP 15,870.75", "(£750.40)", "FY-2026/Q3"),
        ("Egret", "£15,870.50", "(€751.40)", "FY-2026/Q4"),
    )
    hit = table(rows)
    slots = (("osprey", "minimum balance"), ("osprey", "adjustment"))
    resolved, rejected = resolve_cells(hit, slots, "FY-2026/Q3")
    selected = [cell for cell in resolved if cell.column in {1, 2}]
    assert not rejected
    assert [(c.row, c.column, c.original, c.unit, c.amount) for c in selected] == [
        (1, 1, "GBP 15,870.75", "GBP", Decimal("15870.75")),
        (1, 2, "(£750.40)", "£", Decimal("-750.40")),
    ]
    assert all(cell.period == "FY-2026/Q3" and cell.header_path for cell in selected)
    facts = collect((hit,), slots, period="FY-2026/Q3")
    sources = {f"S{i}": item for i, item in enumerate(facts.facts[:2], 1)}
    assert all(source.reference.page.page_number > 0 for source in sources.values())
    original = ModelDraft(
        status="answer",
        claims=(
            DraftClaim(source="S1", value="GBP 15,870.75"),
            DraftClaim(source="S2", value="(£750.40)"),
        ),
    )
    claims, reason = verify(original, slots, sources)
    assert reason is None and len(claims) == 2
    assert (claims[1].citation.row, claims[1].citation.column) == (1, 2)
    for incorrect in ("£750.40", "(€750.40)", "(€751.40)", "GBP 15,870.75"):
        draft = original.model_copy(
            update={
                "claims": (
                    original.claims[0],
                    DraftClaim(source="S2", value=incorrect),
                )
            }
        )
        assert verify(draft, slots, sources) == ((), Abstention.UNSUPPORTED_CLAIM)
    assert not collect((hit,), slots, period="FY-2026/Q4").facts or not any(
        f.slot in slots for f in collect((hit,), slots, period="FY-2026/Q4").facts
    )
    assert financial_value("minimum balance", "(£750.40)") is None
    assert financial_value("reserve floor", "1.20%") == ("%", Decimal("1.20"))
    assert financial_value("adjustment", "(£1,25.00)") is None


@pytest.mark.parametrize(
    "kind", ["duplicate_field", "duplicate_row", "ocr", "uncertain", "notes", "hierarchy"]
)
def test_unsafe_financial_shapes_fail_closed(kind: str) -> None:
    heading = ("Policy", "Minimum balance")
    rows = (heading, ("Osprey", "$4.25"))
    if kind == "duplicate_field":
        rows = (("Policy", "Minimum balance", "Balance minimum"), ("Osprey", "$4.25", "$4.21"))
    elif kind == "duplicate_row":
        rows += (("Osprey", "$4.35"),)
    source = table(
        rows,
        headers=2 if kind == "hierarchy" else 0,
        method=ExtractionMethod.OCR if kind == "ocr" else ExtractionMethod.NATIVE,
        flags=(QualityFlag.TABLE_STRUCTURE_UNCERTAIN,) if kind == "uncertain" else (),
        notes=("* Applies only after a separate review.",) if kind == "notes" else (),
    )
    slots = (("osprey", "minimum balance"),)
    assert record_issue(collect((source,), slots), slots) is Abstention.AMBIGUOUS_TABLE


def test_unrelated_ambiguous_table_does_not_block_text_and_empty_cell_abstains() -> None:
    grid = table((("Policy", "Minimum balance"), ("Cedar", "")))
    text = candidate("The Cedar policy owner is Audit Control.", parent=2)
    owner = (("cedar", "policy owner"),)
    balance = (("cedar", "minimum balance"),)
    assert record_issue(collect((grid, text), owner), owner) is None
    assert record_issue(collect((grid,), balance), balance) is Abstention.MISSING_SUPPORT
    assert (
        record_issue(collect((text,), owner, table_required=True), owner)
        is Abstention.MISSING_SUPPORT
    )


@pytest.mark.anyio
async def test_query_date_and_document_never_override_trusted_scope() -> None:
    hit = candidate("The Cedar policy owner is Audit Control.")
    scope = scope_for(hit)
    backend = AsyncMock(spec=RetrievalService)
    backend.search.return_value = stage_for(hit)
    generator = FakeGenerator()
    service = GroundedGeneration(backend, generator)
    altered_date = await service.answer(
        request("Show the Cedar policy owner as of 2026-07-12?"), scope
    )
    assert altered_date.reason is Abstention.UNSUPPORTED_QUESTION
    assert backend.search.await_count == 0
    fabricated = await service.answer(
        request("Show the Cedar policy owner in document fabricated-policy?"), scope
    )
    assert fabricated.reason is Abstention.MISSING_SUPPORT and generator.calls == 0
    assert scope == scope_for(hit)


def test_ocr_default_scope_replay_keeps_explicit_restrictions() -> None:
    selection = scope_for(candidate("The Cedar policy owner is Audit Control.")).targets[0]
    target = {"ocr-sable": selection}
    query = {"only": (), "wrong_run": None, "internal": False, "as_of": None}
    original = scoped_request(query, target)
    replay = scoped_request(query, target, default_ocr=frozenset(target))
    assert original.targets == () and replay.targets == (selection,)
    assert original.permitted_access == replay.permitted_access
    restrictive = scoped_request(
        query | {"only": ("elsewhere",)}, target, default_ocr=frozenset(target)
    )
    assert restrictive.targets == ()
