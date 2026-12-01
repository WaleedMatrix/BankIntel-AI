"""Obligations and policy requirements with explicit review metadata."""

from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from bankintel.documents.identity import Contract, Key
from bankintel.documents.manifest import AccessClassification, DateFact, EffectiveDates

from .evidence import DocumentSource, Evidence
from .identity import ObligationVersion, PolicyVersion, RegulationVersion, RequirementVersion
from .parties import CustomerType
from .quantities import Amount, Count, Duration, Percentage, Ratio, SourceLiteral


class Operator(StrEnum):
    LESS = "lt"
    AT_MOST = "le"
    EQUAL = "eq"
    AT_LEAST = "ge"
    GREATER = "gt"


class Threshold(Contract):
    operator: Operator
    quantity: Annotated[Amount | Count | Duration | Percentage | Ratio, Field(discriminator="kind")]


class Applicability(Contract):
    state: Literal["known", "unknown", "not_applicable"]
    entity_categories: tuple[CustomerType, ...] = ()
    products: tuple[Key, ...] = ()
    conditions: tuple[SourceLiteral, ...] = ()

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if self.state != "known" and (self.entity_categories or self.products or self.conditions):
            raise ValueError("applicability_state_conflict")
        return self


EvidenceRefs = Annotated[tuple[Evidence, ...], Field(min_length=1, max_length=32)]


class RequirementTerms(Contract):
    subject: Key
    action: SourceLiteral
    modality: Literal["required", "prohibited", "permitted", "recommended"]
    applicability: Applicability
    effective_dates: EffectiveDates
    deadline: DateFact
    threshold: Threshold | None = None
    review_frequency: Duration | None = None
    exceptions: tuple[SourceLiteral, ...] = ()
    review: Literal["reference_only", "review_required"]
    evidence: EvidenceRefs


class RegulatoryObligation(Contract):
    synthetic: bool = True
    version: ObligationVersion
    regulation: RegulationVersion
    issuer: Annotated[str, Field(min_length=1, max_length=100)]
    jurisdiction: Key
    terms: RequirementTerms

    @model_validator(mode="after")
    def consistent_origin(self) -> Self:
        if self.synthetic:
            if not self.issuer.startswith("Fictional "):
                raise ValueError("synthetic_issuer_required")
        elif (
            self.version.logical.namespace != "bankintel-regulatory-v1"
            or self.regulation.logical.namespace != "bankintel-regulatory-v1"
            or self.terms.review != "review_required"
            or not all(
                isinstance(item, DocumentSource) and item.citation.scope.provenance.kind == "public"
                for item in self.terms.evidence
            )
        ):
            raise ValueError("reviewed_document_reference_required")
        return self


class PolicyRequirement(Contract):
    synthetic: Literal[True] = True
    version: RequirementVersion
    policy: PolicyVersion
    authority: Key | None = None
    evidence_role: Literal["policy_intent", "documented_control", "implementation_observation"]
    terms: RequirementTerms

    @property
    def access(self) -> AccessClassification:
        return AccessClassification.INTERNAL
