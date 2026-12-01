"""Independent synthetic reference controls for Phase 4 service composition."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from bankintel.banking.compliance import (
    ComparisonRequest,
    PolicySelection,
    TrustedComplianceScope,
    assess_compliance_gaps,
    compare_policy_requirements,
    extraction_review_key,
    obligation_key,
)
from bankintel.banking.compliance import (
    ComparisonStatus as C,
)
from bankintel.banking.evidence import AnalysisEvidenceUnavailable
from bankintel.banking.financial_risk import (
    FinancialAnalysisRequest,
    FinancialSelection,
    RiskRegistry,
    RiskRule,
    RiskStatus,
    TrustedRiskScope,
    assess_financial_risk,
    calculate_financial_ratios,
)
from bankintel.banking.parties import CustomerType
from bankintel.banking.quantities import Amount, Count, Currency, Duration, Scale
from bankintel.banking.ratio_contracts import StatementSelection, TrustedFinancialScope
from bankintel.banking.ratio_formulas import FormulaId
from bankintel.banking.regulatory_contracts import Temporal
from bankintel.banking.regulatory_extraction import extract
from bankintel.banking.reporting import AnalyticalReport, create_analytical_report
from bankintel.banking.requirements import Operator, Threshold
from bankintel.banking.statements import StatementField
from bankintel.documents.manifest import AccessClassification as Access
from bankintel.retrieval.evidence import prepare_snapshot
from scripts.banking_compliance_corpus import Scenario, compliance_corpus
from scripts.banking_financial_corpus import financial_corpus, known
from scripts.chunking_fixtures import fixture, text_block
from scripts.evaluate_financial_calculations import reference
from scripts.evaluate_regulatory_extraction import prepared_case
from scripts.regulatory_reference import corpus

_ORACLE = {
    "aligned": C.ALIGNED,
    "more_restrictive": C.STRICTER,
    "less_restrictive": C.GAP,
    "missing_policy": C.MISSING,
    "conflicting": C.CONFLICT,
    "different_applicability": C.GAP,
    "different_operator": C.REVIEW,
    "unknown_dates": C.REVIEW,
    "superseded": C.MISSING,
    "exception": C.REVIEW,
    "ambiguous_review": C.REVIEW,
}


def _compliance(case: Scenario) -> tuple[ComparisonRequest, TrustedComplianceScope]:
    return (
        ComparisonRequest(
            obligation_id=obligation_key(case.regulation),
            as_of=date(2026, 6, 1),
            category=CustomerType.SMALL_BUSINESS,
        ),
        TrustedComplianceScope(
            frozenset({Access.PUBLIC, Access.INTERNAL}),
            (case.regulation,),
            (PolicySelection(requirement=case.policy),) if case.policy is not None else (),
        ),
    )


@pytest.mark.parametrize("case", compliance_corpus(), ids=lambda case: case.case_id)
def test_compliance_corpus_reference(case: Scenario) -> None:
    request, scope = _compliance(case)
    result = assess_compliance_gaps(request, scope)
    assert result.status is _ORACLE[case.condition]
    assert result.review_required and result.regulation == case.regulation
    if case.condition == "exception":
        assert result.regulation == case.regulation


@pytest.mark.parametrize(
    ("field", "transform", "expected"),
    [
        ("threshold", "strict_floor", C.STRICTER),
        ("threshold", "equivalent_integer_floor", C.ALIGNED),
        ("threshold", "higher_cap", C.GAP),
        ("threshold", "strict_cap", C.STRICTER),
        ("threshold", "different_equality", C.CONFLICT),
        ("threshold", "same_currency_scale", C.ALIGNED),
        ("threshold", "different_currency", C.REVIEW),
        ("review-frequency", "shorter_review", C.STRICTER),
        ("review-frequency", "incompatible_review_unit", C.REVIEW),
        ("deadline", "earlier_deadline", C.STRICTER),
        ("approval", "different_approval", C.REVIEW),
        ("approval", "same_approval", C.ALIGNED),
    ],
)
def test_comparison_field_references(field: str, transform: str, expected: C) -> None:
    case = compliance_corpus()[0]
    assert case.policy is not None
    left, right = case.regulation.terms, case.policy.terms
    if field == "threshold":
        choices = {
            "strict_floor": (Operator.AT_LEAST, Operator.GREATER, 4),
            "equivalent_integer_floor": (Operator.AT_LEAST, Operator.GREATER, 3),
            "higher_cap": (Operator.AT_MOST, Operator.AT_MOST, 5),
            "strict_cap": (Operator.AT_MOST, Operator.LESS, 4),
            "different_equality": (Operator.EQUAL, Operator.EQUAL, 5),
        }
        if transform in choices:
            first, second, value = choices[transform]
            original = Threshold(operator=first, quantity=Count(value=4))
            updated = Threshold(operator=second, quantity=Count(value=value))
        else:
            original = Threshold(
                operator=Operator.AT_LEAST,
                quantity=Amount(value=Decimal(1), currency=Currency.PKR, scale=Scale.THOUSAND),
            )
            updated = Threshold(
                operator=Operator.AT_LEAST,
                quantity=Amount(
                    value=Decimal(1000),
                    currency=Currency.PKR if transform == "same_currency_scale" else Currency.USD,
                ),
            )
        left = left.model_copy(update={"threshold": original})
        right = right.model_copy(update={"threshold": updated})
    elif field == "review-frequency":
        right = right.model_copy(
            update={
                "review_frequency": Duration(
                    value=2, unit="month" if transform == "shorter_review" else "calendar_day"
                )
            }
        )
    elif field == "deadline":
        left = left.model_copy(update={"deadline": known(2026, 6, 10)})
        right = right.model_copy(update={"deadline": known(2026, 6, 9)})
    else:
        left = left.model_copy(update={"action": "obtain approval from the board"})
        right = right.model_copy(
            update={
                "action": "obtain approval from the board"
                if transform == "same_approval"
                else "obtain approval from the supervisor"
            }
        )
    case = replace(
        case,
        regulation=case.regulation.model_copy(update={"terms": left}),
        policy=case.policy.model_copy(update={"terms": right}),
    )
    assert case.policy is not None
    request, scope = _compliance(case)
    result = compare_policy_requirements(request, case.policy.version.version_id, scope)
    assert result.status is expected
    assert next(item for item in result.fields if item.field == field).status is expected


def _financial(
    index: int, *, prior: bool = True
) -> tuple[FinancialAnalysisRequest, TrustedRiskScope]:
    customers, periods, statements, _ = financial_corpus()
    customer = customers[index]
    earlier, later = periods
    current, opening = (
        StatementSelection(
            statement=next(
                item
                for item in statements
                if item.customer == customer.identity and item.period == period.identity
            ),
            period=period,
            accounting_basis="standalone_commercial_v1",
        )
        for period in (later, earlier)
    )
    selected = FinancialSelection(
        customer=customer, current=current, opening=opening if prior else None
    )
    scope = TrustedRiskScope(TrustedFinancialScope(frozenset({Access.INTERNAL})), (selected,))
    return FinancialAnalysisRequest(selection_id=selected.key, include_deterioration=True), scope


@pytest.mark.parametrize("batch", range(8))
def test_financial_corpus_reference(batch: int) -> None:
    for index in range(batch, 30, 8):
        _assert_financial_reference(index)


def _assert_financial_reference(index: int) -> None:
    request, scope = _financial(index)
    selected = scope.selections[0]
    assert selected.opening is not None
    results = calculate_financial_ratios(request, scope)
    assessment = assess_financial_risk(request, scope)
    assert len(results) == 8 and assessment.calculations[:8] == results
    assert len(assessment.indicators) == 9
    thresholds = {
        FormulaId.DEBT_EQUITY: (Decimal("2"), True),
        FormulaId.CURRENT: (Decimal("1"), False),
        FormulaId.INTEREST: (Decimal("1.5"), False),
        FormulaId.GROSS_MARGIN: (Decimal("15"), False),
        FormulaId.NET_MARGIN: (Decimal("5"), False),
        FormulaId.CASH_RATIO: (Decimal("1"), False),
        FormulaId.ROA: (Decimal("2"), False),
        FormulaId.ROE: (Decimal("5"), False),
    }
    for result in results:
        status, expected = reference(
            result.formula,
            selected.customer,
            selected.current.statement,
            selected.opening.statement,
        )
        assert result.status == status
        indicator = next(
            item for item in assessment.indicators if item.calculation_ids == (result.identity,)
        )
        if expected is None:
            assert indicator.status is (
                RiskStatus.INCOMPATIBLE
                if status == "incompatible_inputs"
                else RiskStatus.UNAVAILABLE
            )
        else:
            assert (result.value, result.display) == expected
            cutoff, high = thresholds[result.formula]
            triggered = expected[0] > cutoff if high else expected[0] < cutoff
            assert indicator.status is (RiskStatus.SIGNAL if triggered else RiskStatus.WITHIN)
    history = assessment.indicators[-1]
    _, earlier = reference(
        FormulaId.NET_MARGIN, selected.customer, selected.opening.statement, None
    )
    _, later = reference(FormulaId.NET_MARGIN, selected.customer, selected.current.statement, None)
    if earlier is None or later is None:
        assert history.status is RiskStatus.UNAVAILABLE
    else:
        assert history.status is (
            RiskStatus.SIGNAL if earlier[0] - later[0] > 5 else RiskStatus.WITHIN
        )
        assert history.calculation_ids[1] == assessment.calculations[-1].identity


@pytest.mark.parametrize(
    ("operator", "delta", "expected"),
    [
        (Operator.LESS, "0", RiskStatus.WITHIN),
        (Operator.AT_MOST, "0", RiskStatus.SIGNAL),
        (Operator.LESS, "0.000001", RiskStatus.SIGNAL),
        (Operator.GREATER, "-0.000001", RiskStatus.SIGNAL),
    ],
)
def test_risk_cutoff_uses_exact_unrounded_value(
    operator: Operator, delta: str, expected: RiskStatus
) -> None:
    request, scope = _financial(1)
    statement = scope.selections[0].current.statement
    balances = {line.field: line.value.amount.units for line in statement.lines}
    cutoff = balances[StatementField.CURRENT_ASSETS] / balances[StatementField.CURRENT_LIABILITIES]
    registry = RiskRegistry(
        version="synthetic-boundary-v1",
        rules=(
            RiskRule(
                formula=FormulaId.CURRENT,
                operator=operator,
                threshold=cutoff + Decimal(delta),
            ),
        ),
    )
    result = assess_financial_risk(request, replace(scope, registry=registry))
    assert result.indicators[0].status is expected
    assert result.indicators[0].value == cutoff


def test_unavailable_opening_and_incompatible_trend() -> None:
    request, scope = _financial(1, prior=False)
    result = assess_financial_risk(request, scope)
    assert result.indicators[-1].code == "previous_period_missing"
    assert sum(item.value is None for item in result.calculations) == 2
    request, scope = _financial(1)
    selected = scope.selections[0]
    incompatible = selected.model_copy(update={"opening": selected.current})
    scope = replace(scope, selections=(incompatible,))
    result = assess_financial_risk(
        request.model_copy(update={"selection_id": incompatible.key}), scope
    )
    assert result.indicators[-1].status is RiskStatus.INCOMPATIBLE
    assert result.indicators[-1].value is None


def test_conflicting_policy_and_explicit_nonapplicability() -> None:
    case = compliance_corpus()[0]
    request, scope = _compliance(case)
    assert case.policy is not None
    other = case.policy.model_copy(
        update={
            "version": case.policy.version.model_copy(update={"edition": "alternative"}),
            "terms": case.policy.terms.model_copy(update={"modality": "prohibited"}),
        }
    )
    conflict = assess_compliance_gaps(
        request, replace(scope, policies=(*scope.policies, PolicySelection(requirement=other)))
    )
    assert conflict.status is C.CONFLICT and len(conflict.policies) == 2
    result = assess_compliance_gaps(
        request.model_copy(update={"category": CustomerType.CORPORATE}), scope
    )
    assert result.status is C.NOT_APPLICABLE and not result.policies


def test_multiple_expired_policies_are_missing_on_selected_date() -> None:
    case = next(item for item in compliance_corpus() if item.condition == "superseded")
    request, scope = _compliance(case)
    assert case.policy is not None
    other = case.policy.model_copy(
        update={
            "version": case.policy.version.model_copy(update={"edition": "earlier-expired"}),
            "terms": case.policy.terms.model_copy(update={"modality": "prohibited"}),
        }
    )
    selected = replace(scope, policies=(*scope.policies, PolicySelection(requirement=other)))
    result = assess_compliance_gaps(request, selected)
    assert result.status is C.MISSING
    assert result.fields[0].code == "no_policy_on_selected_date"


def test_unauthorized_and_unissued_selectors_are_opaque() -> None:
    case = compliance_corpus()[0]
    request, scope = _compliance(case)
    assert case.policy is not None
    restricted = replace(scope, permitted_access=frozenset({Access.PUBLIC}))
    report = create_analytical_report(request, restricted)
    assert report.access is Access.PUBLIC and report.findings[0] == assess_compliance_gaps(
        request, replace(restricted, policies=())
    )
    assert case.policy.terms.evidence[0].model_dump_json() not in report.model_dump_json()
    with pytest.raises(AnalysisEvidenceUnavailable, match="^analysis_evidence_unavailable$"):
        compare_policy_requirements(request, case.policy.version.version_id, restricted)
    with pytest.raises(AnalysisEvidenceUnavailable, match="^analysis_evidence_unavailable$"):
        create_analytical_report(request.model_copy(update={"obligation_id": "a" * 64}), scope)
    financial, risk_scope = _financial(1)
    with pytest.raises(AnalysisEvidenceUnavailable, match="^analysis_evidence_unavailable$"):
        create_analytical_report(
            financial,
            replace(risk_scope, financial=TrustedFinancialScope(frozenset({Access.PUBLIC}))),
        )


def test_qualified_extraction_keeps_source_and_review() -> None:
    case = next(item for item in corpus(final=False) if item.exception is not None)
    snapshot, authority = prepared_case(case)
    record = extract(snapshot, authority)[0]
    request = ComparisonRequest(obligation_id=record.identity, as_of=date(2026, 6, 1))
    scope = TrustedComplianceScope(frozenset({record.scope.access}), (record,), ())
    report = create_analytical_report(request, scope)
    assert report.findings == (assess_compliance_gaps(request, scope),)
    assert report.findings[0].status is C.REVIEW
    assert report.subject == record.scope.version and report.access is record.scope.access
    assert tuple(item.citation for item in record.support) == report.citations
    assert any(item.quote == case.exception for item in report.citations)


def test_reviewed_extraction_compares_only_same_relative_deadline() -> None:
    case = compliance_corpus()[0]
    assert case.policy is not None
    item = fixture(
        "synthetic-deadline",
        (
            text_block(
                "7.1 Banks must report an incident for corporate customers "
                "within 5 business days after detection.",
                page=2,
                section=("Synthetic rulebook",),
            ),
        ),
        dates=case.regulation.terms.effective_dates,
    )
    snapshot = prepare_snapshot(item.record, item.attempt, item.selection, successors=())
    _, authority = prepared_case(corpus(final=False)[0])
    authority = authority.model_copy(
        update={
            "document": snapshot.scope.version,
            "artifact_sha256": snapshot.scope.artifact_sha256,
        }
    )
    record = extract(snapshot, authority)[0]
    assert record.obligation is not None
    assert record.temporal == Temporal(
        kind="deadline", duration=Duration(value=5, unit="business_day"), event="detection"
    )
    policy = case.policy.model_copy(
        update={
            "terms": record.obligation.terms.model_copy(
                update={
                    "evidence": case.policy.terms.evidence,
                    "review": "reference_only",
                }
            ),
        }
    )
    selection = PolicySelection(
        requirement=policy,
        schedule=Temporal(
            kind="deadline",
            duration=Duration(value=4, unit="business_day"),
            event="detection",
        ),
    )
    request = ComparisonRequest(
        obligation_id=record.identity,
        as_of=date(2026, 6, 1),
        category=CustomerType.CORPORATE,
    )
    scope = TrustedComplianceScope(frozenset({Access.INTERNAL}), (record,), (selection,))
    assert assess_compliance_gaps(request, scope).status is C.REVIEW
    reviewed = replace(scope, reviewed_extractions=frozenset({extraction_review_key(record)}))
    report = create_analytical_report(request, reviewed)
    comparison = report.findings[0]
    assert comparison.status is C.STRICTER
    assert comparison.fields[-1].field == "schedule"
    assert report.citations and all(
        item.reference.page.page_number == 2 for item in report.citations
    )
    altered = record.model_copy(update={"diagnostic": "altered-after-review"})
    assert (
        assess_compliance_gaps(request, replace(reviewed, obligations=(altered,))).status
        is C.REVIEW
    )
    foreign_event = selection.model_copy(
        update={
            "schedule": selection.schedule.model_copy(update={"event": "approval"}),
        }
    )
    assert (
        assess_compliance_gaps(request, replace(reviewed, policies=(foreign_event,))).status
        is C.REVIEW
    )


def test_reports_round_trip_and_bind_provenance() -> None:
    request, scope = _compliance(compliance_corpus()[0])
    policy = create_analytical_report(request, scope)
    financial, risk_scope = _financial(1)
    risk = create_analytical_report(financial, risk_scope)
    for report in (policy, risk):
        assert AnalyticalReport.model_validate_json(report.model_dump_json()) == report
        assert report.access is Access.INTERNAL and report.review_required
        assert report.evidence and report.rule_versions
    assert policy.source_classifications == (Access.INTERNAL, Access.PUBLIC)
    assert risk == create_analytical_report(financial, risk_scope)
    assert (
        risk.identity
        != create_analytical_report(
            financial.model_copy(update={"include_deterioration": False}), risk_scope
        ).identity
    )
    assert {item.identity for item in risk.calculations} == {
        identity
        for indicator in assess_financial_risk(financial, risk_scope).indicators
        for identity in indicator.calculation_ids
    }
