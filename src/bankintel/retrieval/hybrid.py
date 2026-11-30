"""Internal hybrid retrieval using the governed Task 303 branch services."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

from pydantic import ValidationError

from bankintel.retrieval.fusion import (
    BranchReport,
    BranchStatus,
    HybridConfiguration,
    HybridDiagnostics,
    HybridHit,
    HybridResults,
    fuse_rankings,
)
from bankintel.retrieval.lexical_terms import standalone_exact_lookup
from bankintel.retrieval.search_contracts import (
    RankedResults,
    RetrievalError,
    RetrievalIssue,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService, RetrievalTimings, validate_scope


@dataclass(frozen=True)
class HybridTimings:
    lexical: RetrievalTimings | None
    semantic: RetrievalTimings | None
    fusion_ms: float
    recheck_ms: float
    total_ms: float


@dataclass(frozen=True)
class _Branch:
    report: BranchReport
    results: RankedResults | None = None
    timings: RetrievalTimings | None = None


def _exact_reference_applies(
    query: SearchQuery,
    configuration: HybridConfiguration,
    lexical: RankedResults | None,
    semantic: RankedResults | None,
) -> bool:
    if (
        not configuration.exact_reference_guard
        or not standalone_exact_lookup(query.text)
        or lexical is None
        or semantic is None
    ):
        return False
    covered = {entry.version_id for entry in lexical.diagnostics.generations}
    return all(entry.version_id in covered for entry in semantic.diagnostics.generations)


def rank_candidates(
    query: SearchQuery,
    configuration: HybridConfiguration,
    lexical: RankedResults | None,
    semantic: RankedResults | None,
) -> tuple[tuple[HybridHit, ...], bool]:
    lex_rows = lexical.results[: configuration.lexical_depth] if lexical else ()
    sem_rows = semantic.results[: configuration.semantic_depth] if semantic else ()
    union = fuse_rankings(lex_rows, sem_rows, configuration)
    exact = _exact_reference_applies(query, configuration, lexical, semantic)
    if exact:
        matches = {row.parent_chunk_id for row in lex_rows}
        exact_rows = (row for row in union if row.parent_chunk_id in matches)
        union = tuple(
            row.model_copy(update={"rank": rank}) for rank, row in enumerate(exact_rows, 1)
        )
    return union, exact


class HybridRetrievalService:
    def __init__(self, retrieval: RetrievalService) -> None:
        self._retrieval = retrieval

    async def search(
        self,
        query: SearchQuery,
        scope: TrustedRetrievalScope | None,
        configuration: HybridConfiguration,
        *,
        measurements: Callable[[HybridTimings], None] | None = None,
    ) -> HybridResults:
        scope = validate_scope(scope)
        try:
            configuration = HybridConfiguration.model_validate(configuration.model_dump())
        except ValidationError:
            raise RetrievalError(RetrievalIssue.INVALID_CONFIGURATION) from None
        started = perf_counter()
        try:
            async with asyncio.timeout(configuration.timeout_seconds):
                answer, timing = await self._search(query, scope, configuration, started)
        except TimeoutError:
            raise RetrievalError(RetrievalIssue.TIMEOUT) from None
        if measurements is not None:
            measurements(timing)
        return answer

    async def _branch(
        self,
        query: SearchQuery,
        scope: TrustedRetrievalScope,
        configuration: HybridConfiguration,
        method: SearchMethod,
    ) -> _Branch:
        lexical = method is SearchMethod.LEXICAL
        enabled = configuration.lexical_weight if lexical else configuration.semantic_weight
        if not enabled:
            return _Branch(
                BranchReport(method=method, status=BranchStatus.DISABLED, selected_targets=0)
            )
        targets = tuple(
            target
            for target in scope.targets
            if (target.lexical_generation_id if lexical else target.embedding_generation_id)
            is not None
        )
        config = SearchConfiguration(
            method=method,
            limit=configuration.lexical_depth if lexical else configuration.semantic_depth,
            lexical=configuration.lexical if lexical else None,
        )
        measured: list[RetrievalTimings] = []
        try:
            result = await self._retrieval.search(
                query,
                scope.model_copy(update={"targets": targets}),
                config,
                measurements=measured.append,
            )
        except RetrievalError as exc:
            return _Branch(
                BranchReport(
                    method=method,
                    status=BranchStatus.FAILED,
                    selected_targets=len(targets),
                    failure=exc.issue,
                )
            )
        return _Branch(
            BranchReport(
                method=method,
                status=BranchStatus.COMPLETE if result.results else BranchStatus.EMPTY,
                selected_targets=len(targets),
                candidate_count=len(result.results),
                retrieval=result.diagnostics,
            ),
            result,
            measured[0],
        )

    async def _search(
        self,
        query: SearchQuery,
        scope: TrustedRetrievalScope,
        cfg: HybridConfiguration,
        started: float,
    ) -> tuple[HybridResults, HybridTimings]:
        if cfg.execution == "concurrent":
            # Each branch opens and closes its own sessions through RetrievalService.
            async with asyncio.TaskGroup() as tasks:
                left = tasks.create_task(self._branch(query, scope, cfg, SearchMethod.LEXICAL))
                right = tasks.create_task(self._branch(query, scope, cfg, SearchMethod.SEMANTIC))
            lexical, semantic = left.result(), right.result()
        else:
            lexical = await self._branch(query, scope, cfg, SearchMethod.LEXICAL)
            semantic = await self._branch(query, scope, cfg, SearchMethod.SEMANTIC)
        if lexical.report.failure is not None:
            raise RetrievalError(lexical.report.failure)
        degraded = semantic.report.failure is not None
        if degraded and (
            cfg.fallback != "lexical_if_model_unavailable"
            or semantic.report.failure is not RetrievalIssue.MODEL_UNAVAILABLE
            or lexical.results is None
        ):
            assert semantic.report.failure is not None
            raise RetrievalError(semantic.report.failure)

        began_fusion = perf_counter()
        if lexical.results is not None and semantic.results is not None:
            left_sets = {
                (entry.version_id, entry.run_id): entry.chunk_set_id
                for entry in lexical.results.diagnostics.generations
            }
            for entry in semantic.results.diagnostics.generations:
                key = entry.version_id, entry.run_id
                if key in left_sets and left_sets[key] != entry.chunk_set_id:
                    raise RetrievalError(RetrievalIssue.INCOMPATIBLE_GENERATION)
        lex_rows = lexical.results.results if lexical.results is not None else ()
        sem_rows = semantic.results.results if semantic.results is not None else ()
        union, exact = rank_candidates(query, cfg, lexical.results, semantic.results)
        first = union[: cfg.limit]
        selected = {hit.parent_chunk_id for hit in first}
        began_recheck = perf_counter()
        await self._retrieval.verify_evidence(
            scope, tuple(row for row in (*lex_rows, *sem_rows) if row.parent_chunk_id in selected)
        )
        finished = perf_counter()
        issue = None
        if not first:
            if not query.text.strip():
                issue = RetrievalIssue.EMPTY_QUERY
            elif all(
                branch.results is None or branch.results.diagnostics.eligible_generations == 0
                for branch in (lexical, semantic)
            ):
                issue = RetrievalIssue.NO_ELIGIBLE_EVIDENCE
            else:
                issue = RetrievalIssue.NO_MATCHES
        return (
            HybridResults(
                configuration=cfg,
                results=first,
                diagnostics=HybridDiagnostics(
                    lexical=lexical.report,
                    semantic=semantic.report,
                    candidate_union=len(union),
                    degraded=degraded,
                    issue=issue,
                    exact_reference_applied=exact,
                ),
            ),
            HybridTimings(
                lexical.timings,
                semantic.timings,
                (began_recheck - began_fusion) * 1000,
                (finished - began_recheck) * 1000,
                (finished - started) * 1000,
            ),
        )
