"""Deterministic and non-persistent ratio evaluation for trusted callers."""

from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)
from typing import Literal

from bankintel.documents.manifest import AccessClassification

from .identity import digest
from .parties import Customer
from .ratio_contracts import CalculationCode as Code
from .ratio_contracts import CalculationResult, Operand, StatementSelection, TrustedFinancialScope
from .ratio_contracts import CalculationStatus as Status
from .ratio_eligibility import (
    STOCK_FIELDS,
    access_of,
    adjacent,
    closing_date,
    compatible_operand_evidence,
    has_verified_sources,
    selections_sources,
    supported_interval,
)
from .ratio_formulas import DEFERRED, FORMULAS, FormulaId
from .statements import StatementField, StatementLine
from .validation import Code as ValidationCode
from .validation import validate_statement

_POLICY = "decimal50_half_even_display2_v1"
_ARITHMETIC = Context(
    prec=50,
    rounding=ROUND_HALF_EVEN,
    Emin=-100,
    Emax=100,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


def _ratio(numerator: Decimal, denominator: Decimal, *, percent: bool) -> tuple[Decimal, Decimal]:
    with localcontext(_ARITHMETIC):
        value = (numerator * (100 if percent else 1)) / denominator
        return value, value.quantize(Decimal("0.01"))


def _opaque_result(
    formula: FormulaId, version: str, access: AccessClassification, code: Code
) -> CalculationResult:
    return CalculationResult(
        identity=digest(("bankintel-ratio-withheld-v1", formula, version, access, code)),
        formula=formula,
        formula_version=version,
        status=Status.REVIEW,
        access=access,
        code=code,
    )


def calculate_ratio(
    formula: FormulaId,
    version: str,
    customer: Customer,
    current: StatementSelection,
    scope: TrustedFinancialScope,
    *,
    opening: StatementSelection | None = None,
) -> CalculationResult:
    """Calculate against explicit immutable snapshots selected by a trusted caller."""
    definition = FORMULAS.get((formula, version))
    use_opening = definition is not None and definition.period_rule == "interval_and_average"
    selections = (current, opening) if use_opening and opening is not None else (current,)
    sources = (
        customer.source,
        *(s for selected in selections for s in selections_sources(selected)),
    )
    access = access_of(sources)
    if access not in scope.permitted_access or any(
        source.access not in scope.permitted_access for source in sources
    ):
        return _opaque_result(formula, version, access, Code.ACCESS)
    if any(not has_verified_sources(selected, scope) for selected in selections):
        return _opaque_result(formula, version, access, Code.EVIDENCE)

    identity = digest(
        (
            "bankintel-ratio-v1",
            formula,
            version,
            _POLICY,
            customer.model_dump(mode="json"),
            tuple(selected.fingerprint for selected in selections),
        )
    )
    operands: tuple[Operand, ...] = ()
    validation_codes: tuple[ValidationCode, ...] = ()

    def outcome(
        status: Status,
        code: Code | None = None,
        result: tuple[Decimal, Decimal] | None = None,
    ) -> CalculationResult:
        return CalculationResult(
            identity=identity,
            formula=formula,
            formula_version=version,
            status=status,
            code=code,
            access=access,
            customer=customer.identity,
            entity=customer.entity,
            selected_versions=tuple(item.statement.version for item in selections),
            period=current.period,
            currency=current.statement.currency,
            operands=operands,
            value=result[0] if result is not None else None,
            display=result[1] if result is not None else None,
            unit=definition.unit if definition is not None else None,
            limitations=(definition.limitation,)
            if definition is not None
            else ((DEFERRED[formula],) if formula in DEFERRED else ()),
            validation_codes=validation_codes,
        )

    if definition is None:
        return outcome(Status.UNAVAILABLE, Code.DEFERRED if formula in DEFERRED else Code.VERSION)
    if customer.customer_type not in definition.applicable_entities:
        return outcome(Status.UNAVAILABLE, Code.SUBJECT)
    if any(item.accounting_basis != definition.accounting_basis for item in selections):
        return outcome(Status.INCOMPATIBLE, Code.BASIS)
    period = current.period
    if (definition.period_rule != "same_date" and not supported_interval(period)) or (
        definition.period_rule != "same_interval" and closing_date(period) is None
    ):
        return outcome(Status.INCOMPATIBLE, Code.PERIOD)

    if use_opening:
        if opening is None:
            return outcome(Status.UNAVAILABLE, Code.MISSING_OPENING)
        if opening.statement.version.logical == current.statement.version.logical:
            return outcome(Status.REVIEW, Code.REVISION)
        if not adjacent(period, opening.period):
            return outcome(Status.INCOMPATIBLE, Code.PERIOD)

    inputs: tuple[tuple[StatementSelection, StatementField], ...] = (
        (current, definition.numerator),
        (current, definition.denominator),
    )
    if use_opening and opening is not None:
        inputs += ((opening, definition.denominator),)
    matched: list[StatementLine] = []
    for selection, field in inputs:
        candidates = [line for line in selection.statement.lines if line.field == field]
        if not candidates:
            return outcome(Status.UNAVAILABLE, Code.MISSING_OPERAND)
        if len(candidates) != 1:
            validation_codes = (ValidationCode.DUPLICATE_FIELD,)
            return outcome(Status.REVIEW, Code.INVALID_RECORD)
        matched.append(candidates[0])

    issues = tuple(
        issue
        for selection in selections
        for issue in validate_statement(selection.statement, customer, selection.period).issues
    )
    if issues:
        validation_codes = tuple(sorted({issue.code for issue in issues}))
        if (
            ValidationCode.CONFLICTING_SOURCE in validation_codes
            or ValidationCode.ACCESS_MISMATCH in validation_codes
        ):
            return outcome(Status.REVIEW, Code.INVALID_RECORD)
        return outcome(Status.INCOMPATIBLE, Code.INVALID_RECORD)
    if any(
        not compatible_operand_evidence(line.value.evidence, field, selection.period, customer)
        for (selection, field), line in zip(inputs, matched, strict=True)
    ):
        return _opaque_result(formula, version, access, Code.EVIDENCE)

    roles: tuple[Literal["numerator", "denominator", "opening_denominator"], ...] = (
        "numerator",
        "denominator",
        "opening_denominator",
    )
    operands = tuple(
        Operand(
            role=roles[index],
            field=field,
            statement=selection.statement.version,
            period=selection.period,
            observation_date=closing_date(selection.period) if field in STOCK_FIELDS else None,
            value=line.value,
            normalized_units=line.value.amount.units,
        )
        for index, ((selection, field), line) in enumerate(zip(inputs, matched, strict=True))
    )
    numerator = operands[0].normalized_units
    balances = tuple(operand.normalized_units for operand in operands[1:])
    if definition.denominator_policy == "positive_equity_required" and any(
        value < 0 for value in balances
    ):
        return outcome(Status.NOT_MEANINGFUL, Code.EQUITY)
    if definition.denominator_policy == "positive_equity_required" and any(
        value == 0 for value in balances
    ):
        return outcome(Status.UNDEFINED, Code.ZERO)
    try:
        with localcontext(_ARITHMETIC):
            denominator = sum(balances, Decimal(0)) / len(balances)
        if denominator == 0:
            return outcome(Status.UNDEFINED, Code.ZERO)
        result = _ratio(numerator, denominator, percent=definition.unit == "percent")
    except DecimalException:
        return outcome(Status.INCOMPATIBLE, Code.ARITHMETIC)
    return outcome(Status.CALCULATED, result=result)
