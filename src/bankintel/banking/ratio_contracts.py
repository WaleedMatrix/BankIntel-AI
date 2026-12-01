"""Calculation snapshots, trusted grants and immutable audit records."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, PlainSerializer, model_validator

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.documents.manifest import AccessClassification

from .evidence import AttributedAmount
from .identity import CustomerId, EntityId, StatementVersion, digest
from .periods import ReportingPeriod
from .quantities import Currency
from .ratio_formulas import FormulaId
from .statements import FinancialStatement, StatementField
from .validation import Code

ArithmeticDecimal = Annotated[
    Decimal,
    Field(allow_inf_nan=False, max_digits=160),
    PlainSerializer(lambda value: format(value, "f")),
]


class StatementSelection(Contract):
    statement: FinancialStatement = Field(repr=False)
    period: ReportingPeriod = Field(repr=False)
    accounting_basis: Literal["standalone_commercial_v1", "unsupported"]

    @property
    def fingerprint(self) -> str:
        return digest(self.model_dump(mode="json"))


@dataclass(frozen=True)
class TrustedFinancialScope:
    """Server-owned scope. A grant covers a reverified, semantically bound snapshot."""

    permitted_access: frozenset[AccessClassification]
    verified_snapshots: frozenset[str] = frozenset()


class CalculationStatus(StrEnum):
    CALCULATED = "calculated"
    UNAVAILABLE = "unavailable"
    INCOMPATIBLE = "incompatible_inputs"
    UNDEFINED = "undefined"
    NOT_MEANINGFUL = "not_meaningful"
    REVIEW = "review_required"


class CalculationCode(StrEnum):
    DEFERRED = "formula_deferred"
    VERSION = "unknown_formula_version"
    ACCESS = "evidence_access_denied"
    EVIDENCE = "source_eligibility_unconfirmed"
    SUBJECT = "unsupported_entity_type"
    BASIS = "unsupported_accounting_basis"
    INVALID_RECORD = "invalid_statement"
    MISSING_OPERAND = "missing_operand"
    MISSING_OPENING = "missing_opening_statement"
    PERIOD = "incompatible_reporting_period"
    REVISION = "conflicting_statement_selection"
    ZERO = "zero_denominator"
    EQUITY = "negative_equity"
    ARITHMETIC = "arithmetic_limit"


class Operand(Contract):
    role: Literal["numerator", "denominator", "opening_denominator"]
    field: StatementField
    statement: StatementVersion = Field(repr=False)
    period: ReportingPeriod = Field(repr=False)
    observation_date: date | None = Field(default=None, repr=False)
    value: AttributedAmount = Field(repr=False)
    normalized_units: ArithmeticDecimal = Field(repr=False)


class CalculationResult(Contract):
    identity: Sha256
    schema_version: Literal[1] = 1
    formula: FormulaId
    formula_version: Key
    arithmetic: Literal["decimal50_half_even_display2_v1"] = "decimal50_half_even_display2_v1"
    status: CalculationStatus
    code: CalculationCode | None = None
    access: AccessClassification
    customer: CustomerId | None = Field(default=None, repr=False)
    entity: EntityId | None = Field(default=None, repr=False)
    selected_versions: tuple[StatementVersion, ...] = Field(default=(), repr=False)
    period: ReportingPeriod | None = Field(default=None, repr=False)
    currency: Currency | None = None
    operands: tuple[Operand, ...] = Field(default=(), repr=False)
    value: ArithmeticDecimal | None = Field(default=None, repr=False)
    display: ArithmeticDecimal | None = Field(default=None, repr=False)
    unit: Literal["multiple", "percent"] | None = None
    limitations: tuple[str, ...] = ()
    validation_codes: tuple[Code, ...] = ()

    @model_validator(mode="after")
    def consistent_outcome(self) -> Self:
        produced = self.value is not None and self.display is not None
        if produced != (self.status is CalculationStatus.CALCULATED):
            raise ValueError("calculation_outcome_mismatch")
        if not produced and (self.value is not None or self.display is not None):
            raise ValueError("partial_calculation_value")
        if (self.code is None) != produced:
            raise ValueError("calculation_diagnostic_mismatch")
        return self

    def diagnostic(self) -> dict[str, str | None]:
        return {
            "formula": self.formula.value,
            "status": self.status.value,
            "code": self.code.value if self.code is not None else None,
        }
