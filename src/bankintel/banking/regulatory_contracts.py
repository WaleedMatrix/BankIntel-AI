"""Version-bound inputs and review-preserving regulatory extraction records."""

from enum import StrEnum
from typing import Literal

from pydantic import Field

from bankintel.documents.identity import Contract, DocumentVersionIdentity, Key, Sha256
from bankintel.generation.contracts import Citation
from bankintel.retrieval.contracts import EvidenceScope, SourceReference, Span

from .identity import RegulationVersion
from .public_inventory import Relationship
from .quantities import Duration
from .requirements import RegulatoryObligation

STRATEGY: Literal["literal-regulatory-v1"] = "literal-regulatory-v1"


class RegulatoryAuthority(Contract):
    """Server-owned decision for exactly one authorized publisher artifact."""

    document: DocumentVersionIdentity
    artifact_sha256: Sha256
    regulation: RegulationVersion
    issuer: str = Field(min_length=1, max_length=100)
    jurisdiction: Key
    document_type: Literal["regulation", "circular", "guidance"]
    review_ref: Key
    relationships: tuple[Relationship, ...] = ()


class Provision(Contract):
    identifier: str | None
    parent_identifier: str | None = None
    hierarchy: tuple[str, ...]
    reference: SourceReference
    span: Span
    text: str = Field(repr=False)
    context_uncertain: bool = False


class FieldSupport(Contract):
    field: Key
    citation: Citation = Field(repr=False)


class Temporal(Contract):
    kind: Literal["deadline", "frequency", "retention"]
    duration: Duration
    event: str | None = Field(default=None, repr=False)


class Reference(Contract):
    label: str
    resolved_provision: str | None = None


class ExtractionDisposition(StrEnum):
    SUPPORTED = "evidence_supported"
    REVIEW = "review_required"
    INCOMPLETE = "incomplete"
    UNSUPPORTED = "unsupported"
    REJECTED = "rejected"


class ObligationExtraction(Contract):
    identity: Sha256
    strategy: Literal["literal-regulatory-v1"] = STRATEGY
    authority: RegulatoryAuthority = Field(repr=False)
    scope: EvidenceScope = Field(repr=False)
    provision: Provision = Field(repr=False)
    disposition: ExtractionDisposition
    diagnostic: Key
    obligation: RegulatoryObligation | None = Field(default=None, repr=False)
    support: tuple[FieldSupport, ...] = Field(default=(), repr=False)
    temporal: Temporal | None = Field(default=None, repr=False)
    references: tuple[Reference, ...] = Field(default=(), repr=False)

    def metadata(self) -> dict[str, str]:
        return {"strategy": self.strategy, "disposition": self.disposition, "code": self.diagnostic}
