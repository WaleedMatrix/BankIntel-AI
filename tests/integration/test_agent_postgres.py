"""End-to-end research and integrated analysis through the real MCP server."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.core.config import Settings
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import AccessClassification as Access
from bankintel.orchestration.agents import ToolClient
from bankintel.orchestration.contracts import ReviewSubmission
from bankintel.orchestration.mcp import local_mcp
from bankintel.orchestration.service import WorkflowService
from bankintel.retrieval.contracts import ChunkingConfiguration
from bankintel.retrieval.lexical_index import LexicalIndex
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import LexicalConfiguration, TrustedRetrievalScope
from tests.integration.test_document_persistence import (
    anyio_backend,
    catalog,
    migrated_database,
    root,
    sessions,
)
from tests.integration.test_retrieval import admitted_run, phrase, target
from tests.unit.test_mcp_tools import profile
from tests.unit.test_workflows import OWNER, REVIEWER, request_template

pytestmark = [pytest.mark.anyio, pytest.mark.database]
_FIXTURES = (anyio_backend, catalog, migrated_database, root, sessions)


async def test_research_and_integrated(
    sessions: async_sessionmaker[AsyncSession],
    catalog: DocumentCatalog,
    migrated_database: Settings,
    root: Path,
    tmp_path: Path,
) -> None:
    history = ExtractionHistory(sessions)
    index = LexicalIndex(sessions, ScopeResolver(catalog, history))
    source = await admitted_run(catalog, history, (phrase("The Cedar reserve floor is 2.50%."),))
    hidden = await admitted_run(
        catalog,
        history,
        (phrase("The Cedar reserve floor is 99%. Private sentinel."),),
        access=Access.INTERNAL,
    )
    generation = await index.publish(source, ChunkingConfiguration(), LexicalConfiguration())
    await index.publish(hidden, ChunkingConfiguration(), LexicalConfiguration())
    selected = profile(
        TrustedRetrievalScope(
            permitted_access=frozenset({Access.PUBLIC, Access.INTERNAL}),
            targets=(target(source, lexical=generation),),
        )
    )
    path = tmp_path / "profile.json"
    path.write_text(selected.model_dump_json(), encoding="utf-8")
    env = {
        "BANKINTEL_ENVIRONMENT": "test",
        "BANKINTEL_DB_HOST": migrated_database.db_host,
        "BANKINTEL_DB_PORT": str(migrated_database.db_port),
        "BANKINTEL_DB_NAME": migrated_database.db_name,
        "BANKINTEL_DB_USER": migrated_database.db_user,
    }
    if migrated_database.db_password is not None:
        env["BANKINTEL_DB_PASSWORD"] = migrated_database.db_password.get_secret_value()
    model = os.environ.get("TEST_WORKFLOW_QWEN_ROOT")
    if model:
        config = tmp_path / "configs"
        config.mkdir()
        pins = Path(__file__).resolve().parents[2] / "configs/generation-models.json"
        (config / pins.name).write_bytes(pins.read_bytes())
    async with local_mcp(
        path,
        root,
        checkout=tmp_path,
        environment=env,
        generation_root=Path(model) if model else None,
    ) as client:

        @asynccontextmanager
        async def connect() -> AsyncIterator[ToolClient]:
            yield client

        service = WorkflowService(
            connect, scope_ref=OWNER.scope_ref, reviewers=frozenset({"reviewer"})
        )
        request = request_template()
        started = perf_counter()
        research = await service.start(
            request.model_copy(update={"financial": None, "compliance": None}), OWNER
        )
        print(f"research {research.stage} {research.tool_calls} {perf_counter() - started:.3f}s")
        assert research.stage == "completed" and research.tool_calls == 3
        result = (await service.get_outcome(research.run_id, OWNER)).results
        assert result.search and result.page
        assert result.page.result.scope.version.version_id == source.version_id
        if model:
            assert result.answer and result.answer.result.status == "answered"
            (claim,) = result.answer.result.claims
            assert claim.value == "2.50%" and claim.citation.version_id == source.version_id
        else:
            assert result.answer is None and research.limitations == ("model_unavailable",)
        started = perf_counter()
        integrated = await service.start(request, OWNER)
        print(
            f"integrated {integrated.stage} {integrated.tool_calls} {perf_counter() - started:.3f}s"
        )
        assert integrated.stage == "review_required" and integrated.tool_calls == 9
        draft = await service.get_draft(integrated.run_id, REVIEWER)
        assert draft and draft.access == Access.INTERNAL
        assert draft.results.ratios and draft.results.compliance_report
        assert "Private sentinel" not in draft.model_dump_json()
    assert integrated.challenge
    approved = await service.submit_review(
        ReviewSubmission(**integrated.challenge.model_dump(), decision="approve"), REVIEWER
    )
    assert approved.stage == "approved" and approved.tool_calls == 9
