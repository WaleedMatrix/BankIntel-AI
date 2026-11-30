"""Conservative, source-mapped facts for a bounded set of informational questions."""

import re
from dataclasses import dataclass
from datetime import date

from bankintel.documents.manifest import DateState
from bankintel.retrieval.contracts import SourceReference, Span
from bankintel.retrieval.rerank_contracts import Candidate

from .contracts import Abstention, Citation
from .financial_evidence import financial_value, resolve_cells
from .terminology import FIELDS, canonical_field

_FIELDS = "|".join(FIELDS)
_SUBJECT = r"[A-Za-z][A-Za-z0-9/-]*(?: [A-Za-z0-9/-]+){0,4}"
_RECORD = re.compile(
    rf"(?:^|(?<=\n)|(?<=\. ))The (?P<subject>{_SUBJECT}) (?P<field>{_FIELDS}) is "
    r"(?P<value>[^\r\n!?]{1,160}?)\.(?=\s|$)",
    re.IGNORECASE,
)
_QUESTION = re.compile(
    rf"(?:what is|give|state|identify) the (?P<subject>{_SUBJECT}) (?P<field>{_FIELDS})",
    re.IGNORECASE,
)
_VALUES = {
    "reserve floor": r"\d{1,8}(?:\.\d{1,6})?%",
    "minimum balance": r"[$£€]\d{1,9}(?:,\d{3})*(?:\.\d{2})?",
    "review deadline": r"\d{1,4} (?:business days|calendar days|hours)",
    "reporting period": r"(?:FY-)?\d{4}/Q[1-4]",
    "effective date": r"\d{4}-\d{2}-\d{2}",
    "policy owner": r"[A-Za-z]+(?: [A-Za-z]+){0,5}",
    "filing step": r"(?:record|file|log) [A-Za-z0-9 -]{3,85}",
}
Slot = tuple[str, str]


def question_slots(text: str) -> tuple[Slot, ...]:
    pieces = re.split(
        r"\s+and\s+(?=(?:what is|give|state|identify) the )",
        text.strip().rstrip("?"),
        flags=re.IGNORECASE,
    )
    if len(pieces) > 4:
        return ()
    slots = []
    for piece in pieces:
        match = _QUESTION.fullmatch(piece.strip())
        if match is None:
            return ()
        slots.append((match["subject"].casefold(), match["field"].casefold()))
    return tuple(slots) if len(set(slots)) == len(slots) else ()


@dataclass(frozen=True)
class Fact:
    candidate: Candidate
    slot: Slot
    value: str
    quote: str
    body: str
    reference: SourceReference
    span: Span | None = None
    row: int | None = None
    column: int | None = None

    def citation(self, source_id: str) -> Citation:
        scope = self.candidate.evidence.scope
        return Citation(
            source_id=source_id,
            parent_id=self.candidate.parent_chunk_id,
            version_id=scope.version.version_id,
            run_id=scope.extraction_run_id,
            scope=scope,
            reference=self.reference,
            span=self.span,
            row=self.row,
            column=self.column,
            quote=self.quote,
        )


@dataclass(frozen=True)
class FactSet:
    facts: tuple[Fact, ...]
    blocked: dict[Slot, Abstention]


def _text_facts(candidate: Candidate) -> tuple[Fact, ...]:
    out = []
    for fragment in candidate.evidence.text:
        for match in _RECORD.finditer(fragment.text):
            slot = match["subject"].casefold(), match["field"].casefold()
            out.append(
                Fact(
                    candidate,
                    slot,
                    match["value"],
                    match[0],
                    fragment.text,
                    fragment.source,
                    Span(
                        start=fragment.span.start + match.start(),
                        end=fragment.span.start + match.end(),
                    ),
                )
            )
    return tuple(out)


def _table_facts(candidate: Candidate, requested: tuple[Slot, ...], period: str | None) -> FactSet:
    cells, ambiguous = resolve_cells(candidate, requested, period)
    table = candidate.evidence.table
    assert table is not None

    facts = []
    for cell in cells:
        field = canonical_field(cell.column_label)
        assert field is not None
        facts.append(
            Fact(
                candidate,
                (cell.row_label.strip().casefold(), field),
                cell.original,
                cell.original,
                cell.body,
                table.source,
                row=cell.row,
                column=cell.column,
            )
        )
    return FactSet(tuple(facts), dict.fromkeys(ambiguous, Abstention.AMBIGUOUS_TABLE))


def collect(
    candidates: tuple[Candidate, ...],
    requested: tuple[Slot, ...],
    *,
    period: str | None = None,
    table_required: bool = False,
) -> FactSet:
    found = []
    blocked: dict[Slot, Abstention] = {}
    for candidate in candidates:
        if candidate.evidence.table is None:
            raws = _text_facts(candidate) if period is None and not table_required else ()
        else:
            table = _table_facts(candidate, requested, period)
            raws = table.facts
            blocked.update(table.blocked)
        for fact in raws:
            field = fact.slot[1]
            if field == "boundary":
                if fact.value.casefold() not in {
                    "below",
                    "above",
                    "at or above",
                    "at or below",
                    "at least",
                    "at most",
                    "greater than",
                    "less than",
                }:
                    continue
            elif fact.row is not None and field in {
                "minimum balance",
                "reserve floor",
                "adjustment",
            }:
                if financial_value(field, fact.value) is None:
                    continue
            elif not re.fullmatch(_VALUES[field], fact.value, re.IGNORECASE):
                continue
            if field == "effective date":
                exact_date = candidate.evidence.scope.dates.effective_from
                if exact_date.state is not DateState.KNOWN:
                    blocked[fact.slot] = Abstention.UNKNOWN_EFFECTIVE_DATE
                    continue
                try:
                    if exact_date.value != date.fromisoformat(fact.value):
                        blocked[fact.slot] = Abstention.UNSUPPORTED_CLAIM
                        continue
                except ValueError:
                    blocked[fact.slot] = Abstention.UNSUPPORTED_CLAIM
                    continue
            found.append(fact)
    return FactSet(tuple(found), blocked)
