"""Test banking contracts and independently annotated synthetic fixtures."""

import hashlib
import json
from decimal import Decimal, localcontext
from pathlib import Path

import pytest
from pydantic import ValidationError

from bankintel.banking.findings import AnalyticalFinding, FindingCategory
from bankintel.banking.identity import (
    CustomerId,
    FindingVersion,
    Identity,
    PeriodId,
    ReplayConflict,
    ReplayRegistry,
)
from bankintel.banking.periods import ReportingPeriod
from bankintel.banking.quantities import Amount, Count, Currency, Duration, Ratio, Scale
from bankintel.banking.requirements import (
    Applicability,
    Operator,
    PolicyRequirement,
    RegulatoryObligation,
)
from bankintel.banking.statements import StatementField
from bankintel.banking.validation import Code, validate_facility, validate_statement
from bankintel.documents.manifest import AccessClassification, DateFact, DateState
from scripts.banking_compliance_corpus import compliance_corpus
from scripts.banking_financial_corpus import financial_corpus, known, source
from scripts.evaluate_banking_data import evaluate


def test_identity_replay_and_versioning() -> None:
    customers, _, statements, _ = financial_corpus()
    one = customers[0]
    rebuilt = CustomerId.model_validate_json(one.identity.model_dump_json())
    assert rebuilt == one.identity
    assert rebuilt.logical_id == one.identity.logical_id != customers[1].identity.logical_id
    registry = ReplayRegistry()
    registry.add(rebuilt.logical_id, one)
    registry.add(rebuilt.logical_id, one)
    with pytest.raises(ReplayConflict, match="conflicting_identity_reuse"):
        registry.add(
            rebuilt.logical_id, one.model_copy(update={"display_name": "Fictional different"})
        )
    new_version = statements[0].version.model_copy(update={"edition": "v2"})
    assert new_version.logical == statements[0].version.logical
    assert new_version.version_id != statements[0].version.version_id


@pytest.mark.parametrize(
    "value", ["NaN", "Infinity", "1e3", 0.1, 1, "0.0000001", "1000000000000000000"]
)
def test_amount_rejects_nonexact_values_with_safe_errors(value: object) -> None:
    with pytest.raises(ValidationError) as caught:
        Amount.model_validate_json(json.dumps({"value": value, "currency": "GBP"}))
    assert "input_value=" not in str(caught.value)


def test_amount_round_trip_preserves_decimal_string_and_scale() -> None:
    amount = Amount(
        value=Decimal("-391.230000"),
        currency=Currency.GBP,
        scale=Scale.MILLION,
        original="(GBP 391.230000 million)",
    )
    assert Amount.model_validate_json(amount.model_dump_json()) == amount
    assert amount.model_dump(mode="json")["value"] == "-391.230000"
    with localcontext() as context:
        context.prec = 3
        assert amount.units == Decimal("-391230000")
    assert Amount(value=Decimal("2.1"), currency=Currency.PKR, scale=Scale.THOUSAND).units == 2100
    assert Count(value=1).kind == "count"
    assert Duration(value=1, unit="month").kind == "duration"
    assert Ratio(value=Decimal("1")).kind == "ratio"
    for attribute, invalid in (("currency", "XXX"), ("scale", "billions")):
        record = amount.model_dump(mode="json")
        record[attribute] = invalid
        with pytest.raises(ValidationError):
            Amount.model_validate_json(json.dumps(record))


def _period(**changes: object) -> ReportingPeriod:
    return ReportingPeriod.model_validate(
        {
            "identity": PeriodId(kind="period", key="p1"),
            "source": source("period-source"),
            "basis": "calendar",
            **changes,
        }
    )


def test_reporting_period_constraints() -> None:
    first, last = known(2025, 1, 1), known(2025, 3, 31)
    unknown = DateFact(state=DateState.UNKNOWN)
    na = DateFact(state=DateState.NOT_APPLICABLE)
    assert _period(frequency="point_in_time", statement_at=unknown).statement_at == unknown
    assert _period(frequency="quarterly", start=first, end=last, statement_at=last).end == last
    assert _period(frequency="monthly", start=first, end=unknown).end == unknown
    for inputs, code in (
        (
            {"frequency": "point_in_time", "start": first, "statement_at": last},
            "point_in_time_requires_statement_date",
        ),
        ({"frequency": "annual", "start": first}, "interval_requires_endpoints"),
        ({"frequency": "annual", "start": last, "end": first}, "reporting_period_reversed"),
        (
            {"frequency": "annual", "start": first, "end": last, "statement_at": first},
            "statement_date_differs_from_period_end",
        ),
        (
            {"frequency": "monthly", "start": na, "end": last},
            "reporting_date_must_be_known_or_unknown",
        ),
        (
            {"frequency": "annual", "start": first, "end": last, "fiscal_label": "fy25"},
            "fiscal_label_mismatch",
        ),
    ):
        with pytest.raises(ValidationError, match=code):
            _period(**inputs)


