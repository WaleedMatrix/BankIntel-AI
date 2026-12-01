"""Trusted evidence and period compatibility checks shared by financial calculations."""

from collections.abc import Iterable
from datetime import date

from bankintel.documents.manifest import AccessClassification

from .evidence import DatasetSource, DocumentSource, Evidence, SyntheticSource
from .parties import Customer
from .periods import ReportingPeriod
from .ratio_contracts import StatementSelection, TrustedFinancialScope
from .statements import StatementField as F

STOCK_FIELDS = frozenset({F.DEBT, F.EQUITY, F.CURRENT_ASSETS, F.CURRENT_LIABILITIES, F.ASSETS})


def access_of(sources: Iterable[Evidence]) -> AccessClassification:
    return (
        AccessClassification.INTERNAL
        if any(
            source.access is AccessClassification.INTERNAL
            or not isinstance(source, SyntheticSource)
            for source in sources
        )
        else AccessClassification.PUBLIC
    )


def selections_sources(selection: StatementSelection) -> tuple[Evidence, ...]:
    record = selection.statement
    return (selection.period.source, record.source, *(line.value.evidence for line in record.lines))


def closing_date(period: ReportingPeriod) -> date | None:
    fact = period.statement_at if period.statement_at is not None else period.end
    return fact.value if fact is not None else None


def supported_interval(period: ReportingPeriod) -> bool:
    if (
        period.start is None
        or period.end is None
        or period.start.value is None
        or period.end.value is None
    ):
        return False
    low, high = {"monthly": (28, 31), "quarterly": (89, 92), "annual": (365, 366)}.get(
        period.frequency, (0, 0)
    )
    return low <= (period.end.value - period.start.value).days + 1 <= high


def adjacent(current: ReportingPeriod, opening: ReportingPeriod) -> bool:
    earlier = closing_date(opening)
    return (
        current.start is not None
        and current.start.value is not None
        and earlier is not None
        and (current.start.value - earlier).days == 1
        and current.basis == opening.basis
        and (
            opening.frequency == "point_in_time"
            or (opening.frequency == current.frequency and supported_interval(opening))
        )
    )


def has_verified_sources(selection: StatementSelection, scope: TrustedFinancialScope) -> bool:
    return (
        all(isinstance(source, SyntheticSource) for source in selections_sources(selection))
        or selection.fingerprint in scope.verified_snapshots
    )


def compatible_operand_evidence(
    source: Evidence, field: F, period: ReportingPeriod, customer: Customer
) -> bool:
    if isinstance(source, SyntheticSource):
        return True
    subjects = {customer.display_name, customer.entity.key}
    if isinstance(source, DocumentSource):
        reference = source.citation
        return (
            reference.row is not None
            and source.subject in subjects
            and not reference.scope.review_required
            and source.unit in {"USD", "EUR", "GBP", "PKR", "JPY"}
            and source.value.startswith(f"{source.unit} ")
            and source.period_label is not None
            and source.period_label.casefold()
            == (period.fiscal_label or period.identity.key).casefold()
        )
    assert isinstance(source, DatasetSource)
    definition = source.observation.definition
    observed = definition.period
    if (
        definition.level != "institution"
        or definition.population not in subjects
        or definition.statement_basis != "standalone"
        or definition.assurance != "audited"
        or definition.qualifications
        or definition.revision not in {"as_published", "revised"}
        or observed.basis != period.basis
    ):
        return False
    if field in STOCK_FIELDS:
        return definition.measure == "stock" and observed.end == closing_date(period)
    return (
        definition.measure == "flow"
        and period.start is not None
        and period.end is not None
        and (observed.start, observed.end, observed.frequency)
        == (period.start.value, period.end.value, period.frequency)
    )
