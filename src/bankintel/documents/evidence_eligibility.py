"""Determine evidence quality and version applicability for an internal consumer."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from uuid import UUID

from bankintel.documents.extraction import ContentBlock, ExtractionStatus, QualityFlag
from bankintel.documents.extraction_history import ExtractionAttempt
from bankintel.documents.extraction_quality import TABLE_REVIEW_FLAGS, supported_table
from bankintel.documents.manifest import DateState, IngestionManifest, Lifecycle

_REVIEW_FLAGS = TABLE_REVIEW_FLAGS | {
    QualityFlag.MISSING_CONTENT,
    QualityFlag.LOW_CONFIDENCE,
    QualityFlag.UNSUPPORTED_FEATURE,
}


class EvidenceIssue(StrEnum):
    UNSELECTED_RUN = "unselected_run"
    VERSION_MISMATCH = "version_mismatch"
    FAILED_EXTRACTION = "failed_extraction"
    VERSION_OUTSIDE_SCOPE = "version_outside_scope"
    REVIEW_REQUIRED = "review_required"


@dataclass(frozen=True)
class EvidenceEligibility:
    manifest: IngestionManifest
    run_id: UUID
    status: ExtractionStatus
    flags: frozenset[QualityFlag]
    review_required: bool
    issue: EvidenceIssue | None
    structured_tables: tuple[ContentBlock, ...]


def _version_applies(manifest: IngestionManifest, as_of: date | None) -> bool:
    if manifest.lifecycle is Lifecycle.WITHDRAWN:
        return False
    if as_of is None:
        return manifest.lifecycle is Lifecycle.ACTIVE
    start = manifest.dates.effective_from.value
    end = manifest.dates.effective_until
    return (
        start is not None
        and as_of >= start
        and (end.state is DateState.NOT_APPLICABLE or (end.value is not None and as_of < end.value))
    )


def evaluate_eligibility(
    manifest: IngestionManifest,
    attempt: ExtractionAttempt,
    *,
    selected_run_id: UUID | None,
    as_of: date | None = None,
    review_confirmed: bool = False,
) -> EvidenceEligibility:
    """Apply eligibility rules. The caller separately enforces authorization and version policy."""
    result = attempt.result
    flags = frozenset(result.quality_flags).union(
        (flag for page in result.pages for flag in page.quality_flags),
        (flag for block in result.blocks for flag in block.quality_flags),
    )
    review = result.status is ExtractionStatus.PARTIAL or bool(flags & _REVIEW_FLAGS)
    if selected_run_id != attempt.run_id:
        issue = EvidenceIssue.UNSELECTED_RUN
    elif manifest.version != result.version:
        issue = EvidenceIssue.VERSION_MISMATCH
    elif result.status is ExtractionStatus.FAILED:
        issue = EvidenceIssue.FAILED_EXTRACTION
    elif not _version_applies(manifest, as_of):
        issue = EvidenceIssue.VERSION_OUTSIDE_SCOPE
    elif review and not review_confirmed:
        issue = EvidenceIssue.REVIEW_REQUIRED
    else:
        issue = None

    tables: tuple[ContentBlock, ...] = ()
    if issue is None and not review:
        tables = tuple(block for block in result.blocks if supported_table(block))
    return EvidenceEligibility(
        manifest, attempt.run_id, result.status, flags, review, issue, tables
    )
