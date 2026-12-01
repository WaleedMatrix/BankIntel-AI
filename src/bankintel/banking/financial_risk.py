"""Versioned synthetic signals derived from existing governed calculations."""

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.documents.manifest import AccessClassification

from .calculation_engine import calculate_ratio
from .evidence import AnalysisEvidenceUnavailable, Evidence, SyntheticSource
from .identity import CustomerId, EntityId, digest
from .parties import Customer
from .quantities import ExactDecimal
from .ratio_contracts import (
    ArithmeticDecimal,
    CalculationResult,
    StatementSelection,
    TrustedFinancialScope,
)
from .ratio_eligibility import access_of, adjacent, selections_sources, supported_interval
from .ratio_formulas import FORMULAS, FormulaId
from .requirements import Operator

_VERSION = "v1"
_RATIOS = tuple(key[0] for key in FORMULAS if key[1] == _VERSION)


class RiskStatus(StrEnum):
    SIGNAL = "threshold_triggered"
    WITHIN = "threshold_not_triggered"
    UNAVAILABLE = "unavailable"
    INCOMPATIBLE = "incompatible_inputs"


class RiskRule(Contract):
    formula: FormulaId
    operator: Literal[Operator.LESS, Operator.AT_MOST, Operator.GREATER, Operator.AT_LEAST]
    threshold: ExactDecimal


class RiskRegistry(Contract):
    synthetic: Literal[True] = True
    version: Key
    rules: Annotated[tuple[RiskRule, ...], Field(min_length=1, max_length=8)]
    margin_drop_points: ExactDecimal | None = None

    @model_validator(mode="after")
    def supported_rules(self) -> Self:
        formulas = {rule.formula for rule in self.rules}
        if len(formulas) != len(self.rules) or not formulas.issubset(_RATIOS):
            raise ValueError("unsupported_or_duplicate_risk_rule")
        if self.margin_drop_points is not None and self.margin_drop_points < 0:
            raise ValueError("negative_deterioration_trigger")
        return self

    @property
    def fingerprint(self) -> str:
        return digest(self.model_dump(mode="json"))


DEFAULT_RISK_REGISTRY = RiskRegistry(
    version="synthetic-risk-v1",
    rules=(
        RiskRule(formula=FormulaId.CURRENT, operator=Operator.LESS, threshold=Decimal("1")),
        RiskRule(formula=FormulaId.DEBT_EQUITY, operator=Operator.GREATER, threshold=Decimal("2")),
        RiskRule(formula=FormulaId.INTEREST, operator=Operator.LESS, threshold=Decimal("1.5")),
        RiskRule(formula=FormulaId.GROSS_MARGIN, operator=Operator.LESS, threshold=Decimal("15")),
        RiskRule(formula=FormulaId.NET_MARGIN, operator=Operator.LESS, threshold=Decimal("5")),
        RiskRule(formula=FormulaId.CASH_RATIO, operator=Operator.LESS, threshold=Decimal("1")),
        RiskRule(formula=FormulaId.ROA, operator=Operator.LESS, threshold=Decimal("2")),
        RiskRule(formula=FormulaId.ROE, operator=Operator.LESS, threshold=Decimal("5")),
    ),
    margin_drop_points=Decimal("5"),
)


class FinancialAnalysisRequest(Contract):
    selection_id: Sha256
    include_deterioration: bool = False


class FinancialSelection(Contract):
    customer: Customer = Field(repr=False)
    current: StatementSelection = Field(repr=False)
    opening: StatementSelection | None = Field(default=None, repr=False)

    @property
    def key(self) -> str:
        return digest(("bankintel-financial-selection-v1", self.model_dump(mode="json")))


@dataclass(frozen=True)
class TrustedRiskScope:
    financial: TrustedFinancialScope
    selections: tuple[FinancialSelection, ...]
    registry: RiskRegistry = DEFAULT_RISK_REGISTRY


class RiskIndicator(Contract):
    category: Literal[
        "liquidity", "leverage", "coverage", "profitability", "operating-cash-flow", "deterioration"
    ]
    status: RiskStatus
    calculation_ids: tuple[Sha256, ...]
    threshold: ExactDecimal
    operator: Operator
    unit: Literal["multiple", "percent", "percentage_points"]
    value: ArithmeticDecimal | None = Field(default=None, repr=False)
    code: Key | None = None


class FinancialRiskAssessment(Contract):
    selection_id: Sha256
    subject: CustomerId = Field(repr=False)
    entity: EntityId = Field(repr=False)
    sources: tuple[Evidence, ...] = Field(repr=False)
    access: AccessClassification
    registry: RiskRegistry
    indicators: tuple[RiskIndicator, ...]
    calculations: tuple[CalculationResult, ...] = Field(repr=False)
    review_required: Literal[True] = True


