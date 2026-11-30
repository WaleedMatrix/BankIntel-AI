"""Resolve original cells in supported native or manually prepared tables."""

import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from bankintel.documents.extraction import ExtractionMethod
from bankintel.documents.extraction_quality import TABLE_REVIEW_FLAGS
from bankintel.retrieval.rerank_contracts import Candidate

from .terminology import canonical_field

_ROW_LABELS = frozenset({"policy", "control"})
_AUXILIARY = frozenset({"notes", "note", "footnote", "comment"})
_NUMBER = r"(?:[0-9]{1,9}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,6})?"
_CURRENCY = r"(?:[$£€]|(?:USD|GBP|EUR) )"
_MONEY = re.compile(rf"(?P<sign>-)?(?P<currency>{_CURRENCY})(?P<number>{_NUMBER})")


@dataclass(frozen=True)
class FinancialCell:
    candidate: Candidate
    row: int
    column: int
    row_label: str
    column_label: str
    header_path: tuple[str, ...]
    original: str
    unit: str | None
    amount: Decimal | None
    period: str | None
    footnotes: tuple[str, ...]
    body: str


def financial_value(field: str, value: str) -> tuple[str, Decimal] | None:
    bracketed = value.startswith("(") and value.endswith(")")
    inner = value[1:-1] if bracketed else value
    money = _MONEY.fullmatch(inner)
    if money is not None and field in {"minimum balance", "adjustment"}:
        if (bracketed and money["sign"]) or (
            field == "minimum balance" and (bracketed or money["sign"])
        ):
            return None
        amount = Decimal(money["number"].replace(",", ""))
        return money["currency"].strip(), -amount if bracketed or money["sign"] else amount
    if field == "reserve floor" and re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,6})?%", inner):
        return None if bracketed else ("%", Decimal(inner[:-1]))
    return None


def resolve_cells(
    candidate: Candidate,
    requested: tuple[tuple[str, str], ...],
    period: str | None,
) -> tuple[tuple[FinancialCell, ...], set[tuple[str, str]]]:
    evidence = candidate.evidence.table
    assert evidence is not None
    parent = evidence.parent_rows
    if parent is None:
        return (), set()
    source = evidence.source
    original = evidence.original
    heading = original.rows[0]
    names = tuple(canonical_field(cell) for cell in heading)
    rows = original.rows
    labels = tuple(row[0].strip().casefold() for row in rows)
    candidates = {
        slot
        for slot in requested
        if slot[0] in labels[max(1, parent.start) : parent.end] and slot[1] in names[1:]
    }
    if not candidates and not any(names[1:]) and original.header_rows != 1:
        # No column can be attributed to this table. It supplies no record for the request.
        return (), set()
    if (
        source.method not in {ExtractionMethod.NATIVE, ExtractionMethod.MANUAL}
        or not TABLE_REVIEW_FLAGS.isdisjoint((*source.block_flags, *source.page_flags))
        or original.header_rows > 1
        or labels[0] not in _ROW_LABELS
        or (
            original.header_rows == 0
            and (
                source.method != ExtractionMethod.NATIVE
                or not any(names[1:])
                or any(
                    canonical is None and label.strip().casefold() not in _AUXILIARY
                    for label, canonical in zip(heading[1:], names[1:], strict=True)
                )
            )
        )
    ):
        return (), candidates
    label_counts = Counter(labels[1:])
    field_counts = Counter(names[1:])
    period_index = (
        names.index("reporting period", 1) if field_counts["reporting period"] == 1 else None
    )
    notes = tuple(i for i, name in enumerate(heading) if name.strip().casefold() in _AUXILIARY)
    found = []
    blocked = set()
    for i in range(max(1, parent.start), parent.end):
        row = rows[i]
        if not labels[i]:
            continue
        row_period = row[period_index] if period_index is not None else None
        for j, field in enumerate(names[1:], 1):
            if field is None:
                continue
            slot = labels[i], field
            if period and row_period != period:
                if not row_period and slot in candidates:
                    blocked.add(slot)
                continue
            if (
                field_counts[field] != 1
                or label_counts[labels[i]] != 1
                or original.footnotes
                or any(row[k].strip() for k in notes)
            ):
                if slot in candidates:
                    blocked.add(slot)
                continue
            value = row[j]
            if not value or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 /-]{0,119}", labels[i]):
                continue
            numeric = financial_value(field, value)
            found.append(
                FinancialCell(
                    candidate,
                    i,
                    j,
                    row[0],
                    heading[j],
                    (heading[j],),
                    value,
                    numeric[0] if numeric else None,
                    numeric[1] if numeric else None,
                    row_period,
                    original.footnotes,
                    "\n".join(f"{label}: {cell}" for label, cell in zip(heading, row, strict=True)),
                )
            )
    return tuple(found), blocked
