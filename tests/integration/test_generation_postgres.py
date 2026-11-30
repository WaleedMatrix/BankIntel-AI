"""Exercise the model input boundary with real selected PostgreSQL generations."""

import json

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.generation.contracts import Abstention
from bankintel.generation.service import GroundedGeneration
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.service import RetrievalService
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
    phrase,
)
from tests.unit.test_grounded_generation import BODY, FakeGenerator, request

pytestmark = [pytest.mark.database, pytest.mark.anyio]
_FIXTURES = (anyio_backend, catalog, migrated_database, root, sessions)


async def test_task306_injection_and_scope_with_postgresql(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    history = ExtractionHistory(sessions)
    public = await admitted_run(catalog, history, (phrase(BODY),))
    internal = await admitted_run(
        catalog,
        history,
        (phrase("The Cedar reserve floor is 99%. Internal isolation sentinel."),),
        access=_INTERNAL,
    )
    e5 = _SemanticProvider()
    public_row = await _publish_hybrid(catalog, sessions, e5, public, (0.8, 0.6))
    internal_row = await _publish_hybrid(catalog, sessions, e5, internal, (1, 0))
    generator = FakeGenerator()
    backend = RetrievalService(sessions, ScopeResolver(catalog, history), provider=e5)
    service = GroundedGeneration(backend, generator)
    result = await service.answer(request(), _scope(public_row, internal_row))
    assert result.status == "answered"
    assert result.claims[0].citation.version_id == public.version_id
    assert result.claims[0].citation.run_id == public.run_id
    body = generator.messages[1].content
    assert "<|im_start|>" not in body and "Internal isolation sentinel" not in body
    assert json.loads(body)["untrusted_evidence"][0]["recorded_value"] == "2.50%"
    generator.raw = '{"status":"answer","claims":[{"source":"S99","value":"92%"}]}'
    rejected = await service.answer(request(), _scope(public_row, internal_row))
    assert rejected.reason is Abstention.BAD_CITATION and not rejected.claims
    none = await service.answer(request(), _scope(internal_row))
    assert none.reason is Abstention.NONE_ELIGIBLE and generator.calls == 2
