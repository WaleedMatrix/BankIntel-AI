import asyncio
from decimal import Decimal, localcontext
from unittest.mock import AsyncMock

import pytest

from bankintel.banking.calculation_engine import calculate_ratio
from bankintel.banking.evidence import DocumentSource, attach_verified_statement_cell
from bankintel.banking.identity import Identity, StatementVersion
from bankintel.banking.parties import Customer
from bankintel.banking.quantities import Amount, Scale
from bankintel.banking.ratio_contracts import (
    CalculationCode,
    CalculationResult,
    CalculationStatus,
    StatementSelection,
    TrustedFinancialScope,
)
from bankintel.banking.ratio_formulas import DEFERRED, FORMULAS, FormulaId
from bankintel.banking.scheduled_obligations import subtotal_scheduled_obligations
from bankintel.banking.statements import FinancialStatement, StatementLine
from bankintel.banking.statements import StatementField as F
from bankintel.documents.extraction import BlockType, Table
from bankintel.documents.manifest import AccessClassification, DateFact, DateState
from bankintel.retrieval.search_contracts import CandidateSelection, TrustedRetrievalScope
from scripts.banking_financial_corpus import attributed, financial_corpus, known, source
from scripts.evaluate_financial_calculations import evaluate
from tests.unit.test_rerank import table_candidate

INTERNAL = AccessClassification.INTERNAL
PUBLIC = AccessClassification.PUBLIC
SCOPE = TrustedFinancialScope(frozenset({INTERNAL, PUBLIC}))


@pytest.fixture(scope="module")
def case() -> tuple[Customer, StatementSelection, StatementSelection]:
    customers, periods, _, _ = financial_corpus()
    customer = customers[1]
    selections = []
    for index, period in enumerate(periods):
        closing = index == 1
        fields = {
            F.ASSETS: 500 if closing else 400,
            F.LIABILITIES: 200 if closing else 160,
            F.EQUITY: 300 if closing else 240,
            F.CURRENT_ASSETS: 120,
            F.CURRENT_LIABILITIES: 80,
            F.DEBT: 150,
            F.REVENUE: 400,
            F.GROSS: 100,
            F.OPERATING_INCOME: -20,
            F.INTEREST: 10,
            F.NET_INCOME: -30,
            F.OPERATING_CASH: -40,
        }
        record = FinancialStatement(
            version=StatementVersion(
                logical=Identity(kind="statement", key=f"ratio-test-{index}"), edition="v1"
            ),
            customer=customer.identity,
            entity=customer.entity,
            period=period.identity,
            currency=customer.reporting_currency,
            source=source(f"ratio-test-{index}"),
            lines=tuple(
                StatementLine(
                    field=field,
                    value=attributed(
                        value, customer.reporting_currency, f"ratio-test-{index}-{field}"
                    ),
                )
                for field, value in fields.items()
            ),
        )
        selections.append(
            StatementSelection(
                statement=record, period=period, accounting_basis="standalone_commercial_v1"
            )
        )
    return customer, selections[1], selections[0]


def _set(
    selection: StatementSelection, field: F, raw: str, scale: Scale = Scale.UNIT
) -> StatementSelection:
    def replace(line: StatementLine) -> StatementLine:
        value = line.value.model_copy(
            update={
                "amount": Amount(
                    value=Decimal(raw),
                    currency=line.value.amount.currency,
                    scale=scale,
                    original=raw,
                ),
            }
        )
        return line.model_copy(update={"value": value})

    record = selection.statement.model_copy(
        update={
            "lines": tuple(
                replace(line) if line.field == field else line for line in selection.statement.lines
            )
        }
    )
    return selection.model_copy(update={"statement": record})


@pytest.mark.parametrize(
    ("key", "raw", "display"),
    [
        (FormulaId.DEBT_EQUITY, "0.5", "0.50"),
        (FormulaId.CURRENT, "1.5", "1.50"),
        (FormulaId.INTEREST, "-2", "-2.00"),
        (FormulaId.GROSS_MARGIN, "25", "25.00"),
        (FormulaId.NET_MARGIN, "-7.5", "-7.50"),
        (FormulaId.CASH_RATIO, "-0.5", "-0.50"),
        (FormulaId.ROA, "-6." + "6" * 48 + "7", "-6.67"),
        (FormulaId.ROE, "-11." + "1" * 48, "-11.11"),
    ],
)
def test_supported_ratios(
    key: FormulaId,
    raw: str,
    display: str,
    case: tuple[Customer, StatementSelection, StatementSelection],
) -> None:
    customer, current, opening = case
    result = calculate_ratio(key, "v1", customer, current, SCOPE, opening=opening)
    assert result.status is CalculationStatus.CALCULATED
    assert result.value == Decimal(raw) and result.display == Decimal(display)
    assert result.access is INTERNAL and result.period == current.period
    assert result.operands[0].value == next(
        line.value for line in current.statement.lines if line.field == result.operands[0].field
    )
    assert CalculationResult.model_validate_json(result.model_dump_json()) == result


