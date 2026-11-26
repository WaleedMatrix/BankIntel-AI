from datetime import date
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    Field,
    HttpUrl,
    StringConstraints,
    field_validator,
    model_validator,
)

from bankintel.documents.identity import Contract, DocumentVersionIdentity, Key, Sha256

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class SourceKind(StrEnum):
    PUBLIC = "public"
    SYNTHETIC = "synthetic"


class AccessClassification(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


class RightsStatus(StrEnum):
    UNREVIEWED = "unreviewed"
    APPROVED = "approved"
    DENIED = "denied"
    NOT_APPLICABLE = "not_applicable"


class RightsReview(Contract):
    status: RightsStatus
    decision_ref: Label | None = None

    @model_validator(mode="after")
    def verify_decision_reference(self) -> Self:
        decided = self.status in {RightsStatus.APPROVED, RightsStatus.DENIED}
        if decided != (self.decision_ref is not None):
            raise ValueError("Rights decisions require a reference only when reviewed")
        return self


def _https_origin(url: HttpUrl) -> tuple[str | None, int | None]:
    if url.scheme != "https" or url.username is not None or url.password is not None:
        raise ValueError("Public references require HTTPS without user information")
    return url.host, url.port


class SourceEntry(Contract):
    source_id: Key
    kind: SourceKind
    institution: Label
    public_origin: HttpUrl | None = None

    @model_validator(mode="after")
    def verify_origin(self) -> Self:
        if self.kind == SourceKind.PUBLIC:
            if self.public_origin is None:
                raise ValueError("Public sources require a registered HTTPS origin")
            _https_origin(self.public_origin)
        elif self.public_origin is not None:
            raise ValueError("Synthetic sources cannot declare a public origin")
        return self


class PublicProvenance(Contract):
    kind: Literal["public"]
    source_url: Annotated[str, StringConstraints(max_length=2083)]
    retrieved_at: AwareDatetime

    @field_validator("source_url")
    @classmethod
    def verify_source_url(cls, value: str) -> str:
        _https_origin(HttpUrl(value))
        return value


class SyntheticProvenance(Contract):
    kind: Literal["synthetic"]
    generator: Key
    generator_version: Label
    created_at: AwareDatetime


Provenance = Annotated[PublicProvenance | SyntheticProvenance, Field(discriminator="kind")]


class DateState(StrEnum):
    KNOWN = "known"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class DateFact(Contract):
    state: DateState
    value: date | None = None

    @model_validator(mode="after")
    def verify_value(self) -> Self:
        if (self.state == DateState.KNOWN) != (self.value is not None):
            raise ValueError("A known date requires a value")
        return self


class EffectiveDates(Contract):
    published: DateFact
    effective_from: DateFact
    effective_until: DateFact

    @model_validator(mode="after")
    def verify_interval(self) -> Self:
        start, end = self.effective_from, self.effective_until
        if start.state == DateState.NOT_APPLICABLE and end.state != DateState.NOT_APPLICABLE:
            raise ValueError("A non-applicable start requires a non-applicable end")
        if start.value is not None and end.value is not None and end.value <= start.value:
            raise ValueError("The exclusive end must follow the effective start")
        return self


class MediaType(StrEnum):
    PDF = "application/pdf"
    TEXT = "text/plain"


class Lifecycle(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"


class RedistributionApproval(Contract):
    version: DocumentVersionIdentity
    content_sha256: Sha256
    decision_ref: Label


class IngestionManifest(Contract):
    schema_version: Literal[1]
    version: DocumentVersionIdentity
    title: Label
    institution: Label
    provenance: Provenance
    access: AccessClassification
    rights: RightsReview
    dates: EffectiveDates
    lifecycle: Lifecycle
    supersedes: Key | None = None
    relative_path: Annotated[str, StringConstraints(min_length=1, max_length=1024)]
    # Well-formed but unsupported declarations reach the quarantine decision.
    media_type: Annotated[
        str,
        StringConstraints(max_length=127, pattern=r"^[a-z0-9][a-z0-9.+_-]*/[a-z0-9][a-z0-9.+_-]*$"),
    ]
    content_sha256: Sha256

    @field_validator("schema_version", mode="before")
    @classmethod
    def verify_schema_version_type(cls, value: object) -> int:
        if type(value) is not int:
            raise ValueError("Schema version must be an integer")
        return value

    @model_validator(mode="after")
    def verify_governance(self) -> Self:
        if self.access in {AccessClassification.CONFIDENTIAL, AccessClassification.RESTRICTED}:
            raise ValueError("The corpus excludes confidential and restricted inputs")
        if self.provenance.kind == "public" and self.rights.status == RightsStatus.NOT_APPLICABLE:
            raise ValueError("Public material requires a rights review state")
        if self.supersedes == self.version.version_key:
            raise ValueError("A version cannot supersede itself")
        return self

    def matches_source(self, source: SourceEntry) -> bool:
        if (
            self.version.document.source_id != source.source_id
            or self.institution != source.institution
            or self.provenance.kind != source.kind
        ):
            return False
        if isinstance(self.provenance, PublicProvenance):
            return source.public_origin is not None and _https_origin(
                HttpUrl(self.provenance.source_url)
            ) == _https_origin(source.public_origin)
        return True

    def allows_redistribution(self, approval: RedistributionApproval | None) -> bool:
        """Check a review supplied by the policy owner for this exact version."""
        return (
            self.access == AccessClassification.PUBLIC
            and self.rights.status == RightsStatus.APPROVED
            and approval is not None
            and self.version == approval.version
            and self.content_sha256 == approval.content_sha256
            and self.rights.decision_ref == approval.decision_ref
        )
