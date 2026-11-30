from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints

from bankintel.documents.identity import Contract, Key

from .evidence import SyntheticSource
from .identity import CustomerId, EntityId
from .quantities import Currency

FictionalName = Annotated[
    str, StringConstraints(pattern=r"^Fictional [A-Za-z0-9 -]+$", max_length=96)
]


class CustomerType(StrEnum):
    INDIVIDUAL = "individual"
    SOLE_PROPRIETOR = "sole_proprietor"
    SMALL_BUSINESS = "small_business"
    COMMERCIAL = "commercial"
    CORPORATE = "corporate"


class Customer(Contract):
    identity: CustomerId
    entity: EntityId
    customer_type: CustomerType
    display_name: FictionalName
    sector: Key | None = None
    jurisdiction: Key | None = None
    reporting_currency: Currency
    source: SyntheticSource
