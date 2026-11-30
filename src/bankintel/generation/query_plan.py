"""Bounded interpretation of untrusted questions. Evidence scope lives elsewhere."""

import re
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from bankintel.documents.identity import Contract

from .evidence import Slot, question_slots
from .terminology import SYNONYMS, TABLE_FIELDS, canonical_field

_ENTITY = r"[A-Za-z][A-Za-z0-9/-]*(?: [A-Za-z0-9/-]+){0,4}"
_LABELS = "|".join(sorted((*TABLE_FIELDS, *SYNONYMS), key=len, reverse=True))
_GROUP = rf"(?:{_LABELS})(?:(?: and |, ?)(?:{_LABELS}))*"
_LEAD = r"(?:what (?:is|are)|how much is|give|state|identify|show|list|provide|tell me|read)"
_DIRECT = re.compile(rf"{_LEAD} (?:me )?(?:the )?(?P<entity>{_ENTITY}) (?P<fields>{_GROUP})", re.I)
_INVERTED = re.compile(
    rf"{_LEAD} (?:me )?(?:the )?(?P<fields>{_GROUP}) (?:for|of|under) (?:the )?"
    rf"(?P<entity>{_ENTITY})",
    re.I,
)
_POSSESSIVE = re.compile(rf"{_LEAD} (?:the )?(?P<entity>{_ENTITY})['’]s (?P<fields>{_GROUP})", re.I)
_OWNER = re.compile(rf"who (?:owns|is responsible for) (?:the )?(?P<entity>{_ENTITY}) policy", re.I)
_EFFECTIVE = re.compile(
    rf"when (?:did|does) (?:the )?(?P<entity>{_ENTITY}) policy take effect", re.I
)
_REVIEW = re.compile(rf"how long do reviewers have (?:under|for) (?P<entity>{_ENTITY})", re.I)
_QUARTER = re.compile(rf"which quarter does (?P<entity>{_ENTITY}) cover", re.I)
_ROW = re.compile(
    rf"{_LEAD} (?:the )?(?P<fields>{_GROUP}) in (?:the )?(?P<entity>{_ENTITY}?)"
    r" (?:product )?row(?P<currency>, with its currency)?",
    re.I,
)
_SELECTOR = re.compile(r" in document (?P<key>[A-Za-z0-9][A-Za-z0-9_-]{0,79})$", re.I)
_PERIOD = re.compile(r" (?:for|during) (?P<period>(?:FY-)?[0-9]{4}/Q[1-4])$", re.I)
_AS_OF = re.compile(r" as of (?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2})$", re.I)
_QUALIFIER = re.compile(
    r"\b(?:as of|during|in document|unless|except|before|after|above|below|at least|at most|"
    r"greater than|less than)\b|[$£€%<>]|\b\d{4}-\d{2}-\d{2}\b|\b(?:FY-)?\d{4}/Q\d\b",
    re.I,
)
_UNSUPPORTED_ENTITY = re.compile(
    r"\b(?:and|or|only|excluding|including|under|versus|ignore)\b", re.I
)
_Field = Annotated[str, StringConstraints(min_length=1, max_length=32)]
_Subject = Annotated[str, StringConstraints(min_length=1, max_length=120)]
_Selector = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")]
_Period = Annotated[str, StringConstraints(pattern=r"^(?:FY-)?\d{4}/Q[1-4]$")]
Intent = Literal["records", "financial_table", "multi_field", "historical", "unsupported"]
Issue = Literal["unsupported", "ambiguous", "invalid_date", "unsupported_constraint"]


