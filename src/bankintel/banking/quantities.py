"""Bounded quantities with explicit units and exact decimal serialization."""

import re
from decimal import Context, Decimal, localcontext
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, NonNegativeInt, PlainSerializer

from bankintel.documents.identity import Contract

_DECIMAL = re.compile(r"-?[0-9]{1,18}(?:\.[0-9]{1,6})?")
_MAGNITUDE = Decimal("1000000000000000000")


def _exact(value: object) -> Decimal:
    if isinstance(value, str) and _DECIMAL.fullmatch(value):
        value = Decimal(value)
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("exact_decimal_required")
    exponent = value.as_tuple().exponent
    assert isinstance(exponent, int)
    if exponent < -6 or exponent > 17 or value.copy_abs() >= _MAGNITUDE:
        raise ValueError("decimal_outside_bounds")
    return value


ExactDecimal = Annotated[
    Decimal, BeforeValidator(_exact), PlainSerializer(lambda v: format(v, "f"))
]
SourceLiteral = Annotated[str, Field(min_length=1, max_length=320)]


class Currency(StrEnum):
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    PKR = "PKR"
    JPY = "JPY"


class Scale(StrEnum):
    UNIT = "unit"
    THOUSAND = "thousand"
    MILLION = "million"
    BILLION = "billion"


class Amount(Contract):
    kind: Literal["amount"] = "amount"
    value: ExactDecimal
    currency: Currency
    scale: Scale = Scale.UNIT
    original: SourceLiteral | None = None

    @property
    def units(self) -> Decimal:
        power = {Scale.UNIT: 0, Scale.THOUSAND: 3, Scale.MILLION: 6, Scale.BILLION: 9}[self.scale]
        with localcontext(Context(prec=40)):
            return self.value.scaleb(power)


class Percentage(Contract):
    kind: Literal["percentage"] = "percentage"
    points: ExactDecimal


class Ratio(Contract):
    kind: Literal["ratio"] = "ratio"
    value: ExactDecimal


class Count(Contract):
    kind: Literal["count"] = "count"
    value: Annotated[NonNegativeInt, Field(le=1_000_000_000)]


class Duration(Contract):
    kind: Literal["duration"] = "duration"
    value: Annotated[NonNegativeInt, Field(le=36_600)]
    unit: Literal["calendar_day", "business_day", "working_day", "month", "year"]
