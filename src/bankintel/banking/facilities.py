"""Contractual facility snapshots and explicitly scheduled obligations."""

from enum import StrEnum
from typing import Literal

from bankintel.documents.identity import Contract
from bankintel.documents.manifest import DateFact

from .evidence import AttributedAmount, Evidence
from .identity import CustomerId, EntityId, FacilityVersion, PeriodId
from .quantities import Currency, Percentage


class FacilityType(StrEnum):
    TERM = "term_loan"
    REVOLVING = "revolving_credit"
    EQUIPMENT = "equipment_finance"


class ContractualRate(Contract):
    annual_rate: Percentage
    basis: Literal["nominal", "effective"]


class DebtService(Contract):
    period: PeriodId
    principal: AttributedAmount
    interest: AttributedAmount


class LoanFacility(Contract):
    version: FacilityVersion
    borrower: CustomerId
    entity: EntityId
    facility_type: FacilityType
    currency: Currency
    principal: AttributedAmount
    outstanding: AttributedAmount
    originated: DateFact
    matures: DateFact
    payment_frequency: Literal["monthly", "quarterly", "annual", "at_maturity", "unknown"]
    rate: ContractualRate | None = None
    period: PeriodId
    debt_service: DebtService | None = None
    source: Evidence