def test_registry_deferred_version_and_access(
    case: tuple[Customer, StatementSelection, StatementSelection],
) -> None:
    customer, current, _ = case
    assert set(DEFERRED) == {FormulaId.DSCR, FormulaId.DTI, FormulaId.QUICK}
    assert len(FORMULAS) == 8
    for key in DEFERRED:
        assert calculate_ratio(key, "v1", customer, current, SCOPE).code is CalculationCode.DEFERRED
    one = calculate_ratio(FormulaId.CURRENT, "v1", customer, current, SCOPE)
    revision = calculate_ratio(FormulaId.CURRENT, "v2", customer, current, SCOPE)
    assert revision.code is CalculationCode.VERSION and revision.identity != one.identity
    restricted = TrustedFinancialScope(frozenset({PUBLIC}))
    denied = calculate_ratio(FormulaId.CURRENT, "v1", customer, current, restricted)
    assert denied.access is INTERNAL and not denied.operands and denied.customer is None
    assert denied.code is CalculationCode.ACCESS
    assert (
        denied.identity
        == calculate_ratio(
            FormulaId.CURRENT, "v1", customer, _set(current, F.CURRENT_ASSETS, "999.01"), restricted
        ).identity
    )
    assert "999.01" not in repr(denied) and "ratio-test" not in repr(one)
    assert one.diagnostic() == {"formula": "current_ratio", "status": "calculated", "code": None}


def test_scale_and_arithmetic_invariants(
    case: tuple[Customer, StatementSelection, StatementSelection],
) -> None:
    customer, current, _ = case
    one = calculate_ratio(FormulaId.CURRENT, "v1", customer, current, SCOPE)
    scaled = _set(
        _set(current, F.CURRENT_ASSETS, "0.120", Scale.THOUSAND),
        F.CURRENT_LIABILITIES,
        "0.08",
        Scale.THOUSAND,
    )
    with localcontext() as ambient:
        ambient.prec = 2
        replay = calculate_ratio(FormulaId.CURRENT, "v1", customer, current, SCOPE)
        result = calculate_ratio(FormulaId.CURRENT, "v1", customer, scaled, SCOPE)
    assert one == replay
    assert result.value == one.value and result.identity != one.identity
    assert result.operands[0].normalized_units == Decimal(120)
    assert result.operands[0].value.amount.original == "0.120"
    assert result.operands[0].observation_date == current.period.end.value
    for factor in (2, 5, 10):
        expanded = _set(
            _set(current, F.CURRENT_ASSETS, str(120 * factor)),
            F.CURRENT_LIABILITIES,
            str(80 * factor),
        )
        assert (
            calculate_ratio(FormulaId.CURRENT, "v1", customer, expanded, SCOPE).value == one.value
        )
    half = _set(_set(current, F.CURRENT_ASSETS, "100.5"), F.CURRENT_LIABILITIES, "100")
    assert calculate_ratio(FormulaId.CURRENT, "v1", customer, half, SCOPE).display == Decimal(
        "1.00"
    )
    extreme = _set(
        _set(current, F.OPERATING_INCOME, "999999999999999999", Scale.BILLION),
        F.INTEREST,
        "0.000001",
    )
    actual = calculate_ratio(FormulaId.INTEREST, "v1", customer, extreme, SCOPE)
    assert actual.value == Decimal("999999999999999999000000000000000")


@pytest.mark.parametrize(
    ("field", "value", "formula", "status"),
    [
        (F.CURRENT_ASSETS, "0", FormulaId.CURRENT, CalculationStatus.CALCULATED),
        (F.CURRENT_LIABILITIES, "0", FormulaId.CURRENT, CalculationStatus.UNDEFINED),
        (F.CURRENT_LIABILITIES, "-1", FormulaId.CURRENT, CalculationStatus.INCOMPATIBLE),
        (F.INTEREST, "0", FormulaId.INTEREST, CalculationStatus.UNDEFINED),
        (F.INTEREST, "-1", FormulaId.INTEREST, CalculationStatus.INCOMPATIBLE),
        (F.REVENUE, "0", FormulaId.NET_MARGIN, CalculationStatus.UNDEFINED),
        (F.REVENUE, "-1", FormulaId.NET_MARGIN, CalculationStatus.INCOMPATIBLE),
    ],
)
def test_zero_and_negative_operands(
    field: F,
    value: str,
    formula: FormulaId,
    status: CalculationStatus,
    case: tuple[Customer, StatementSelection, StatementSelection],
) -> None:
    customer, current, _ = case
    result = calculate_ratio(formula, "v1", customer, _set(current, field, value), SCOPE)
    assert result.status is status
    assert result.value == (Decimal(0) if status is CalculationStatus.CALCULATED else None)