class QueryPlan(Contract):
    version: Literal[1] = 1
    original: Annotated[str, StringConstraints(max_length=2048)]
    intent: Intent
    fields: Annotated[tuple[tuple[_Subject, _Field], ...], Field(max_length=4)] = ()
    method: Literal["legacy", "deterministic"] = "deterministic"
    issue: Issue | None = None
    document_key: _Selector | None = None
    as_of: date | None = None
    reporting_period: _Period | None = None
    table_required: bool = False

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if bool(self.fields) != (self.issue is None) or bool(self.fields) == (
            self.intent == "unsupported"
        ):
            raise ValueError("Plan must have validated fields or an unsupported outcome")
        if len(set(self.fields)) != len(self.fields) or any(
            field not in TABLE_FIELDS
            or not re.fullmatch(_ENTITY, subject)
            or subject != subject.casefold()
            for subject, field in self.fields
        ):
            raise ValueError("Plan contains invalid or duplicate fields")
        if self.as_of is not None and self.reporting_period is not None:
            raise ValueError("Combined historical and period constraints are unsupported")
        if self.fields and self.intent != _intent(
            self.fields, self.as_of, self.reporting_period, self.table_required
        ):
            raise ValueError("Intent differs from validated fields and constraints")
        return self


def _intent(
    slots: tuple[Slot, ...], as_of: date | None, period: str | None, table_required: bool = False
) -> Intent:
    if as_of is not None:
        return "historical"
    if len(slots) > 1:
        return "multi_field"
    if table_required or period or slots[0][1] in {"minimum balance", "adjustment", "boundary"}:
        return "financial_table"
    return "records"


def _fields(text: str) -> tuple[Slot, ...]:
    for pattern in (_ROW, _DIRECT, _INVERTED, _POSSESSIVE):
        match = pattern.fullmatch(text)
        if match is not None:
            entity = match["entity"].casefold()
            if _UNSUPPORTED_ENTITY.search(entity):
                return ()
            names = re.split(r"\s+and\s+|\s*,\s*", match["fields"], flags=re.I)
            labels = tuple(canonical_field(name) for name in names)
            if (
                pattern is _ROW
                and match["currency"]
                and any(label not in {"minimum balance", "adjustment"} for label in labels)
            ):
                return ()
            return tuple((entity, label) for label in labels if label is not None)
    for pattern, field in (
        (_OWNER, "policy owner"),
        (_EFFECTIVE, "effective date"),
        (_REVIEW, "review deadline"),
        (_QUARTER, "reporting period"),
    ):
        match = pattern.fullmatch(text)
        if match is not None and not _UNSUPPORTED_ENTITY.search(match["entity"]):
            return ((match["entity"].casefold(), field),)
    return ()


def plan_question(original: str) -> QueryPlan:
    text = original.strip()
    if text.endswith(("?", ".")):
        text = text[:-1].rstrip()
    legacy = question_slots(original)
    if legacy and not _QUALIFIER.search(text) and _valid_entities(legacy):
        return QueryPlan(
            original=original, intent=_intent(legacy, None, None), fields=legacy, method="legacy"
        )
    document: str | None = None
    as_of: date | None = None
    period: str | None = None
    select = _SELECTOR.search(text)
    if select:
        document = select["key"].casefold()
        text = text[: select.start()]
    when = _AS_OF.search(text)
    if when:
        try:
            as_of = date.fromisoformat(when["date"])
        except ValueError:
            return QueryPlan(original=original, intent="unsupported", issue="invalid_date")
        text = text[: when.start()]
    during = _PERIOD.search(text)
    if during:
        period = during["period"].upper()
        text = text[: during.start()]
    if (as_of and period) or _QUALIFIER.search(text):
        return QueryPlan(original=original, intent="unsupported", issue="unsupported_constraint")
    slots = question_slots(text) or _fields(text)
    if not slots or not _valid_entities(slots):
        return QueryPlan(original=original, intent="unsupported", issue="unsupported")
    if len(slots) > 4 or len(set(slots)) != len(slots):
        return QueryPlan(original=original, intent="unsupported", issue="ambiguous")
    table_required = bool(_ROW.fullmatch(text))
    return QueryPlan(
        original=original,
        intent=_intent(slots, as_of, period, table_required),
        fields=slots,
        document_key=document,
        as_of=as_of,
        reporting_period=period,
        table_required=table_required,
    )


def _valid_entities(slots: tuple[Slot, ...]) -> bool:
    return all(
        len(subject) <= 120 and not _UNSUPPORTED_ENTITY.search(subject) for subject, _ in slots
    )
