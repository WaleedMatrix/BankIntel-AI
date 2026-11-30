"""Compare governed synthetic ratios with separately specified rational arithmetic."""

import argparse
import json
import platform
import tracemalloc
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from statistics import median
from time import perf_counter

from bankintel.banking.calculation_engine import calculate_ratio
from bankintel.banking.identity import digest
from bankintel.banking.parties import Customer, CustomerType
from bankintel.banking.ratio_contracts import (
    CalculationResult,
    StatementSelection,
    TrustedFinancialScope,
)
from bankintel.banking.ratio_formulas import FORMULAS, FormulaId
from bankintel.banking.statements import FinancialStatement
from bankintel.banking.validation import validate_statement
from bankintel.documents.manifest import AccessClassification
from scripts.banking_financial_corpus import financial_corpus

# Authored from the Task 401 fixture specification and the published Task 402 conventions.
# The reference does not read the implementation's registry, validation, or arithmetic.
_REFERENCE = {
    FormulaId.DEBT_EQUITY: ("total_debt", "total_equity", False, False),
    FormulaId.CURRENT: ("current_assets", "current_liabilities", False, False),
    FormulaId.INTEREST: ("operating_income", "interest_expense", False, False),
    FormulaId.GROSS_MARGIN: ("gross_profit", "revenue", True, False),
    FormulaId.NET_MARGIN: ("net_income", "revenue", True, False),
    FormulaId.CASH_RATIO: ("operating_cash_flow", "current_liabilities", False, False),
    FormulaId.ROA: ("net_income", "total_assets", True, True),
    FormulaId.ROE: ("net_income", "total_equity", True, True),
}
_SCALE = {"unit": 1, "thousand": 1000, "million": 10**6, "billion": 10**9}
_INVALID_STATEMENTS = {f"statement-{index:02}-2026" for index in (6, 7, 8, 9, 10, 12)}
_SCOPE = TrustedFinancialScope(frozenset({AccessClassification.INTERNAL}))


def _decimal(coefficient: int, exponent: int) -> Decimal:
    return Decimal((int(coefficient < 0), tuple(map(int, str(abs(coefficient)))), exponent))


def _expected_value(value: Fraction) -> tuple[Decimal, Decimal]:
    if not value:
        return Decimal(0), Decimal("0.00")
    magnitude = abs(value)
    exponent = len(str(magnitude.numerator)) - len(str(magnitude.denominator))
    if magnitude < Fraction(10) ** exponent:
        exponent -= 1
    exponent -= 49
    coefficient = round(value / (Fraction(10) ** exponent))
    raw = _decimal(coefficient, exponent)
    display = _decimal(round(Fraction(raw) * 100), -2)
    return raw, display


def _units(statement: FinancialStatement, field: str) -> Fraction | None:
    amount = next((item.value.amount for item in statement.lines if item.field == field), None)
    return Fraction(str(amount.value)) * _SCALE[amount.scale.value] if amount is not None else None


def reference(
    formula: FormulaId,
    customer: Customer,
    statement: FinancialStatement,
    opening: FinancialStatement | None,
) -> tuple[str, tuple[Decimal, Decimal] | None]:
    if formula not in _REFERENCE or customer.customer_type is CustomerType.INDIVIDUAL:
        return "unavailable", None
    n, d, percent, average = _REFERENCE[formula]
    if average and opening is None:
        return "unavailable", None
    numerator, denominator = _units(statement, n), _units(statement, d)
    if numerator is None or denominator is None:
        return "unavailable", None
    if getattr(statement.source, "record_key", "") in _INVALID_STATEMENTS:
        return "incompatible_inputs", None
    if average:
        assert opening is not None
        start = _units(opening, d)
        assert start is not None
        if d == "total_equity" and min(start, denominator) < 0:
            return "not_meaningful", None
        if d == "total_equity" and min(start, denominator) == 0:
            return "undefined", None
        denominator = (denominator + start) / 2
    if d == "total_equity" and denominator < 0:
        return "not_meaningful", None
    if not denominator:
        return "undefined", None
    return "calculated", _expected_value(numerator * (100 if percent else 1) / denominator)


