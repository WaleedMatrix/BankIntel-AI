"""Deterministic record validation. Findings describe inputs, with no risk assessment."""

from collections import Counter
from decimal import Context, Decimal, localcontext
from enum import StrEnum
from typing import Literal

from bankintel.documents.identity import Contract
from bankintel.documents.manifest import AccessClassification

from .evidence import AttributedAmount, DatasetSource, DocumentSource, Evidence
from .facilities import LoanFacility
from .parties import Customer
from .periods import ReportingPeriod
from .statements import FinancialStatement
from .statements import StatementField as F


class Code(StrEnum):
    CUSTOMER_MISMATCH = "customer_mismatch"
    CURRENCY_MISMATCH = "currency_mismatch"
    PERIOD_MISMATCH = "period_mismatch"
    MISSING_FIELD = "missing_field"
    DUPLICATE_FIELD = "duplicate_field"
    INVALID_SIGN = "invalid_sign"
    INCONSISTENT_TOTAL = "inconsistent_total"
    REVERSED_DATES = "reversed_dates"
    CONFLICTING_SOURCE = "conflicting_source"
    ACCESS_MISMATCH = "access_mismatch"


class Issue(Contract):
    code: Code
    field: str | None = None
    severity: Literal["error"] = "error"


class Validation(Contract):
    issues: tuple[Issue, ...]
    accounting_checks: int = 0
    currency_checks: int = 0
    period_checks: int = 0

    @property
    def valid(self) -> bool:
        return not self.issues


_BALANCE = frozenset(
    (
        F.CASH,
        F.RECEIVABLES,
        F.INVENTORY,
        F.CURRENT_ASSETS,
        F.NONCURRENT_ASSETS,
        F.ASSETS,
        F.CURRENT_LIABILITIES,
        F.NONCURRENT_LIABILITIES,
        F.LIABILITIES,
        F.EQUITY,
        F.DEBT,
    )
)
_NONNEGATIVE = (_BALANCE - {F.EQUITY}) | {
    F.REVENUE,
    F.COST,
    F.EXPENSES,
    F.INTEREST,
    F.CAPEX,
}
_CORE = (F.ASSETS, F.LIABILITIES, F.EQUITY)
_FLOW_CORE = (F.REVENUE, F.NET_INCOME, F.OPERATING_CASH)
_ROLLUPS: tuple[tuple[F, tuple[F, ...], tuple[F, ...]], ...] = (
    (F.ASSETS, (F.LIABILITIES, F.EQUITY), ()),
    (F.ASSETS, (F.CURRENT_ASSETS, F.NONCURRENT_ASSETS), ()),
    (F.LIABILITIES, (F.CURRENT_LIABILITIES, F.NONCURRENT_LIABILITIES), ()),
    (F.GROSS, (F.REVENUE,), (F.COST,)),
    (F.OPERATING_INCOME, (F.GROSS,), (F.EXPENSES,)),
    (F.NET_CASH, (F.OPERATING_CASH, F.INVESTING_CASH, F.FINANCING_CASH), ()),
)


def _attribution(field: str, evidence: Evidence, parent: Evidence) -> tuple[Issue, ...]:
    issues: list[Issue] = []
    if (
        parent.access is AccessClassification.PUBLIC
        and evidence.access is AccessClassification.INTERNAL
    ):
        issues.append(Issue(code=Code.ACCESS_MISMATCH, field=field))
    if isinstance(evidence, DocumentSource) and evidence.field.casefold() != field.replace(
        "_", " "
    ):
        issues.append(Issue(code=Code.CONFLICTING_SOURCE, field=field))
    if isinstance(evidence, DatasetSource):
        definition = evidence.observation.definition
        expected = {
            "assets": F.ASSETS,
            "liabilities": F.LIABILITIES,
            "equity": F.EQUITY,
            "cash_equivalents": F.CASH,
            "net_income": F.NET_INCOME,
            "operating_income": F.OPERATING_INCOME,
        }.get(definition.institution_field or "")
        if expected is None or expected != field:
            issues.append(Issue(code=Code.CONFLICTING_SOURCE, field=field))
    return tuple(issues)


def source_location(evidence: Evidence) -> tuple[object, ...]:
    if isinstance(evidence, DatasetSource):
        item = evidence.observation
        return (
            "dataset",
            item.artifact.version,
            item.artifact.content_sha256,
            item.sheet,
            item.definition.coordinate,
        )
    if isinstance(evidence, DocumentSource):
        cite = evidence.citation
        return (
            "document",
            cite.version_id,
            cite.run_id,
            cite.reference.block_index,
            cite.row,
            cite.column,
            cite.span,
        )
    return ("synthetic", evidence.dataset, evidence.generator_version, evidence.record_key)


