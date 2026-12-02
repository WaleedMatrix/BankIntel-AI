"""A genuine stdio client workflow backed by disposable PostgreSQL evidence."""

import os
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.core.config import Settings
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import AccessClassification as Access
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
from tests.unit.test_mcp_tools import call, profile, session

pytestmark = [pytest.mark.anyio, pytest.mark.database]
_FIXTURES = (anyio_backend, catalog, migrated_database, root, sessions)


async def test_real_stdio_banking_workflow(
    sessions: async_sessionmaker[AsyncSession],
    catalog: DocumentCatalog,
    migrated_database: Settings,
    root: Path,
    tmp_path: Path,
) -> None:
    history = ExtractionHistory(sessions)
    index = LexicalIndex(sessions, ScopeResolver(catalog, history))
    current = await admitted_run(catalog, history, (phrase("The Cedar reserve floor is 2.50%."),))
    forbidden = await admitted_run(
        catalog,
        history,
        (phrase("Fictional Cedar reserve floor is 99%. Isolation sentinel."),),
        access=Access.INTERNAL,
    )
    generations = []
    for selection in (current, forbidden):
        identity = await index.publish(selection, ChunkingConfiguration(), LexicalConfiguration())
        generations.append(target(selection, lexical=identity))
    selected = profile(
        TrustedRetrievalScope(
            permitted_access=frozenset({Access.PUBLIC, Access.INTERNAL}),
            targets=(generations[0],),
        )
    )
    database = migrated_database
    env = {
        "BANKINTEL_DB_HOST": database.db_host,
        "BANKINTEL_DB_PORT": str(database.db_port),
        "BANKINTEL_DB_NAME": database.db_name,
        "BANKINTEL_DB_USER": database.db_user,
    }
    if database.db_password:
        env["BANKINTEL_DB_PASSWORD"] = database.db_password.get_secret_value()
    local = os.environ.get("TEST_MCP_LOCAL_GENERATION_ROOT")
    async with session(
        tmp_path,
        selected,
        artifact_root=root,
        env=env,
        generation_root=Path(local) if local else None,
    ) as client:
        search = await call(client, "search_evidence", {"query": "Cedar reserve floor"})
        (hit,) = search["result"]["results"]
        scope = hit["evidence"]["scope"]
        assert scope["extraction_run_id"] == str(current.run_id)
        assert "99%" not in str(search)
        exact = {"version_id": current.version_id, "run_id": str(current.run_id), "page_number": 1}
        page = await call(client, "get_document_page", exact)
        assert page["result"]["scope"] == scope
        assert page["result"]["blocks"][0]["block"]["text"].endswith("2.50%.")
        await call(
            client,
            "get_document_page",
            {
                **exact,
                "version_id": forbidden.version_id,
                "run_id": str(forbidden.run_id),
            },
            error="evidence_unavailable",
        )
        await call(
            client,
            "get_document_page",
            {
                **exact,
                "run_id": str(forbidden.run_id),
            },
            error="evidence_unavailable",
        )
        await call(
            client, "get_document_page", {**exact, "page_number": 3}, error="evidence_unavailable"
        )
        analysis = {"selection_id": selected.financial[0].key, "include_deterioration": True}
        ratios = await call(client, "calculate_financial_ratios", analysis)
        risk = await call(client, "assess_financial_risk", analysis)
        report = await call(
            client,
            "create_analytical_report",
            {
                "analysis": {"kind": "financial", **analysis},
            },
        )
        assert ratios["result"] == risk["result"]["calculations"][:8]
        assert report["result"]["calculations"] == risk["result"]["calculations"]
        assert report["result"]["review_required"]
        if local:
            answer = await call(
                client, "answer_banking_question", {"question": "What is the Cedar reserve floor?"}
            )
            result = answer["result"]
            if result["status"] == "answered":
                assert len(result["claims"]) == 1
                assert result["claims"][0]["value"] == "2.50%"
                assert result["claims"][0]["citation"]["version_id"] == current.version_id
            else:
                assert not result["claims"] and result["reason"]
            print(f"Verified model MCP outcome: {result['status']} {result['reason']}")