def _select(request: FinancialAnalysisRequest, scope: TrustedRiskScope) -> FinancialSelection:
    matches = [item for item in scope.selections if item.key == request.selection_id]
    if len(matches) != 1:
        raise AnalysisEvidenceUnavailable()
    selected = matches[0]
    statements = (
        (selected.current, selected.opening)
        if selected.opening is not None
        else (selected.current,)
    )
    sources = (
        selected.customer.source,
        *(source for item in statements for source in selections_sources(item)),
    )
    if any(
        not isinstance(source, SyntheticSource)
        or source.access not in scope.financial.permitted_access
        for source in sources
    ):
        raise AnalysisEvidenceUnavailable()
    return selected


def _calculate(
    selected: FinancialSelection, scope: TrustedFinancialScope
) -> tuple[CalculationResult, ...]:
    return tuple(
        calculate_ratio(
            formula, _VERSION, selected.customer, selected.current, scope, opening=selected.opening
        )
        for formula in _RATIOS
    )


def calculate_financial_ratios(
    request: FinancialAnalysisRequest, scope: TrustedRiskScope
) -> tuple[CalculationResult, ...]:
    """Run all eight versioned Task 402 calculations for an authorized selection."""
    return _calculate(_select(request, scope), scope.financial)


def _test(value: Decimal, operator: Operator, threshold: Decimal) -> RiskStatus:
    triggered = {
        Operator.LESS: value < threshold,
        Operator.AT_MOST: value <= threshold,
        Operator.GREATER: value > threshold,
        Operator.AT_LEAST: value >= threshold,
    }[operator]
    return RiskStatus.SIGNAL if triggered else RiskStatus.WITHIN


def _indicator(rule: RiskRule, result: CalculationResult) -> RiskIndicator:
    definition = FORMULAS[(rule.formula, _VERSION)]
    value = result.value
    return RiskIndicator(
        category="operating-cash-flow"
        if rule.formula is FormulaId.CASH_RATIO
        else definition.domain,
        status=_test(value, rule.operator, rule.threshold)
        if value is not None
        else (
            RiskStatus.INCOMPATIBLE
            if result.status == "incompatible_inputs"
            else RiskStatus.UNAVAILABLE
        ),
        calculation_ids=(result.identity,),
        threshold=rule.threshold,
        operator=rule.operator,
        unit=definition.unit,
        value=value,
        code=result.code,
    )


def _deterioration(
    selected: FinancialSelection,
    current: CalculationResult,
    previous: CalculationResult | None,
    threshold: Decimal,
) -> RiskIndicator:
    value = None
    code = None
    status = RiskStatus.UNAVAILABLE
    opening = selected.opening
    if opening is None or previous is None:
        code = "previous_period_missing"
    elif (
        selected.current.period.frequency != opening.period.frequency
        or not supported_interval(opening.period)
        or not adjacent(selected.current.period, opening.period)
        or selected.current.statement.currency != opening.statement.currency
        or selected.current.statement.version.logical == opening.statement.version.logical
        or selected.current.accounting_basis != opening.accounting_basis
    ):
        status, code = RiskStatus.INCOMPATIBLE, "periods_not_comparable"
    elif previous.value is None or current.value is None:
        code = "margin_calculation_unavailable"
    else:
        with localcontext(Context(prec=120)):
            value = previous.value - current.value
        status = _test(value, Operator.GREATER, threshold)
    return RiskIndicator(
        category="deterioration",
        status=status,
        calculation_ids=(current.identity, previous.identity)
        if previous is not None
        else (current.identity,),
        threshold=threshold,
        operator=Operator.GREATER,
        unit="percentage_points",
        value=value,
        code=code,
    )


def assess_financial_risk(
    request: FinancialAnalysisRequest, scope: TrustedRiskScope
) -> FinancialRiskAssessment:
    """Evaluate synthetic cutoffs against exact values before display rounding."""
    selected = _select(request, scope)
    calculations = _calculate(selected, scope.financial)
    results = {result.formula: result for result in calculations}
    indicators = tuple(_indicator(rule, results[rule.formula]) for rule in scope.registry.rules)
    threshold = scope.registry.margin_drop_points
    if request.include_deterioration and threshold is not None:
        previous = None
        if selected.opening is not None:
            previous = calculate_ratio(
                FormulaId.NET_MARGIN, _VERSION, selected.customer, selected.opening, scope.financial
            )
            calculations += (previous,)
        indicators += (
            _deterioration(selected, results[FormulaId.NET_MARGIN], previous, threshold),
        )
    return FinancialRiskAssessment(
        selection_id=request.selection_id,
        subject=selected.customer.identity,
        entity=selected.customer.entity,
        sources=(
            selected.customer.source,
            selected.current.statement.source,
            selected.current.period.source,
            *(
                (selected.opening.statement.source, selected.opening.period.source)
                if selected.opening
                else ()
            ),
        ),
        access=access_of(
            (
                selected.customer.source,
                *selections_sources(selected.current),
                *(selections_sources(selected.opening) if selected.opening else ()),
            )
        ),
        registry=scope.registry,
        indicators=indicators,
        calculations=calculations,
    )
