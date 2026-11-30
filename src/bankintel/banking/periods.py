from typing import Literal, Self

from pydantic import model_validator

from bankintel.documents.identity import Contract, Key
from bankintel.documents.manifest import DateFact, DateState

from .evidence import Evidence
from .identity import PeriodId


class ReportingPeriod(Contract):
    identity: PeriodId
    frequency: Literal["annual", "quarterly", "monthly", "point_in_time"]
    basis: Literal["calendar", "fiscal"]
    fiscal_label: Key | None = None
    start: DateFact | None = None
    end: DateFact | None = None
    statement_at: DateFact | None = None
    source: Evidence

    @model_validator(mode="after")
    def chronological(self) -> Self:
        if (self.fiscal_label is not None) != (self.basis == "fiscal"):
            raise ValueError("fiscal_label_mismatch")
        dates: tuple[DateFact, ...]
        if self.frequency == "point_in_time":
            if self.statement_at is None or self.start is not None or self.end is not None:
                raise ValueError("point_in_time_requires_statement_date")
            dates = (self.statement_at,)
        else:
            if self.start is None or self.end is None:
                raise ValueError("interval_requires_endpoints")
            start, end = self.start.value, self.end.value
            if start is not None and end is not None and start > end:
                raise ValueError("reporting_period_reversed")
            if (
                self.statement_at is not None
                and self.statement_at.value is not None
                and (self.statement_at.value != end and end is not None)
            ):
                raise ValueError("statement_date_differs_from_period_end")
            dates = (self.start, self.end) + ((self.statement_at,) if self.statement_at else ())
        if any(item.state is DateState.NOT_APPLICABLE for item in dates):
            raise ValueError("reporting_date_must_be_known_or_unknown")
        return self