def _source_conflicts(values: tuple[tuple[str, AttributedAmount], ...]) -> list[Issue]:
    seen: dict[tuple[object, ...], tuple[str, Decimal]] = {}
    issues: list[Issue] = []
    for field, value in values:
        location = source_location(value.evidence)
        current = (field, value.amount.units)
        if seen.setdefault(location, current) != current:
            issues.append(Issue(code=Code.CONFLICTING_SOURCE, field=field))
    return issues


def validate_statement(
    record: FinancialStatement, customer: Customer, period: ReportingPeriod
) -> Validation:
    issues: list[Issue] = []
    if record.customer != customer.identity or record.entity != customer.entity:
        issues.append(Issue(code=Code.CUSTOMER_MISMATCH))
    if record.period != period.identity:
        issues.append(Issue(code=Code.PERIOD_MISMATCH))
    if record.currency != customer.reporting_currency:
        issues.append(Issue(code=Code.CURRENCY_MISMATCH))
    counts = Counter(line.field for line in record.lines)
    required = _CORE if period.frequency == "point_in_time" else (*_CORE, *_FLOW_CORE)
    for field in required:
        if field not in counts:
            issues.append(Issue(code=Code.MISSING_FIELD, field=field))
    for field, count in counts.items():
        if count > 1:
            issues.append(Issue(code=Code.DUPLICATE_FIELD, field=field))
    usable: dict[F, Decimal] = {}
    for line in record.lines:
        field, value = line.field, line.value
        issues.extend(_attribution(field, value.evidence, record.source))
        compatible = record.period == period.identity
        if value.amount.currency != record.currency:
            issues.append(Issue(code=Code.CURRENCY_MISMATCH, field=field))
            compatible = False
        if line.period not in {None, record.period} or (
            period.frequency == "point_in_time" and field not in _BALANCE
        ):
            issues.append(Issue(code=Code.PERIOD_MISMATCH, field=field))
            compatible = False
        if field in _NONNEGATIVE and value.amount.units < 0:
            issues.append(Issue(code=Code.INVALID_SIGN, field=field))
        if compatible and counts[field] == 1:
            usable[field] = value.amount.units
    issues.extend(_source_conflicts(tuple((line.field, line.value) for line in record.lines)))
    checks = 0
    with localcontext(Context(prec=40)):
        for total, adds, subtracts in _ROLLUPS:
            if all(field in usable for field in (total, *adds, *subtracts)):
                checks += 1
                if usable[total] != sum(usable[field] for field in adds) - sum(
                    usable[field] for field in subtracts
                ):
                    issues.append(Issue(code=Code.INCONSISTENT_TOTAL, field=total))
    return Validation(
        issues=tuple(issues),
        accounting_checks=checks,
        currency_checks=1 + len(record.lines),
        period_checks=1 + len(record.lines),
    )


def validate_facility(
    record: LoanFacility, borrower: Customer, period: ReportingPeriod
) -> Validation:
    issues: list[Issue] = []
    if record.borrower != borrower.identity or record.entity != borrower.entity:
        issues.append(Issue(code=Code.CUSTOMER_MISMATCH))
    period_checks = 1
    if record.period != period.identity:
        issues.append(Issue(code=Code.PERIOD_MISMATCH))
    originated, matures = record.originated.value, record.matures.value
    if originated is not None and matures is not None and originated > matures:
        issues.append(Issue(code=Code.REVERSED_DATES))
    values: tuple[tuple[str, AttributedAmount], ...] = (
        ("original_principal", record.principal),
        ("outstanding_balance", record.outstanding),
    )
    if record.debt_service is not None:
        service = record.debt_service
        period_checks += 1
        if service.period != record.period or period.frequency == "point_in_time":
            issues.append(Issue(code=Code.PERIOD_MISMATCH, field="debt_service"))
        values += (("principal_due", service.principal), ("interest_due", service.interest))
    for field, value in values:
        issues.extend(_attribution(field, value.evidence, record.source))
        if value.amount.currency != record.currency:
            issues.append(Issue(code=Code.CURRENCY_MISMATCH, field=field))
        if value.amount.units < 0:
            issues.append(Issue(code=Code.INVALID_SIGN, field=field))
    issues.extend(_source_conflicts(values))
    return Validation(
        issues=tuple(issues), currency_checks=len(values), period_checks=period_checks
    )
