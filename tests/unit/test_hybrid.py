import asyncio
from collections.abc import Callable
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from bankintel.documents.manifest import AccessClassification
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.evidence import prepare_snapshot
from bankintel.retrieval.fusion import (
    BranchStatus,
    HybridConfiguration,
    HybridResults,
    fuse_rankings,
)
from bankintel.retrieval.hybrid import HybridRetrievalService
from bankintel.retrieval.lexical_terms import standalone_exact_lookup
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    EvidenceReference,
    IndexedGeneration,
    LexicalConfiguration,
    RankedResults,
    RetrievalDiagnostics,
    RetrievalError,
    RetrievalIssue,
    RetrievalResult,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService, RetrievalTimings
from scripts.chunking_fixtures import corpus


def hit(
    parent: int, rank: int, method: SearchMethod, *, case: str = "policy-current"
) -> RetrievalResult:
    example = next(item for item in corpus() if item.name == case)
    prepared = prepare_snapshot(example.record, example.attempt, example.selection, successors=())
    chunk = build_chunks(prepared).payload.chunks[0]
    lexical = method is SearchMethod.LEXICAL
    return RetrievalResult(
        rank=rank,
        parent_chunk_id=f"{parent:064x}",
        generation_id=("a" if lexical else "b") * 64,
        matching_segment_id=None if lexical else "c" * 64,
        model_id=None if lexical else "d" * 64,
        inference_sha256=None if lexical else "e" * 64,
        raw_score=0.2 if lexical else 0.4,
        score_kind="ts_rank_cd" if lexical else "cosine_distance",
        configuration=SearchConfiguration(
            method=method, lexical=LexicalConfiguration() if lexical else None
        ),
        evidence=EvidenceReference(
            scope=prepared.scope,
            title=example.record.manifest.title,
            section_path=chunk.payload.section_path,
            text=chunk.payload.text,
        ),
    )


L = SearchMethod.LEXICAL
S = SearchMethod.SEMANTIC


def test_rrf_weighted_scores_and_missing_contribution() -> None:
    lexical = (hit(1, 1, L), hit(2, 2, L), hit(3, 3, L))
    semantic = (hit(2, 1, S), hit(3, 2, S))
    assert [row.fused_score for row in fuse_rankings(lexical, semantic, HybridConfiguration())] == (
        pytest.approx([1 / 62 + 1 / 61, 1 / 63 + 1 / 62, 1 / 61])
    )
    two, three, one = fuse_rankings(
        lexical, semantic, HybridConfiguration(smoothing=10, lexical_weight=2)
    )
    assert [int(row.parent_chunk_id, 16) for row in (two, three, one)] == [2, 3, 1]
    assert two.fused_score == pytest.approx(2 / 12 + 1 / 11)
    assert [part.reciprocal_score for part in two.contributions] == pytest.approx([2 / 12, 1 / 11])
    assert [part.rank for part in two.contributions] == [2, 1]
    assert [part.raw_score for part in two.contributions] == [0.2, 0.4]
    assert two.contributions[1].matching_segment_id == "c" * 64
    assert one.fused_score == pytest.approx(2 / 11) and len(one.contributions) == 1
    assert [row.rank for row in (two, three, one)] == [1, 2, 3]


def test_rrf_deterministic_ties_and_identity_conflicts() -> None:
    left = (hit(2, 1, L), hit(1, 2, L))
    right = (hit(1, 1, S), hit(2, 2, S))
    config = HybridConfiguration()
    assert [int(row.parent_chunk_id, 16) for row in fuse_rankings(left, right, config)] == [1, 2]
    for lexical, semantic in (
        ((left[0], left[0].model_copy(update={"rank": 2})), ()),
        (left, (hit(1, 1, S, case="policy-2020"),)),
        ((left[1],), ()),
        ((right[0],), ()),
        ((left[0].model_copy(update={"raw_score": float("nan")}),), ()),
    ):
        with pytest.raises(RetrievalError, match=RetrievalIssue.EVIDENCE_MISMATCH):
            fuse_rankings(lexical, semantic, config)
    assert not fuse_rankings((), (), config)
    assert fuse_rankings((), right, config)[0].fused_score == pytest.approx(1 / 61)
    with pytest.raises(RetrievalError, match=RetrievalIssue.INVALID_CONFIGURATION):
        fuse_rankings(left, (), HybridConfiguration(lexical_weight=0.0))
    with pytest.raises(RetrievalError, match=RetrievalIssue.INVALID_CONFIGURATION):
        fuse_rankings(left, (), config.model_copy(update={"lexical_weight": float("inf")}))


