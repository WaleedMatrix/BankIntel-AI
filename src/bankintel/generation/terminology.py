"""Explicit local vocabulary for governed record and table labels."""

FIELDS = (
    "reserve floor",
    "minimum balance",
    "review deadline",
    "reporting period",
    "effective date",
    "policy owner",
    "filing step",
)
TABLE_FIELDS = (*FIELDS, "adjustment", "boundary")
SYNONYMS = {
    "minimum reserve": "reserve floor",
    "reserve minimum": "reserve floor",
    "balance minimum": "minimum balance",
    "deadline for review": "review deadline",
    "review due date": "review deadline",
    "accountable owner": "policy owner",
    "filing instruction": "filing step",
    "signed adjustment": "adjustment",
    "comparison direction": "boundary",
}


def canonical_field(label: str) -> str | None:
    key = " ".join(label.casefold().split())
    return key if key in TABLE_FIELDS else SYNONYMS.get(key)
