"""Subtotal explicit synthetic schedules. Completeness is outside this boundary."""

from decimal import Context, Decimal, localcontext

from pydantic import Field

from bankintel.documents.identity import Contract
from bankintel.documents.manifest import AccessClassification

from .evidence import SyntheticSource
from .facilities import DebtService, LoanFacility
from .identity import CustomerId, EntityId, FacilityVersion
from .parties import Customer
from .periods import ReportingPeriod
from .quantities import Currency
from .ratio_contracts import ArithmeticDecimal, TrustedFinancialScope
from .ratio_eligibility import access_of, supported_interval
from .validation import source_location, validate_facility


class ScheduledComponent(Contract):
    facility: FacilityVersion
    service: DebtService = Field(repr=False)


class ScheduledSubtotal(Contract):
    borrower: CustomerId = Field(repr=False)
    entity: EntityId = Field(repr=False)
    period: ReportingPeriod = Field(repr=False)
    currency: Currency
    access: AccessClassification
    components: tuple[ScheduledComponent, ...] = Field(repr=False)
    principal_units: ArithmeticDecimal = Field(repr=False)
    interest_units: ArithmeticDecimal = Field(repr=False)
    total_units: ArithmeticDecimal = Field(repr=False)


def subtotal_scheduled_obligations(
    facilities: tuple[LoanFacility, ...],
    customer: Customer,
    period: ReportingPeriod,
    scope: TrustedFinancialScope,
) -> ScheduledSubtotal:
    if not 1 <= len(facilities) <= 256 or not supported_interval(period):
        raise ValueError("unsupported_schedule_selection")
    if len({item.version.logical for item in facilities}) != len(facilities):
        raise ValueError("duplicate_facility_obligation")
    components: list[ScheduledComponent] = []
    sources = [customer.source, period.source]
    locations: set[tuple[object, ...]] = set()
    for facility in sorted(facilities, key=lambda item: item.version.version_id):
        service = facility.debt_service
        if service is None:
            raise ValueError("missing_scheduled_obligation")
        sources.extend(
            (
                facility.source,
                facility.principal.evidence,
                facility.outstanding.evidence,
                service.principal.evidence,
                service.interest.evidence,
            )
        )
        if any(
            not isinstance(source, SyntheticSource) or source.access not in scope.permitted_access
            for source in sources
        ):
            raise ValueError("schedule_source_ineligible")
        if (
            facility.currency != customer.reporting_currency
            or not validate_facility(facility, customer, period).valid
        ):
            raise ValueError("incompatible_scheduled_obligation")
        for value in (service.principal, service.interest):
            location = source_location(value.evidence)
            if location in locations:
                raise ValueError("duplicate_scheduled_source")
            locations.add(location)
        components.append(ScheduledComponent(facility=facility.version, service=service))
    with localcontext(Context(prec=50)):
        principal = sum((part.service.principal.amount.units for part in components), Decimal(0))
        interest = sum((part.service.interest.amount.units for part in components), Decimal(0))
        return ScheduledSubtotal(
            borrower=customer.identity,
            entity=customer.entity,
            period=period,
            currency=customer.reporting_currency,
            access=access_of(sources),
            components=tuple(components),
            principal_units=principal,
            interest_units=interest,
            total_units=principal + interest,
        )
