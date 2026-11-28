"""Governed first-stage retrieval followed by local parent-level reranking."""

import asyncio
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from time import perf_counter

from pydantic import ValidationError

from bankintel.retrieval.fusion import HybridConfiguration, HybridHit, HybridResults
from bankintel.retrieval.hybrid import HybridRetrievalService, HybridTimings
from bankintel.retrieval.lexical_terms import standalone_exact_lookup
from bankintel.retrieval.rerank_contracts import (
    Candidate,
    CandidateStrategy,
    PairInput,
    PairReference,
    QueryFeatures,
    RerankConfiguration,
    RerankedHit,
    RerankError,
    RerankIssue,
    RerankResults,
)
from bankintel.retrieval.rerank_pairs import prepare_pairs
from bankintel.retrieval.rerank_runtime import OfflineReranker
from bankintel.retrieval.search_contracts import (
    LexicalConfiguration,
    RankedResults,
    RetrievalError,
    RetrievalIssue,
    RetrievalResult,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService, RetrievalTimings, validate_scope

FirstStage = RankedResults | HybridResults


@dataclass(frozen=True)
class RerankTimings:
    retrieval_ms: float
    reconstruction_ms: float
    authorization_ms: float
    preparation_ms: float
    inference_ms: float
    aggregation_ms: float
    total_ms: float


def aggregate(
    candidates: tuple[Candidate, ...], pairs: tuple[PairInput, ...], scores: tuple[float, ...]
) -> tuple[RerankedHit, ...]:
    if len(scores) != len(pairs) or not all(isfinite(score) for score in scores):
        raise RerankError(RerankIssue.INVALID_SCORE)
    by_id = {candidate.parent_chunk_id: candidate for candidate in candidates}
    if len(by_id) != len(candidates):
        raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
    best: dict[str, tuple[float, PairReference]] = {}
    for pair, score in zip(pairs, scores, strict=True):
        ref = pair.reference
        if ref.parent_chunk_id not in by_id:
            raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
        old = best.get(ref.parent_chunk_id)
        if old is None or (-score, ref.sequence, ref.segment_id) < (
            -old[0],
            old[1].sequence,
            old[1].segment_id,
        ):
            best[ref.parent_chunk_id] = score, ref
    if best.keys() != by_id.keys():
        raise RerankError(RerankIssue.UNSUPPORTED_EVIDENCE)
    order = sorted(best, key=lambda parent: (-best[parent][0], by_id[parent].rank, parent))
    return tuple(
        RerankedHit(
            rank=rank, original=by_id[parent], score=best[parent][0], best_pair=best[parent][1]
        )
        for rank, parent in enumerate(order, 1)
    )


def _inputs_to_verify(
    stage: FirstStage, candidates: tuple[Candidate, ...]
) -> tuple[RetrievalResult, ...]:
    if isinstance(stage, RankedResults):
        selected = {hit.parent_chunk_id for hit in candidates}
        return tuple(hit for hit in stage.results if hit.parent_chunk_id in selected)
    rows = []
    for hit in candidates:
        if not isinstance(hit, HybridHit):
            raise RetrievalError(RetrievalIssue.EVIDENCE_MISMATCH)
        for component in hit.contributions:
            method = component.method
            lexical = stage.configuration.lexical if method is SearchMethod.LEXICAL else None
            cfg = SearchConfiguration(method=method, lexical=lexical)
            rows.append(
                RetrievalResult(
                    rank=component.rank,
                    parent_chunk_id=hit.parent_chunk_id,
                    generation_id=component.generation_id,
                    matching_segment_id=component.matching_segment_id,
                    model_id=component.model_id,
                    inference_sha256=component.inference_sha256,
                    raw_score=component.raw_score,
                    score_kind=component.score_kind,
                    configuration=cfg,
                    evidence=hit.evidence,
                )
            )
    return tuple(rows)


class RerankingService:
    def __init__(self, retrieval: RetrievalService, provider: OfflineReranker | None) -> None:
        self._retrieval = retrieval
        self._hybrid = HybridRetrievalService(retrieval)
        self._provider = provider
        self._inference_slot = asyncio.Lock()

    async def _score(
        self, provider: OfflineReranker, pairs: tuple[PairInput, ...]
    ) -> tuple[float, ...]:
        await self._inference_slot.acquire()
        worker = asyncio.create_task(asyncio.to_thread(provider.score, pairs))

        def release(done: asyncio.Task[tuple[float, ...]]) -> None:
            self._inference_slot.release()
            if not done.cancelled():
                done.exception()

        worker.add_done_callback(release)
        return await asyncio.shield(worker)

    async def generate(
        self,
        query: SearchQuery,
        scope: TrustedRetrievalScope,
        config: RerankConfiguration,
        *,
        measurements: Callable[[RetrievalTimings | HybridTimings], None] | None = None,
    ) -> FirstStage:
        if config.strategy in {CandidateStrategy.SEMANTIC, CandidateStrategy.LEXICAL}:
            method = SearchMethod(config.strategy.value)
            profile = LexicalConfiguration() if method is SearchMethod.LEXICAL else None
            return await self._retrieval.search(
                query,
                scope,
                SearchConfiguration(method=method, limit=config.depth, lexical=profile),
                measurements=measurements,
            )
        weighted = config.strategy is CandidateStrategy.WEIGHTED_RRF
        depth = max(config.depth, 10 if weighted else 20)
        return await self._hybrid.search(
            query,
            scope,
            HybridConfiguration(
                lexical_depth=depth,
                semantic_depth=depth,
                limit=config.depth,
                smoothing=10 if weighted else 60,
                lexical_weight=0.5 if weighted else 1,
                exact_reference_guard=config.exact_reference_guard,
            ),
            measurements=measurements,
        )

    async def search(
        self,
        query: SearchQuery,
        scope: TrustedRetrievalScope | None,
        config: RerankConfiguration,
        *,
        measurements: Callable[[RerankTimings], None] | None = None,
    ) -> RerankResults:
        scope = validate_scope(scope)
        try:
            config = RerankConfiguration.model_validate(config.model_dump())
            query = SearchQuery.model_validate(query.model_dump())
        except ValidationError:
            raise RerankError(RerankIssue.INVALID_CONFIGURATION) from None
        try:
            async with asyncio.timeout(config.timeout_seconds):
                answer, timing = await self._search(query, scope, config)
        except TimeoutError:
            raise RerankError(RerankIssue.TIMEOUT) from None
        if measurements is not None:
            measurements(timing)
        return answer

    async def _search(
        self, query: SearchQuery, scope: TrustedRetrievalScope, config: RerankConfiguration
    ) -> tuple[RerankResults, RerankTimings]:
        started = perf_counter()
        stage_timings: list[RetrievalTimings | HybridTimings] = []
        initial = await self.generate(query, scope, config, measurements=stage_timings.append)
        retrieved = perf_counter()
        reconstruction = 0.0
        if stage_timings:
            stage_timing = stage_timings[0]
            if isinstance(stage_timing, RetrievalTimings):
                reconstruction = stage_timing.reconstruction_ms
            else:
                reconstruction = sum(
                    item.reconstruction_ms
                    for item in (stage_timing.lexical, stage_timing.semantic)
                    if item is not None
                )
        candidates = initial.results
        guarded = isinstance(initial, HybridResults) and initial.diagnostics.exact_reference_applied
        features = QueryFeatures(
            standalone_reference=standalone_exact_lookup(query.text),
            exact_guard_applied=guarded,
            transformations=("exact_reference_guard",) if guarded else (),
        )
        provider = self._provider
        if (
            provider
            and config.expected_model_id
            and config.expected_model_id != provider.model.model_id
        ):
            raise RerankError(RerankIssue.INVALID_CONFIGURATION)
        if not candidates:
            return (
                RerankResults(
                    configuration=config,
                    model_id=provider.model.model_id if provider else None,
                    status="empty",
                    first_stage=initial.diagnostics,
                    candidates=0,
                    features=features,
                    results=(),
                ),
                RerankTimings(
                    (retrieved - started) * 1000,
                    reconstruction,
                    0,
                    0,
                    0,
                    0,
                    (retrieved - started) * 1000,
                ),
            )
        await self._retrieval.verify_evidence(scope, _inputs_to_verify(initial, candidates))
        verified = perf_counter()
        prepared = inferred = aggregated = verified
        pairs: tuple[PairInput, ...] = ()
        fallback = None
        try:
            if provider is None:
                raise RerankError(RerankIssue.MODEL_UNAVAILABLE)
            pairs = await asyncio.to_thread(
                prepare_pairs,
                query,
                candidates,
                provider.model,
                provider.tokenizer,
                pair_budget=config.pair_budget,
            )
            prepared = perf_counter()
            scores = await self._score(provider, pairs)
            inferred = perf_counter()
            ranked = aggregate(candidates, pairs, scores)[: config.limit]
            aggregated = perf_counter()
        except RerankError as error:
            if not config.fallback_if_unavailable or error.issue != RerankIssue.MODEL_UNAVAILABLE:
                raise
            fallback = error.issue
            ranked = tuple(
                RerankedHit(rank=hit.rank, original=hit) for hit in candidates[: config.limit]
            )
            inferred = aggregated = perf_counter()
        await self._retrieval.verify_evidence(
            scope, _inputs_to_verify(initial, tuple(row.original for row in ranked))
        )
        finished = perf_counter()
        return (
            RerankResults(
                configuration=config,
                model_id=provider.model.model_id if provider else None,
                status="fallback" if fallback else "reranked",
                first_stage=initial.diagnostics,
                candidates=len(candidates),
                scored_pairs=len(pairs) if not fallback else 0,
                split_parents=sum(
                    count > 1
                    for count in Counter(pair.reference.parent_chunk_id for pair in pairs).values()
                )
                if not fallback
                else 0,
                fallback_reason=fallback,
                features=features,
                results=ranked,
            ),
            RerankTimings(
                (retrieved - started) * 1000,
                reconstruction,
                (verified - retrieved + finished - aggregated) * 1000,
                (prepared - verified) * 1000,
                (inferred - prepared) * 1000,
                (aggregated - inferred) * 1000,
                (finished - started) * 1000,
            ),
        )
