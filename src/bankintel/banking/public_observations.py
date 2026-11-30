"""Reviewed coordinate mappings for public institutional, sector and economic data."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, PositiveInt, model_validator

from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.identity import Contract, DocumentVersionIdentity, Key
from bankintel.documents.manifest import AccessClassification, DateFact, DateState, Label

from .public_acquisition import Receipt, replay
from .public_inventory import AcquisitionApproval, Candidate, Format
from .public_tables import Cell, read_csv, read_xlsx
from .quantities import Amount, Count, Currency, Percentage, Ratio, Scale

_FX_NUMBER = re.compile(r"[0-9]{1,18}(?:\.[0-9]{1,12})?")
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,6})?")


class Coordinate(Contract):
    row: Annotated[PositiveInt, Field(le=20000)]
    column: Annotated[PositiveInt, Field(le=256)]


class CheckedLabel(Contract):
    coordinate: Coordinate
    original: Annotated[str, Field(min_length=1, max_length=8192)]


class ObservationPeriod(Contract):
    basis: Literal["calendar", "fiscal"]
    frequency: Literal["point", "monthly", "quarterly", "annual"]
    start: date | None = None
    end: date
    label: Label

    @model_validator(mode="after")
    def valid_period(self) -> Self:
        if (self.start is None) != (self.frequency == "point"):
            raise ValueError("invalid_observation_period")
        if self.start is not None and self.start >= self.end:
            raise ValueError("invalid_observation_period")
        return self


BankField = Literal[
    "assets",
    "liabilities",
    "equity",
    "deposits",
    "advances",
    "investments",
    "cash_equivalents",
    "net_income",
    "operating_income",
    "markup_income",
    "markup_expense",
]


class ObservationSpec(Contract):
    coordinate: Coordinate
    series: Key
    official_label: Label
    population: Label
    level: Literal["institution", "sector", "economy"]
    measure: Literal["stock", "flow", "published_indicator"]
    currency: Currency | None = None
    scale: Scale = Scale.UNIT
    base_currency: Currency | None = None
    quantity: Literal["amount", "percentage", "ratio", "count", "exchange_rate"]
    period: ObservationPeriod
    period_cell: CheckedLabel
    unit_cell: CheckedLabel
    series_cell: CheckedLabel
    qualifications: Annotated[tuple[CheckedLabel, ...], Field(max_length=16)] = ()
    revision: Literal["as_published", "provisional", "revised", "unknown"]
    revision_date: DateFact = DateFact(state=DateState.UNKNOWN)
    suppressed_text: Label | None = None
    institution_field: BankField | None = None
    statement_basis: Literal["consolidated", "standalone"] | None = None
    assurance: Literal["audited", "unaudited", "unknown"] | None = None

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if (self.currency is not None) != (self.quantity in {"amount", "exchange_rate"}) or (
            self.quantity != "amount" and self.scale is not Scale.UNIT
        ):
            raise ValueError("invalid_observation_unit")
        if (self.base_currency is not None) != (self.quantity == "exchange_rate") or (
            self.base_currency is not None and self.base_currency == self.currency
        ):
            raise ValueError("invalid_exchange_rate_pair")
        if self.period.label != self.period_cell.original:
            raise ValueError("period_label_mismatch")
        if self.official_label != self.series_cell.original:
            raise ValueError("series_label_mismatch")
        if self.level == "institution" and (self.statement_basis is None or self.assurance is None):
            raise ValueError("institution_reporting_basis_required")
        if self.level != "institution" and any(
            (self.statement_basis, self.assurance, self.institution_field)
        ):
            raise ValueError("institution_metadata_mismatch")
        if self.period.frequency == "point" and self.measure == "flow":
            raise ValueError("flow_requires_interval")
        return self


class Mapping(Contract):
    version: DocumentVersionIdentity
    sheet: Label
    review_ref: Label
    previous_version: DocumentVersionIdentity | None = None
    specs: Annotated[tuple[ObservationSpec, ...], Field(min_length=1, max_length=5000)]

    @model_validator(mode="after")
    def consistent_mapping(self) -> Self:
        previous = self.previous_version
        if previous is not None and (
            previous == self.version or previous.document != self.version.document
        ):
            raise ValueError("invalid_dataset_revision")
        identities = {
            (
                spec.series,
                spec.population,
                spec.period.start,
                spec.period.end,
                spec.period.basis,
                spec.period.frequency,
                spec.statement_basis,
            )
            for spec in self.specs
        }
        if len(identities) != len(self.specs) or len({s.coordinate for s in self.specs}) != len(
            self.specs
        ):
            raise ValueError("duplicate_observation")
        return self


class PublishedExchangeRate(Contract):
    value: Annotated[Decimal, Field(max_digits=30, decimal_places=12, gt=0)]
    quote: Currency
    base: Currency


class Observation(Contract):
    artifact: Receipt
    sheet: Label
    definition: ObservationSpec
    published: DateFact
    previous_version: DocumentVersionIdentity | None
    review_ref: Label
    access: Literal[AccessClassification.PUBLIC] = AccessClassification.PUBLIC
    original: str | None
    state: Literal["present", "missing", "suppressed", "review_required"]
    review_reason: Literal["untrusted_storage", "unsupported_numeric_literal"] | None = None
    value: Amount | Count | Percentage | Ratio | PublishedExchangeRate | None = None


def _quantity(
    spec: ObservationSpec, text: str
) -> Amount | Count | Percentage | Ratio | PublishedExchangeRate:
    if spec.quantity == "exchange_rate":
        if not _FX_NUMBER.fullmatch(text):
            raise ValueError("unsupported_numeric_literal")
        assert spec.currency is not None and spec.base_currency is not None
        return PublishedExchangeRate(
            value=Decimal(text), quote=spec.currency, base=spec.base_currency
        )
    if not _NUMBER.fullmatch(text):
        raise ValueError("unsupported_numeric_literal")
    value = Decimal(text)
    if spec.quantity == "amount":
        assert spec.currency is not None
        return Amount(value=value, original=text, currency=spec.currency, scale=spec.scale)
    if spec.quantity == "percentage":
        return Percentage(points=value)
    if spec.quantity == "ratio":
        return Ratio(value=value)
    if "." in text:
        raise ValueError("unsupported_numeric_literal")
    return Count(value=int(text))


def _normalize(
    cell: Cell, spec: ObservationSpec, artifact: Receipt, mapping: Mapping, published: DateFact
) -> Observation:
    raw = cell.original
    common = {
        "artifact": artifact,
        "sheet": mapping.sheet,
        "definition": spec,
        "original": raw,
        "published": published,
        "previous_version": mapping.previous_version,
        "review_ref": mapping.review_ref,
    }
    if cell.storage not in {"text", "numeric"}:
        return Observation.model_validate(
            {**common, "state": "review_required", "review_reason": "untrusted_storage"}
        )
    if raw is None or raw == "":
        return Observation.model_validate({**common, "state": "missing"})
    if raw == spec.suppressed_text:
        return Observation.model_validate({**common, "state": "suppressed"})
    try:
        quantity = _quantity(spec, raw)
    except ValueError:
        return Observation.model_validate(
            {**common, "state": "review_required", "review_reason": "unsupported_numeric_literal"}
        )
    return Observation.model_validate({**common, "state": "present", "value": quantity})


def read_observations(
    candidate: Candidate, approval: AcquisitionApproval, root: Path, mapping: Mapping, today: date
) -> tuple[Observation, ...]:
    if mapping.version != candidate.version or candidate.format not in {Format.CSV, Format.XLSX}:
        raise ValueError("invalid_structured_selection")
    artifact = replay(candidate, approval, root, today)
    data = LocalArtifactStore(root).read(artifact.content_sha256)
    grid = read_csv(data) if candidate.format is Format.CSV else read_xlsx(data, mapping.sheet)
    if mapping.sheet != grid.sheet:
        raise ValueError("unknown_worksheet")
    locations = {Coordinate(row=cell.row, column=cell.column): cell for cell in grid.cells}
    max_row = max((point.row for point in locations), default=0)
    max_column = max((point.column for point in locations), default=0)
    out = []
    for spec in mapping.specs:
        for label in (spec.series_cell, spec.unit_cell, spec.period_cell, *spec.qualifications):
            header = locations.get(label.coordinate)
            if header is None or header.storage != "text" or header.original != label.original:
                raise ValueError("source_label_mismatch")
        point = spec.coordinate
        if point.row > max_row or point.column > max_column:
            raise ValueError("observation_outside_source_grid")
        cell = locations.get(point, Cell(point.row, point.column, None, "text"))
        out.append(_normalize(cell, spec, artifact, mapping, candidate.published))
    return tuple(out)


def verify_observations(
    candidate: Candidate,
    approval: AcquisitionApproval,
    root: Path,
    mapping: Mapping,
    observations: tuple[Observation, ...],
    today: date,
) -> None:
    if read_observations(candidate, approval, root, mapping, today) != observations:
        raise ValueError("structured_source_mismatch")