def test_exact_lookup_requires_a_full_identifier_or_distinctive_amount() -> None:
    for text in (
        "ＣＩＲＣ-2025/07",
        "POL-RSK-19",
        "SEC-12.4",
        "FY-2025/Q1",
        "(£1,250.75)",
        "2.50%",
    ):
        assert standalone_exact_lookup(text)
    for text in ("2025", "12.4", "What is POL-RSK-19?", '"CIRC-2025/07"', "Q1 2025"):
        assert not standalone_exact_lookup(text)
    with pytest.raises(ValidationError):
        HybridConfiguration(
            exact_reference_guard=True, lexical=LexicalConfiguration(exact_references=False)
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("smoothing", 0),
        ("smoothing", 1001),
        ("lexical_depth", 0),
        ("semantic_depth", 51),
        ("limit", 51),
        ("lexical_weight", float("nan")),
        ("lexical_weight", -1),
        ("semantic_weight", float("inf")),
        ("semantic_weight", 100.01),
        ("timeout_seconds", 0.0),
    ],
)
def test_configuration_rejects_invalid_bounds(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        HybridConfiguration.model_validate({field: value})
    with pytest.raises(ValidationError):
        HybridConfiguration(lexical_weight=0, semantic_weight=0)


@pytest.fixture
def branches() -> tuple[AsyncMock, TrustedRetrievalScope]:
    prototype = hit(1, 1, L)
    target = CandidateSelection(
        version_id=prototype.evidence.scope.version.version_id,
        run_id=prototype.evidence.scope.extraction_run_id,
        lexical_generation_id="a" * 64,
        embedding_generation_id="b" * 64,
    )
    scope = TrustedRetrievalScope(
        permitted_access=frozenset({AccessClassification.PUBLIC}), targets=(target,)
    )
    return AsyncMock(spec=RetrievalService), scope


def branch_answer(
    method: SearchMethod, *, issue: RetrievalIssue | None = None, chunk_set: str = "9"
) -> RankedResults:
    row = hit(1, 1, method)
    return RankedResults(
        results=() if issue else (row,),
        configuration=row.configuration,
        diagnostics=RetrievalDiagnostics(
            selected_targets=1,
            eligible_generations=1,
            eligible_parents=1,
            excluded_targets=0,
            issue=issue,
            generations=(
                IndexedGeneration(
                    generation_id=row.generation_id,
                    version_id=row.evidence.scope.version.version_id,
                    run_id=row.evidence.scope.extraction_run_id,
                    chunk_set_id=chunk_set * 64,
                ),
            ),
        ),
    )


@pytest.mark.anyio
async def test_service_failure_policy_and_serialization(
    branches: tuple[AsyncMock, TrustedRetrievalScope],
) -> None:
    backend, scope = branches
    service = HybridRetrievalService(backend)
    semantic_failure: RetrievalIssue | None = RetrievalIssue.MODEL_UNAVAILABLE

    async def branch(
        query: SearchQuery,
        scope: TrustedRetrievalScope,
        config: SearchConfiguration,
        *,
        measurements: Callable[[RetrievalTimings], None],
    ) -> RankedResults:
        if config.method is S and semantic_failure is not None:
            raise RetrievalError(semantic_failure)
        measurements(RetrievalTimings(0, 0, 0, 0, 0))
        return branch_answer(config.method)

    backend.search.side_effect = branch
    query = SearchQuery(text="threshold")
    with pytest.raises(RetrievalError, match=RetrievalIssue.INVALID_SCOPE):
        await service.search(query, None, HybridConfiguration())
    backend.search.assert_not_awaited()
    default = HybridConfiguration()
    fallback = HybridConfiguration(fallback="lexical_if_model_unavailable", execution="concurrent")
    with pytest.raises(RetrievalError, match=RetrievalIssue.MODEL_UNAVAILABLE):
        await service.search(query, scope, default)
    response = await service.search(query, scope, fallback)
    assert (
        response.diagnostics.degraded
        and response.diagnostics.semantic.status is BranchStatus.FAILED
    )
    assert response.diagnostics.semantic.failure is RetrievalIssue.MODEL_UNAVAILABLE
    assert len(response.results[0].contributions) == 1
    assert HybridResults.model_validate_json(response.model_dump_json()) == response
    for unsafe in (
        RetrievalIssue.EVIDENCE_MISMATCH,
        RetrievalIssue.GENERATION_MISSING,
        RetrievalIssue.INCOMPATIBLE_GENERATION,
        RetrievalIssue.DATABASE_FAILURE,
    ):
        semantic_failure = unsafe
        with pytest.raises(RetrievalError, match=unsafe):
            await service.search(query, scope, fallback)
    semantic_failure = None
    backend.verify_evidence.side_effect = RetrievalError(RetrievalIssue.STALE_EVIDENCE)
    with pytest.raises(RetrievalError, match=RetrievalIssue.STALE_EVIDENCE):
        await service.search(query, scope, fallback)


@pytest.mark.anyio
async def test_service_empty_incompatible_and_timeout(
    branches: tuple[AsyncMock, TrustedRetrievalScope],
) -> None:
    backend, scope = branches
    service = HybridRetrievalService(backend)
    query = SearchQuery(text="threshold")
    other_set = "9"

    async def branch(
        query: SearchQuery,
        scope: TrustedRetrievalScope,
        config: SearchConfiguration,
        *,
        measurements: Callable[[RetrievalTimings], None],
    ) -> RankedResults:
        measurements(RetrievalTimings(0, 0, 0, 0, 0))
        return branch_answer(
            config.method,
            issue=RetrievalIssue.NO_MATCHES,
            chunk_set=other_set if config.method is S else "9",
        )

    backend.search.side_effect = branch
    config = HybridConfiguration()
    empty = await service.search(query, scope, config)
    assert not empty.results and not empty.diagnostics.degraded
    assert empty.diagnostics.issue is RetrievalIssue.NO_MATCHES
    assert (
        empty.diagnostics.lexical.status is empty.diagnostics.semantic.status is BranchStatus.EMPTY
    )
    only = await service.search(query, scope, HybridConfiguration(semantic_weight=0))
    assert only.diagnostics.semantic.status is BranchStatus.DISABLED
    other_set = "8"
    with pytest.raises(RetrievalError, match=RetrievalIssue.INCOMPATIBLE_GENERATION):
        await service.search(query, scope, config)

    async def blocked(*args: object, **kwargs: object) -> None:
        await asyncio.Event().wait()

    backend.search.side_effect = blocked
    with pytest.raises(RetrievalError, match=RetrievalIssue.TIMEOUT):
        await service.search(query, scope, HybridConfiguration(timeout_seconds=0.05))
