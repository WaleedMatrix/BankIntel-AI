"""Enforce the model-facing evidence boundary through published PostgreSQL indexes."""

from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import ExtractionStatus, Table
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.retrieval.rerank import RerankingService
from bankintel.retrieval.rerank_contracts import CandidateStrategy, PairInput, RerankConfiguration
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import RetrievalError, RetrievalIssue, SearchQuery
from bankintel.retrieval.service import RetrievalService
from scripts.provision_reranker import models
from tests.integration.test_document_persistence import (
    anyio_backend,
    catalog,
    migrated_database,
    root,
    sessions,
)
from tests.integration.test_retrieval import (
    _INTERNAL,
    _publish_hybrid,
    _scope,
    _SemanticProvider,
    admitted_run,
    financial,
    phrase,
)
from tests.unit.test_rerank import Words

pytestmark = [pytest.mark.database, pytest.mark.anyio]
_FIXTURES = (anyio_backend, catalog, migrated_database, root, sessions)


async def test_reranker_receives_only_authorized_postgres_candidates(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    embed = _SemanticProvider()
    table = Table(rows=(("Tier", "Reserve"), ("A", "(£12.25)")), header_rows=1)
    public = await admitted_run(catalog, history, (financial(table),))
    private = await admitted_run(
        catalog, history, (phrase("reserve forbidden model bait"),), access=_INTERNAL
    )
    reviewed = await admitted_run(
        catalog,
        history,
        (phrase("reserve partial safe"), financial(table, flagged=True)),
        status=ExtractionStatus.PARTIAL,
    )
    privates = [
        await _publish_hybrid(catalog, sessions, embed, specimen, coords)
        for specimen, coords in (
            (public, (0.8, 0.6)),
            (private, (1.0, 0.0)),
            (reviewed.model_copy(update={"review_confirmed": True}), (0.6, 0.8)),
        )
    ]
    failed = await admitted_run(catalog, history, (), status=ExtractionStatus.FAILED)
    scope = _scope(
        privates[0],
        privates[1],
        privates[2].model_copy(update={"review_confirmed": False}),
        privates[0].model_copy(update={"version_id": failed.version_id, "run_id": failed.run_id}),
    )
    sent: list[PairInput] = []

    def score(pairs: tuple[PairInput, ...]) -> tuple[float, ...]:
        sent.extend(pairs)
        return tuple(99.0 if "forbidden" in pair.evidence else 0.2 for pair in pairs)

    provider = SimpleNamespace(model=models().resolve("minilm-l6"), tokenizer=Words(), score=score)
    service = RerankingService(RetrievalService(sessions, resolver, provider=embed), provider)
    config = RerankConfiguration(
        strategy=CandidateStrategy.WEIGHTED_RRF, exact_reference_guard=True
    )
    ranked = await service.search(SearchQuery(text="reserve"), scope, config)
    assert ranked.candidates == 1 and ranked.status == "reranked" and sent
    assert all("forbidden" not in pair.evidence for pair in sent)
    evidence = ranked.results[0].original.evidence
    assert evidence.table is not None and evidence.table.original == table
    assert (
        evidence.scope.version.version_id == public.version_id
        and evidence.table.source.page.page_number == 2
    )
    exact = await service.search(SearchQuery(text="(£12.25)"), scope, config)
    assert exact.features.exact_guard_applied and exact.features.standalone_reference

    sent.clear()
    wrong = privates[0].model_copy(
        update={"embedding_generation_id": privates[1].embedding_generation_id}
    )
    with pytest.raises(RetrievalError, match=RetrievalIssue.EVIDENCE_MISMATCH):
        await service.search(SearchQuery(text="reserve"), _scope(wrong), config)
    assert not sent
