"""Resolve explicitly authorized versions against the existing evidence policy."""

from dataclasses import dataclass

from bankintel.documents.catalog import DocumentCatalog, VersionRecord
from bankintel.documents.evidence_eligibility import EvidenceIssue
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import DateState
from bankintel.retrieval.evidence import (
    EvidenceRejected,
    EvidenceSelection,
    PreparationIssue,
    PreparedEvidence,
    prepare_snapshot,
)
from bankintel.retrieval.search_contracts import CandidateSelection, TrustedRetrievalScope

_INELIGIBLE = frozenset(
    {
        EvidenceIssue.VERSION_OUTSIDE_SCOPE,
        EvidenceIssue.FAILED_EXTRACTION,
        EvidenceIssue.REVIEW_REQUIRED,
        PreparationIssue.SUCCESSOR_APPLIES,
        PreparationIssue.ACCESS_OUTSIDE_SCOPE,
    }
)


@dataclass(frozen=True)
class ScopedEvidence:
    target: CandidateSelection
    version: VersionRecord
    prepared: PreparedEvidence


class ScopeResolver:
    def __init__(self, catalog: DocumentCatalog, history: ExtractionHistory) -> None:
        self._catalog = catalog
        self._history = history

    async def resolve_one(
        self, scope: TrustedRetrievalScope, target: CandidateSelection
    ) -> ScopedEvidence | None:
        version = await self._catalog.get_version(target.version_id)
        if version is None or version.manifest.access not in scope.permitted_access:
            return None
        dates = version.manifest.dates
        cutoff = scope.published_on_or_before
        if cutoff is not None and (
            dates.published.state is not DateState.KNOWN
            or dates.published.value is None
            or dates.published.value > cutoff
        ):
            return None
        run = await self._history.get_run(target.run_id)
        if run is None:
            raise EvidenceRejected(PreparationIssue.RUN_NOT_FOUND)
        selection = EvidenceSelection(
            version_id=target.version_id,
            run_id=target.run_id,
            review_confirmed=target.review_confirmed,
            permitted_access=scope.permitted_access,
            as_of=scope.as_of,
        )
        successors = await self._catalog.successors(target.version_id)
        try:
            prepared = prepare_snapshot(version, run, selection, successors=successors)
        except EvidenceRejected as exc:
            if exc.issue in _INELIGIBLE:
                return None
            raise
        return ScopedEvidence(target, version, prepared)

    async def resolve(self, scope: TrustedRetrievalScope) -> tuple[ScopedEvidence, ...]:
        evidence = []
        for target in scope.targets:
            item = await self.resolve_one(scope, target)
            if item is not None:
                evidence.append(item)
        return tuple(evidence)