def evaluate(*, measure: bool = False) -> dict[str, object]:
    customers, periods, statements, _ = financial_corpus()
    by_customer = {item.identity: item for item in customers}
    by_period = {item.identity: item for item in periods}
    selections = {
        (item.customer, item.period): StatementSelection(
            statement=item,
            period=by_period[item.period],
            accounting_basis="standalone_commercial_v1",
        )
        for item in statements
    }
    statuses: Counter[str] = Counter()
    by_formula: dict[str, Counter[str]] = {formula: Counter() for formula in FormulaId}
    checks: Counter[str] = Counter()
    signed_results: list[CalculationResult] = []
    single: list[float] = []
    validation: list[float] = []
    serialization: list[float] = []
    for record in statements:
        customer = by_customer[record.customer]
        current = selections[record.customer, record.period]
        opening = (
            selections[record.customer, periods[0].identity]
            if record.period == periods[1].identity
            else None
        )
        started = perf_counter()
        validate_statement(record, customer, current.period)
        validation.append(perf_counter() - started)
        for key in FormulaId:
            expected_status, expected = reference(
                key, customer, record, opening.statement if opening is not None else None
            )
            started = perf_counter()
            result = calculate_ratio(key, "v1", customer, current, _SCOPE, opening=opening)
            single.append(perf_counter() - started)
            statuses[result.status] += 1
            by_formula[key][result.status] += 1
            checks["expected_status"] += result.status == expected_status
            if expected is not None:
                checks["numerical_denominator"] += 1
                checks["raw_exact_agreement"] += result.value == expected[0]
                checks["display_exact_agreement"] += result.display == expected[1]
            else:
                checks["rejection_denominator"] += 1
                checks["correct_rejection"] += (
                    result.status == expected_status and result.value is None
                )
            checks["currency_preserved"] += result.currency == record.currency
            checks["period_preserved"] += result.period == current.period
            for operand in result.operands:
                parent = current if operand.statement == record.version else opening
                assert parent is not None
                supplied = next(
                    line.value for line in parent.statement.lines if line.field == operand.field
                )
                checks["operands"] += 1
                checks["scale_preserved"] += operand.value.amount.scale == supplied.amount.scale
                checks["source_preserved"] += operand.value == supplied
            checks["replay_exact"] += (
                calculate_ratio(key, "v1", customer, current, _SCOPE, opening=opening) == result
            )
            started = perf_counter()
            serialized = result.model_dump_json()
            serialization.append(perf_counter() - started)
            checks["round_trip"] += CalculationResult.model_validate_json(serialized) == result
            signed_results.append(result)
    report: dict[str, object] = {
        "requests": len(signed_results),
        "registered_versions": [f"{key}@{version}" for key, version in FORMULAS],
        "statuses": dict(statuses),
        "eligible": statuses["calculated"] + statuses["undefined"] + statuses["not_meaningful"],
        "by_formula": {key: dict(counts) for key, counts in by_formula.items()},
        "checks": dict(checks),
        "results_sha256": digest([result.model_dump(mode="json") for result in signed_results]),
    }
    if measure:
        workload = [
            (
                key,
                by_customer[item.statement.customer],
                item,
                selections.get((item.statement.customer, periods[0].identity))
                if item.period == periods[1]
                else None,
            )
            for item in selections.values()
            for key in FormulaId
        ]
        started = perf_counter()
        batch = [
            calculate_ratio(key, "v1", subject, item, _SCOPE, opening=prior)
            for key, subject, item, prior in workload
        ]
        elapsed = perf_counter() - started
        tracemalloc.start()
        try:
            for key, subject, item, prior in workload:
                calculate_ratio(key, "v1", subject, item, _SCOPE, opening=prior)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        report["performance"] = {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "single_median_us": median(single) * 10**6,
            "batch_seconds": elapsed,
            "batch_requests": len(batch),
            "requests_per_second": len(batch) / elapsed,
            "statement_validation_median_us": median(validation) * 10**6,
            "result_serialization_median_us": median(serialization) * 10**6,
            "streaming_peak_traced_python_bytes": peak,
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--measure", action="store_true")
    args = parser.parse_args()
    report = evaluate(measure=args.measure)
    text = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    checks = report["checks"]
    assert isinstance(checks, dict)
    if not (
        checks["expected_status"]
        == checks["replay_exact"]
        == checks["round_trip"]
        == report["requests"]
        and checks["currency_preserved"] == checks["period_preserved"] == report["requests"]
        and checks["numerical_denominator"]
        == checks["raw_exact_agreement"]
        == checks["display_exact_agreement"]
        and checks["rejection_denominator"] == checks["correct_rejection"]
        and checks["operands"] == checks["scale_preserved"] == checks["source_preserved"]
    ):
        raise SystemExit("synthetic_calculation_expectation_mismatch")


if __name__ == "__main__":
    main()
