"""Replay-stable logical and versioned identities."""

import hashlib
import json
from typing import Generic, Literal, TypeVar

from bankintel.documents.identity import Contract, Key

Kind = Literal[
    "customer",
    "entity",
    "statement",
    "period",
    "facility",
    "regulation",
    "obligation",
    "policy",
    "requirement",
    "finding",
]
K = TypeVar("K", bound=Kind)


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii")
    ).hexdigest()


class Identity(Contract, Generic[K]):
    namespace: Literal["bankintel-synthetic-v1", "bankintel-regulatory-v1"] = (
        "bankintel-synthetic-v1"
    )
    kind: K
    key: Key

    @property
    def logical_id(self) -> str:
        return digest(self.model_dump(mode="json"))


class Version(Contract, Generic[K]):
    logical: Identity[K]
    edition: Key

    @property
    def version_id(self) -> str:
        return digest(("bankintel-banking-version-v1", self.logical.logical_id, self.edition))


CustomerId = Identity[Literal["customer"]]
EntityId = Identity[Literal["entity"]]
PeriodId = Identity[Literal["period"]]
FacilityVersion = Version[Literal["facility"]]
StatementVersion = Version[Literal["statement"]]
RegulationVersion = Version[Literal["regulation"]]
ObligationVersion = Version[Literal["obligation"]]
PolicyVersion = Version[Literal["policy"]]
RequirementVersion = Version[Literal["requirement"]]
FindingVersion = Version[Literal["finding"]]


class ReplayConflict(ValueError):
    def __init__(self) -> None:
        super().__init__("conflicting_identity_reuse")


class ReplayRegistry:
    """Check an immutable batch before use, with no persistence or automatic replacement."""

    def __init__(self) -> None:
        self._fingerprints: dict[str, str] = {}

    def add(self, identity: str, record: Contract) -> None:
        fingerprint = digest(record.model_dump(mode="json"))
        if self._fingerprints.setdefault(identity, fingerprint) != fingerprint:
            raise ReplayConflict()
