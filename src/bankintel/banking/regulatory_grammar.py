"""A bounded grammar for literal English regulatory clauses."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from bankintel.documents.manifest import DateFact, DateState

from .parties import CustomerType
from .quantities import Amount, Count, Currency, Duration, Percentage, Scale
from .regulatory_contracts import Temporal
from .requirements import Applicability, Operator, Threshold

NUMBER = r"[0-9]{1,9}(?:\.[0-9]{1,6})?"
PROVISION_ID = r"(?:[A-Z]{1,4}-)?[0-9]+(?:\.[0-9]+)*(?:\([a-z0-9]+\))*"
QUALIFIER = re.compile(
    r"\b(?:except(?: where| for)?|unless|provided that|subject to|notwithstanding|where applicable"
    r"|with prior approval|without prior approval|excluding|only if|however)\b",
    re.I,
)
REFERENCE = re.compile(
    rf"\b(?:section|subsection|regulation|paragraph|circular|annexure|schedule|definition)"
    rf"\s+(?:{PROVISION_ID}|[A-Z])(?![\w(]|\.[0-9])",
    re.I,
)
MODAL = re.compile(r"\b(?:shall|must|may|should|is required to|are required to)\b", re.I)
_ACTORS = {
    "banks": "bank",
    "financial institutions": "financial-institution",
    "commercial borrowers": "commercial-borrower",
    "microfinance banks": "microfinance-bank",
}
_MODALITIES: dict[str, Literal["required", "prohibited", "permitted", "recommended"]] = {
    "shall": "required",
    "must": "required",
    "is required to": "required",
    "are required to": "required",
    "shall not": "prohibited",
    "must not": "prohibited",
    "may": "permitted",
    "should": "recommended",
}
_OBJECTS = {
    "review": ("customer files", "loan files", "customer records", "exposure records"),
    "verify": ("customer identity", "customer records", "account records"),
    "maintain": (
        "a liquidity ratio",
        "a reserve ratio",
        "an exposure amount",
        "records",
        "a capital buffer",
    ),
    "retain": ("customer records", "transaction records", "account records", "loan files"),
    "report": (
        "a quarterly return",
        "an incident",
        "a transaction",
        "an annual return",
        "a monthly return",
    ),
    "disclose": ("service fees", "account fees", "product charges"),
    "monitor": ("transaction activity", "account activity", "exposure levels"),
    "restrict": ("cash withdrawals", "cash transfers", "account access"),
    "document": ("review decisions", "customer checks", "approval decisions"),
    "obtain": ("approval from the board", "approval from the supervisor"),
    "escalate": ("an incident to the board", "a breach to the supervisor"),
}
_CATEGORIES = {
    "small business customers": CustomerType.SMALL_BUSINESS,
    "individual customers": CustomerType.INDIVIDUAL,
    "commercial customers": CustomerType.COMMERCIAL,
    "corporate customers": CustomerType.CORPORATE,
}
_PRODUCTS = {
    "consumer loans": "consumer-loans",
    "sme loans": "sme-loans",
    "deposit accounts": "deposit-accounts",
}
_OPERATORS = {
    "at least": Operator.AT_LEAST,
    "not less than": Operator.AT_LEAST,
    "not exceeding": Operator.AT_MOST,
    "up to": Operator.AT_MOST,
    "greater than": Operator.GREATER,
    "less than": Operator.LESS,
}
_UNITS: dict[str, Literal["calendar_day", "business_day", "working_day", "month", "year"]] = {
    "calendar days": "calendar_day",
    "business days": "business_day",
    "working days": "working_day",
    "months": "month",
    "years": "year",
}


def _choices(values: Iterable[str]) -> str:
    return "|".join(re.escape(item) for item in sorted(values, key=len, reverse=True))


_OBJECT_PATTERN = _choices(obj for group in _OBJECTS.values() for obj in group)
_CLAUSE = re.compile(
    rf"(?P<actor>{_choices(_ACTORS)}) (?P<modal>{_choices(_MODALITIES)}) "
    rf"(?P<verb>{_choices(_OBJECTS)}) (?P<object>{_OBJECT_PATTERN})"
    rf"(?: of (?P<comparison>{_choices(_OPERATORS)}) "
    rf"(?P<quantity>(?:(?:PKR|USD|GBP|EUR|JPY) {NUMBER}(?: thousand| million| billion)?"
    rf"|{NUMBER}%|[0-9]{{1,9}} records)))?"
    rf"(?: for (?P<scope>{_choices(tuple((*_CATEGORIES, *_PRODUCTS)))}))?"
    rf"(?: (?P<clock>every|within|for) (?P<duration>[1-9][0-9]{{0,3}} (?P<unit>{_choices(_UNITS)}))"
    rf"(?: after (?P<event>receipt|detection|notification|account closure|transaction completion))?"
    rf"| by (?P<deadline>[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}))?",
    re.I,
)


@dataclass(frozen=True)
class ParsedClause:
    actor: str
    modality: Literal["required", "prohibited", "permitted", "recommended"]
    action: str
    applicability: Applicability
    threshold: Threshold | None
    deadline: DateFact
    temporal: Temporal | None
    spans: dict[str, tuple[int, int]]


def recognize(text: str) -> ParsedClause | None:
    match = _CLAUSE.fullmatch(text)
    if match is None:
        return None
    verb, obj = match["verb"].lower(), match["object"].lower()
    if obj not in _OBJECTS[verb]:
        return None
    scope = match["scope"].lower() if match["scope"] else ""
    category = _CATEGORIES.get(scope)
    product = _PRODUCTS.get(scope)
    applicability = Applicability(
        state="known" if scope else "unknown",
        entity_categories=(category,) if category is not None else (),
        products=(product,) if product is not None else (),
    )
    threshold = None
    quantity: Amount | Count | Percentage
    if original := match["quantity"]:
        if verb != "maintain":
            return None
        parts = original.split()
        if original.endswith("%") and obj in {"a liquidity ratio", "a reserve ratio"}:
            quantity = Percentage(points=Decimal(original[:-1]))
        elif parts[-1].lower() == "records" and obj == "records":
            quantity = Count(value=int(parts[0]))
        elif len(parts) >= 2 and obj in {"an exposure amount", "a capital buffer"}:
            quantity = Amount(
                value=Decimal(parts[1]),
                currency=Currency(parts[0].upper()),
                original=original,
                scale=Scale(parts[2].lower()) if len(parts) == 3 else Scale.UNIT,
            )
        else:
            return None
        threshold = Threshold(operator=_OPERATORS[match["comparison"].lower()], quantity=quantity)
    deadline = DateFact(state=DateState.UNKNOWN)
    temporal = None
    if match["deadline"]:
        if verb not in {"report", "disclose", "escalate"}:
            return None
        try:
            deadline = DateFact(state=DateState.KNOWN, value=date.fromisoformat(match["deadline"]))
        except ValueError:
            return None
    if match["clock"]:
        clock = match["clock"].lower()
        kind: Literal["deadline", "frequency", "retention"]
        if clock == "within" and match["event"] and verb in {"report", "disclose", "escalate"}:
            kind = "deadline"
        elif clock == "every" and not match["event"] and verb == "review":
            kind = "frequency"
        elif clock == "for" and not match["event"] and verb == "retain":
            kind = "retention"
        else:
            return None
        temporal = Temporal(
            kind=kind,
            duration=Duration(
                value=int(match["duration"].split()[0]), unit=_UNITS[match["unit"].lower()]
            ),
            event=match["event"],
        )
    spans = {group: match.span(group) for group in match.groupdict() if match[group] is not None}
    spans["action"] = (match.start("verb"), match.end("object"))
    if verb in {"obtain", "escalate"}:
        spans["recipient"] = (match.end("object") - len(obj.split()[-1]), match.end("object"))
    return ParsedClause(
        _ACTORS[match["actor"].lower()],
        _MODALITIES[match["modal"].lower()],
        text[slice(*spans["action"])],
        applicability,
        threshold,
        deadline,
        temporal,
        spans,
    )