def test_missing_operands_equity_and_revisions(
    case: tuple[Customer, StatementSelection, StatementSelection],
) -> None:
    customer, current, opening = case
    for raw, liability, expected in (
        ("-100", "600", CalculationStatus.NOT_MEANINGFUL),
        ("0", "500", CalculationStatus.UNDEFINED),
    ):
        changed = _set(_set(current, F.EQUITY, raw), F.LIABILITIES, liability)
        assert (
            calculate_ratio(FormulaId.DEBT_EQUITY, "v1", customer, changed, SCOPE).status
            is expected
        )
        assert (
            calculate_ratio(FormulaId.ROE, "v1", customer, changed, SCOPE, opening=opening).status
            is expected
        )
    missing = current.statement.model_copy(
        update={
            "lines": tuple(
                line for line in current.statement.lines if line.field != F.CURRENT_LIABILITIES
            )
        }
    )
    result = calculate_ratio(
        FormulaId.CURRENT, "v1", customer, current.model_copy(update={"statement": missing}), SCOPE
    )
    assert result.code is CalculationCode.MISSING_OPERAND
    duplicate = current.statement.model_copy(
        update={
            "lines": current.statement.lines
            + (
                next(
                    line for line in current.statement.lines if line.field == F.CURRENT_LIABILITIES
                ),
            )
        }
    )
    denied = calculate_ratio(
        FormulaId.CURRENT,
        "v1",
        customer,
        current.model_copy(update={"statement": duplicate}),
        SCOPE,
    )
    assert denied.status is CalculationStatus.REVIEW
    conflict = opening.model_copy(
        update={
            "statement": opening.statement.model_copy(
                update={
                    "version": current.statement.version.model_copy(update={"edition": "old"}),
                }
            )
        }
    )
    assert (
        calculate_ratio(FormulaId.ROA, "v1", customer, current, SCOPE, opening=conflict).code
        is CalculationCode.REVISION
    )


def test_dates_currency_and_accounting_basis(
    case: tuple[Customer, StatementSelection, StatementSelection],
) -> None:
    customer, current, opening = case
    assert (
        calculate_ratio(FormulaId.ROA, "v1", customer, current, SCOPE).code
        is CalculationCode.MISSING_OPENING
    )
    short = current.model_copy(
        update={
            "period": current.period.model_copy(
                update={
                    "start": known(2026, 9, 1),
                }
            )
        }
    )
    assert (
        calculate_ratio(FormulaId.ROA, "v1", customer, short, SCOPE, opening=opening).code
        is CalculationCode.PERIOD
    )
    outside = opening.model_copy(
        update={
            "period": opening.period.model_copy(
                update={
                    "end": known(2025, 9, 29),
                }
            )
        }
    )
    assert (
        calculate_ratio(FormulaId.ROE, "v1", customer, current, SCOPE, opening=outside).code
        is CalculationCode.PERIOD
    )
    unknown = current.model_copy(
        update={
            "period": current.period.model_copy(
                update={
                    "statement_at": DateFact(state=DateState.UNKNOWN),
                }
            )
        }
    )
    assert (
        calculate_ratio(FormulaId.CURRENT, "v1", customer, unknown, SCOPE).code
        is CalculationCode.PERIOD
    )
    unsupported = current.model_copy(update={"accounting_basis": "unsupported"})
    assert (
        calculate_ratio(FormulaId.CURRENT, "v1", customer, unsupported, SCOPE).code
        is CalculationCode.BASIS
    )
    usd, _, _, _ = financial_corpus()
    result = calculate_ratio(FormulaId.CURRENT, "v1", usd[2], current, SCOPE)
    assert {"customer_mismatch", "currency_mismatch"} <= set(result.validation_codes)


