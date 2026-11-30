"""Resolve accepted evidence through the existing catalog and extraction history."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from uuid import UUID

from bankintel.documents.catalog import DocumentCatalog, VersionRecord
from bankintel.documents.evidence_eligibility import EvidenceIssue, evaluate_eligibility
from bankintel.documents.extraction import ExtractionResult
from bankintel.documents.extraction_history import ExtractionAttempt, ExtractionHistory
from bankintel.documents.identity import Contract, Sha256
from bankintel.documents.manifest import AccessClassification
from bankintel.retrieval.contracts import EvidenceScope


class EvidenceSelection(Contract):
    """Trusted caller inputs. The caller resolves permissions and confirms review."""

    version_id: Sha256
    run_id: UUID
    permitted_access: frozenset[AccessClassification]
    as_of: date | None = None
    review_confirmed: bool = False


class PreparationIssue(StrEnum):
    VERSION_NOT_FOUND = "version_not_found"
    RUN_NOT_FOUND = "run_not_found"
    ACCESS_OUTSIDE_SCOPE = "access_outside_scope"
    SUCCESSOR_APPLIES = "successor_applies"
    ARTIFACT_MISMATCH = "artifact_mismatch"


class EvidenceRejected(ValueError):
    def __init__(self, issue: EvidenceIssue | PreparationIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


@dataclass(frozen=True)
class PreparedEvidence:
    scope: EvidenceScope
    result: ExtractionResult
    trusted_tables: tuple[int, ...]


def _require_access(record: VersionRecord, selection: EvidenceSelection) -> None:
    if record.manifest.version.version_id != selection.version_id:
        raise EvidenceRejected(EvidenceIssue.VERSION_MISMATCH)
    if record.manifest.access not in selection.permitted_access:
        raise EvidenceRejected(PreparationIssue.ACCESS_OUTSIDE_SCOPE)


def prepare_snapshot(
    record: VersionRecord,
    attempt: ExtractionAttempt,
    selection: EvidenceSelection,
    *,
    successors: tuple[VersionRecord, ...],
) -> PreparedEvidence:
    """Prepare a trusted accepted snapshot, also used by the offline synthetic evaluation."""
    _require_access(record, selection)
    manifest = record.manifest
    if manifest.content_sha256 != record.artifact.sha256:
        raise EvidenceRejected(PreparationIssue.ARTIFACT_MISMATCH)
    decision = evaluate_eligibility(
        manifest,
        attempt,
        selected_run_id=selection.run_id,
        as_of=selection.as_of,
        review_confirmed=selection.review_confirmed,
    )
    if decision.issue is not None:
        raise EvidenceRejected(decision.issue)
    for successor in successors:
        start = successor.manifest.dates.effective_from.value
        if selection.as_of is None or (start is not None and start <= selection.as_of):
            raise EvidenceRejected(PreparationIssue.SUCCESSOR_APPLIES)

    # The eligibility policy returns the original block objects in run order.
    trusted = {id(block) for block in decision.structured_tables}
    return PreparedEvidence(
        scope=EvidenceScope(
            version=manifest.version,
            extraction_run_id=attempt.run_id,
            extraction_configuration_sha256=attempt.configuration.sha256,
            artifact_sha256=record.artifact.sha256,
            access=manifest.access,
            dates=manifest.dates,
            lifecycle=manifest.lifecycle,
            as_of=selection.as_of,
            provenance=manifest.provenance,
            redistribution=manifest.rights,
            extraction_status=decision.status,
            extraction_flags=tuple(sorted(decision.flags)),
            extraction_errors=attempt.result.errors,
            review_required=decision.review_required,
            review_confirmed=decision.review_required and selection.review_confirmed,
        ),
        result=attempt.result,
        trusted_tables=tuple(
            index for index, block in enumerate(attempt.result.blocks) if id(block) in trusted
        ),
    )


class EvidencePreparation:
    def __init__(self, catalog: DocumentCatalog, history: ExtractionHistory) -> None:
        self._catalog = catalog
        self._history = history

    async def prepare(self, selection: EvidenceSelection) -> PreparedEvidence:
        record = await self._catalog.get_version(selection.version_id)
        if record is None:
            raise EvidenceRejected(PreparationIssue.VERSION_NOT_FOUND)
        _require_access(record, selection)
        attempt = await self._history.get_run(selection.run_id)
        if attempt is None:
            raise EvidenceRejected(PreparationIssue.RUN_NOT_FOUND)
        successors = await self._catalog.successors(selection.version_id)
        return prepare_snapshot(record, attempt, selection, successors=successors)
