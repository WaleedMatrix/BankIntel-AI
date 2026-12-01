"""Metadata-only candidates and explicit version-bound local acquisition approval."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, HttpUrl, model_validator

from bankintel.documents.identity import Contract, DocumentVersionIdentity, Key, Sha256
from bankintel.documents.manifest import (
    DateFact,
    Label,
    RightsReview,
    RightsStatus,
    SourceEntry,
    SourceKind,
)


class Format(StrEnum):
    PDF = "pdf"
    CSV = "csv"
    XLSX = "xlsx"
    HTML = "html"
    SERIES = "series"


def origin(raw: HttpUrl) -> tuple[str | None, int | None]:
    if (
        raw.scheme != "https"
        or raw.username is not None
        or raw.password is not None
        or raw.fragment is not None
        or raw.port not in (None, 443)
    ):
        raise ValueError("invalid_official_url")
    return raw.host, raw.port


class Candidate(Contract):
    version: DocumentVersionIdentity
    title: Label
    identifier: Label | None = None
    category: Literal[
        "regulatory", "financial_publication", "sector_dataset", "economic_series", "bank_report"
    ]
    source_url: HttpUrl
    artifact_url: HttpUrl | None = None
    format: Format
    published: DateFact
    effective: DateFact
    reporting_period: Label | None = None
    expected_size: Annotated[int, Field(gt=0)] | None = None
    language: Literal["en", "mixed", "unknown"] = "unknown"
    availability: Literal["publisher_listed", "metadata_only", "previous_access_issue"]
    limitations: Label | None = None
    archive_review: Label | None = None
    permission_evidence: HttpUrl | None = None
    acquisition: Literal["pending"] = "pending"
    local_use: RightsReview = RightsReview(status=RightsStatus.UNREVIEWED)
    redistribution: RightsReview = RightsReview(status=RightsStatus.UNREVIEWED)


class Relationship(Contract):
    source: DocumentVersionIdentity
    target: DocumentVersionIdentity
    kind: Literal["amends_provision", "clarifies", "supersedes_document", "unknown"]
    evidence_url: HttpUrl | None = None
    reference: Label

    @model_validator(mode="after")
    def validate_evidence(self) -> Self:
        if self.source == self.target or (self.kind != "unknown" and self.evidence_url is None):
            raise ValueError("invalid_regulatory_relationship")
        if self.evidence_url:
            origin(self.evidence_url)
        return self


class Inventory(Contract):
    schema_version: Literal[1] = 1
    jurisdiction: Literal["PK"] = "PK"
    reviewed_on: date
    sources: tuple[SourceEntry, ...]
    candidates: tuple[Candidate, ...]
    relationships: tuple[Relationship, ...] = ()

    @model_validator(mode="after")
    def verify_inventory(self) -> Self:
        sources = {source.source_id: source for source in self.sources}
        versions = {candidate.version for candidate in self.candidates}
        if len(sources) != len(self.sources) or len(versions) != len(self.candidates):
            raise ValueError("duplicate_inventory_identity")
        for candidate in self.candidates:
            source = sources.get(candidate.version.document.source_id)
            if (
                source is None
                or source.kind is not SourceKind.PUBLIC
                or source.public_origin is None
            ):
                raise ValueError("invalid_inventory_source")
            origin(candidate.source_url)
            if candidate.permission_evidence:
                origin(candidate.permission_evidence)
            if candidate.artifact_url and origin(candidate.artifact_url) != origin(
                source.public_origin
            ):
                raise ValueError("artifact_origin_mismatch")
        for link in self.relationships:
            if link.source not in versions or link.target not in versions:
                raise ValueError("unknown_relationship_endpoint")
        return self


class AcquisitionApproval(Contract):
    version: DocumentVersionIdentity
    artifact_url: HttpUrl
    local_use: RightsReview
    permission_url: HttpUrl
    operator: Key
    retention_owner: Key
    retain_until: date
    purpose: Label
    expected_sha256: Sha256 | None = None
    local_embedding: bool = False

    def verify(self, candidate: Candidate, today: date) -> None:
        origin(self.permission_url)
        if (
            self.version != candidate.version
            or self.artifact_url != candidate.artifact_url
            or self.local_use.status is not RightsStatus.APPROVED
            or candidate.local_use.status is RightsStatus.DENIED
            or today >= self.retain_until
            or candidate.format not in {Format.PDF, Format.CSV, Format.XLSX}
        ):
            raise ValueError("acquisition_not_approved")