def test_statement_totals_valid_losses_and_missing_versus_zero() -> None:
    customers, periods, statements, facilities = financial_corpus()
    for i, field in ((2, StatementField.NET_INCOME), (3, StatementField.EQUITY)):
        record = statements[2 * i]
        assert next(line.value.amount.value for line in record.lines if line.field == field) < 0
        assert validate_statement(record, customers[i], periods[0]).valid
    zero = statements[10]
    assert (
        next(
            line.value.amount.value
            for line in zero.lines
            if line.field == StatementField.LIABILITIES
        )
        == 0
    )
    service = facilities[5].debt_service
    assert service is not None and service.principal.amount.value == 0
    assert facilities[5].model_copy(update={"debt_service": None}).debt_service is None
    incomplete = validate_statement(statements[13], customers[6], periods[1])
    assert incomplete.issues[0].code is Code.MISSING_FIELD and incomplete.accounting_checks == 5
    result = validate_statement(statements[0], customers[1], periods[1])
    assert {issue.code for issue in result.issues} == {
        Code.CUSTOMER_MISMATCH,
        Code.CURRENCY_MISMATCH,
        Code.PERIOD_MISMATCH,
    }
    assert result.accounting_checks == 0


def test_provenance_conflicts_and_no_classification_downgrade() -> None:
    customers, periods, statements, facilities = financial_corpus()
    record = statements[0]
    first, second = record.lines[:2]
    record = record.model_copy(
        update={
            "source": source("public-statement", AccessClassification.PUBLIC),
            "lines": (first, second.model_copy(update={"value": first.value}), *record.lines[2:]),
        }
    )
    result = validate_statement(record, customers[0], periods[0])
    codes = {issue.code for issue in result.issues}
    assert {Code.ACCESS_MISMATCH, Code.CONFLICTING_SOURCE} <= codes
    facility = facilities[0].model_copy(update={"outstanding": facilities[0].principal})
    result = validate_facility(facility, customers[1], periods[0])
    assert {issue.code for issue in result.issues} == {
        Code.CONFLICTING_SOURCE,
        Code.CUSTOMER_MISMATCH,
        Code.PERIOD_MISMATCH,
    }


def test_requirement_versions_exceptions_and_finding_status() -> None:
    cases = compliance_corpus()
    assert cases[3].policy is None
    assert cases[10].regulation.terms.review == "review_required"
    unknown, older, exception, comparison = (cases[i].policy for i in (7, 8, 9, 6))
    assert unknown and older and exception and comparison
    assert unknown.terms.effective_dates.effective_from.state is DateState.UNKNOWN
    assert older.policy.edition == "2025"
    assert exception.terms.exceptions == ("Document an approved fictional pilot exception.",)
    assert exception.access is AccessClassification.INTERNAL
    assert comparison.terms.threshold and comparison.terms.threshold.operator is Operator.AT_MOST
    assert PolicyRequirement.model_validate_json(comparison.model_dump_json()) == comparison
    obligation = cases[0].regulation
    assert RegulatoryObligation.model_validate_json(obligation.model_dump_json()) == obligation
    with pytest.raises(ValidationError, match="applicability_state_conflict"):
        Applicability(state="unknown", products=("pilot",))
    finding = AnalyticalFinding(
        version=FindingVersion(logical=Identity(kind="finding", key="f1"), edition="v1"),
        subject=CustomerId(kind="customer", key="example"),
        category=FindingCategory.MISSING_EVIDENCE,
        status="review_required",
        rule_version="v1",
        explanation="Required input missing.",
    )
    assert finding.review_required
    with pytest.raises(ValidationError):
        AnalyticalFinding.model_validate({**finding.model_dump(), "status": "certified"})


def test_corpus_matches_reference_and_replays_artifacts(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    result = evaluate(first)
    assert evaluate(second) == result
    assert result["financial_records"] == 96
    assert result["observed_invalid"] == 11
    assert result["mismatches"] == []
    manifest = json.loads((first / "manifest.json").read_bytes())
    assert manifest["export_policy"] == "explicit_approval_required"
    for name, expected in manifest["sha256"].items():
        first_bytes = (first / name).read_bytes()
        assert hashlib.sha256(first_bytes).hexdigest() == expected
        assert (second / name).read_bytes() == first_bytes