def test_scheduled_subtotal_is_period_bound_and_rejects_duplicate_obligations() -> None:
    customers, periods, _, facilities = financial_corpus()
    borrower = customers[1]
    first, second = facilities[1], facilities[31]
    assert first.debt_service is not None
    subtotal = subtotal_scheduled_obligations((second, first), borrower, periods[1], SCOPE)
    assert subtotal.principal_units == Decimal(3200)
    assert subtotal.interest_units == Decimal(500)
    assert subtotal.total_units == Decimal(3700) and subtotal.access is INTERNAL
    assert subtotal == subtotal_scheduled_obligations((first, second), borrower, periods[1], SCOPE)
    with pytest.raises(ValueError, match="duplicate_facility_obligation"):
        subtotal_scheduled_obligations((first, first), borrower, periods[1], SCOPE)
    with pytest.raises(ValueError, match="incompatible_scheduled_obligation"):
        subtotal_scheduled_obligations((first,), borrower, periods[0], SCOPE)
    with pytest.raises(ValueError, match="schedule_source_ineligible"):
        subtotal_scheduled_obligations(
            (first,), borrower, periods[1], TrustedFinancialScope(frozenset({PUBLIC}))
        )
    with pytest.raises(ValueError, match="missing_scheduled_obligation"):
        subtotal_scheduled_obligations(
            (first.model_copy(update={"debt_service": None}),), borrower, periods[1], SCOPE
        )


def test_offline_synthetic_reference_evaluation() -> None:
    report = evaluate()
    assert report["requests"] == 660
    checks = report["checks"]
    assert isinstance(checks, dict)
    assert checks["expected_status"] == checks["round_trip"] == checks["replay_exact"] == 660
    assert (
        checks["numerical_denominator"]
        == checks["raw_exact_agreement"]
        == checks["display_exact_agreement"]
    )
    assert checks["rejection_denominator"] == checks["correct_rejection"]


def test_pdf_binding_validates_scope_before_monetary_grammar(
    case: tuple[Customer, StatementSelection, StatementSelection],
) -> None:
    customer, current, _ = case
    base = table_candidate("Synthetic statement placeholder")
    assert base.evidence.table is not None
    header = ("Entity", "Current Assets", "Reporting Period")
    row = (customer.display_name, "EUR 125.50", "FY-2026")
    table = base.evidence.table.model_copy(
        update={
            "source": base.evidence.table.source.model_copy(update={"block_type": BlockType.TABLE}),
            "original": Table(rows=(header, row), header_rows=1),
        }
    )
    evidence = base.evidence.model_copy(update={"table": table})
    candidate = base.model_copy(update={"evidence": evidence})
    scope = TrustedRetrievalScope(
        permitted_access=frozenset({evidence.scope.access}),
        targets=(
            CandidateSelection(
                version_id=evidence.scope.version.version_id,
                run_id=evidence.scope.extraction_run_id,
            ),
        ),
    )
    verifier = AsyncMock()

    def read(field: str = "current assets", subject: str = customer.display_name) -> object:
        return asyncio.run(
            attach_verified_statement_cell(
                verifier, scope, candidate, subject=subject, field=field, period_label="FY-2026"
            )
        )

    with pytest.raises(ValueError, match="statement_cell_unresolved"):
        read(subject="Fictional Different Borrower")
    with pytest.raises(ValueError, match="unsupported_statement_table"):
        read(field="minimum balance")
    value = asyncio.run(
        attach_verified_statement_cell(
            verifier,
            scope,
            candidate,
            subject=customer.display_name,
            field="current assets",
            period_label="FY-2026",
        )
    )
    verifier.verify_evidence.assert_awaited_with(scope, (candidate,))
    assert value.amount.value == Decimal("125.50") and isinstance(value.evidence, DocumentSource)

    def selection_for(amount: object) -> StatementSelection:
        return current.model_copy(
            update={
                "statement": current.statement.model_copy(
                    update={
                        "lines": tuple(
                            line.model_copy(update={"value": amount})
                            if line.field is F.CURRENT_ASSETS
                            else line
                            for line in current.statement.lines
                        )
                    }
                )
            }
        )

    selected = selection_for(value)
    approved = TrustedFinancialScope(SCOPE.permitted_access, frozenset({selected.fingerprint}))
    result = calculate_ratio(FormulaId.CURRENT, "v1", customer, selected, approved)
    assert result.value == Decimal("1.56875")
    altered_source = value.evidence.model_copy(update={"period_label": "FY-2025"})
    invalid = selection_for(value.model_copy(update={"evidence": altered_source}))
    rejected = calculate_ratio(
        FormulaId.CURRENT,
        "v1",
        customer,
        invalid,
        TrustedFinancialScope(SCOPE.permitted_access, frozenset({invalid.fingerprint})),
    )
    assert rejected.code is CalculationCode.EVIDENCE and not rejected.operands
