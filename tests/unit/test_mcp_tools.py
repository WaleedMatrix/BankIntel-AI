"""Exercise the actual MCP subprocess with the official stdio client."""

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from coverage import Coverage
from mcp import Client, ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from bankintel.banking.compliance import PolicySelection, obligation_key
from bankintel.documents.manifest import AccessClassification as Access
from bankintel.mcp_tools import server
from bankintel.mcp_tools.contracts import OperatorProfile, SearchInput, ToolOutput
from bankintel.mcp_tools.services import BankingTools
from bankintel.retrieval.search_contracts import TrustedRetrievalScope
from scripts.banking_compliance_corpus import compliance_corpus
from tests.unit.test_banking_intelligence import _financial

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def profile(scope: TrustedRetrievalScope | None = None) -> OperatorProfile:
    case = compliance_corpus()[0]
    assert case.policy is not None
    _, financial = _financial(1)
    return OperatorProfile(
        retrieval=scope
        or TrustedRetrievalScope(
            permitted_access=frozenset({Access.PUBLIC, Access.INTERNAL}), targets=()
        ),
        obligations=(case.regulation,),
        policies=(PolicySelection(requirement=case.policy),),
        financial=financial.selections,
    )


@asynccontextmanager
async def session(
    directory: Path,
    selected: OperatorProfile,
    *,
    artifact_root: Path | None = None,
    env: dict[str, str] | None = None,
    generation_root: Path | None = None,
) -> AsyncIterator[ClientSession]:
    input_path = directory / "profile.json"
    input_path.write_text(selected.model_dump_json(), encoding="utf-8")
    repository = Path(__file__).resolve().parents[2]
    arguments = [
        "-m",
        "bankintel.mcp_tools",
        "--profile",
        str(input_path),
        "--artifact-root",
        str(artifact_root or directory),
    ]
    if generation_root is not None:
        config = directory / "configs"
        config.mkdir()
        (config / "generation-models.json").write_bytes(
            (repository / "configs/generation-models.json").read_bytes()
        )
        arguments.extend(("--generation-root", str(generation_root)))
    active = Coverage.current()
    if active is not None:
        arguments = [
            "-m",
            "coverage",
            "run",
            "--parallel-mode",
            "--data-file",
            str(repository / active.config.data_file),
            "--rcfile",
            str(repository / active.config.config_file),
            *arguments,
        ]
    parameters = StdioServerParameters(
        command=sys.executable,
        args=arguments,
        cwd=directory,
        env={"BANKINTEL_ENVIRONMENT": "test", **(env or {})},
    )
    with (directory / "trace.jsonl").open("w", encoding="utf-8") as trace:
        async with (
            stdio_client(parameters, errlog=trace) as (receive, send),
            ClientSession(receive, send) as client,
        ):
            initialized = await client.initialize()
            assert initialized.server_info.name == "bankintel-ai"
            yield client


async def call(
    client: ClientSession, tool: str, args: dict[str, Any], *, error: str | None = None
) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments=args)
    assert result.structured_content is not None
    if error is not None:
        assert result.is_error and result.structured_content["code"] == error
    else:
        assert not result.is_error, result.content
        assert "result" in result.structured_content
    return result.structured_content


async def test_stdio_discovery_banking_and_safe_failures(tmp_path: Path) -> None:
    selected = profile()
    comparison = {
        "obligation_id": obligation_key(selected.obligations[0]),
        "category": "small_business",
        "as_of": "2026-06-01",
    }
    financial = {"selection_id": selected.financial[0].key, "include_deterioration": True}
    async with session(tmp_path, selected) as client:
        tools = {item.name: item for item in (await client.list_tools()).tools}
        assert set(tools) == {
            "search_evidence",
            "get_document_page",
            "answer_banking_question",
            "compare_policy_requirements",
            "assess_compliance_gaps",
            "calculate_financial_ratios",
            "assess_financial_risk",
            "create_analytical_report",
        }
        for tool in tools.values():
            assert tool.description and tool.output_schema
            assert tool.input_schema["additionalProperties"] is False
            assert tool.annotations is not None and tool.annotations.read_only_hint is True
        compare = await call(
            client,
            "compare_policy_requirements",
            {
                **comparison,
                "policy_id": selected.policies[0].requirement.version.version_id,
            },
        )
        assert compare["result"]["status"] == "aligned"
        gaps = await call(client, "assess_compliance_gaps", comparison)
        assert gaps["result"]["status"] == "aligned"
        ratios = await call(client, "calculate_financial_ratios", financial)
        assert len(ratios["result"]) == 8
        risk = await call(client, "assess_financial_risk", financial)
        assert len(risk["result"]["indicators"]) == 9
        for body in ({"kind": "financial", **financial}, {"kind": "compliance", **comparison}):
            report = await call(client, "create_analytical_report", {"analysis": body})
            assert report["review_required"] and report["result"]["review_required"]
            assert report["result"]["access"] == "internal"
        search = await call(client, "search_evidence", {"query": "synthetic control"})
        assert search["result"]["diagnostics"]["issue"] == "no_eligible_evidence"
        await call(
            client,
            "answer_banking_question",
            {"question": "Cedar rate?"},
            error="model_unavailable",
        )
        denied = await call(
            client,
            "calculate_financial_ratios",
            {
                "selection_id": "f" * 64,
            },
            error="evidence_unavailable",
        )
        invalid = await call(
            client,
            "calculate_financial_ratios",
            {
                **financial,
                "scope": {"input": "MUST-NOT-APPEAR-IN-TRACE"},
            },
            error="invalid_arguments",
        )
        await call(client, "search_evidence", {"query": "a" * 13_000}, error="invalid_arguments")
        await call(
            client,
            "assess_compliance_gaps",
            {
                **comparison,
                "as_of": "2026-99-01",
            },
            error="invalid_arguments",
        )
    trace = (tmp_path / "trace.jsonl").read_text(encoding="utf-8")
    records = {row["execution_id"]: row for row in map(json.loads, trace.splitlines())}
    assert "MUST-NOT-APPEAR-IN-TRACE" not in trace
    for outcome in (denied, invalid, compare, ratios, risk, report):
        assert set(records[outcome["execution_id"]]) == {
            "execution_id",
            "tool",
            "started_at",
            "completed_at",
            "duration_ms",
            "status",
            "failure_code",
            "review_required",
        }
    assert records[report["execution_id"]]["review_required"] is True
    assert records[denied["execution_id"]]["failure_code"] == "evidence_unavailable"


async def test_sdk_deadline_and_output_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(request: SearchInput, _: UUID) -> tuple[SearchInput, bool]:
        await asyncio.sleep(1)
        return request, False

    async def oversized(request: SearchInput, _: UUID) -> tuple[SearchInput, bool]:
        return request, False

    tools = (
        server.bind("slow", "Bounded test call", SearchInput, ToolOutput[SearchInput], slow, 0),
        server.bind(
            "oversized", "Sized test call", SearchInput, ToolOutput[SearchInput], oversized
        ),
    )
    monkeypatch.setattr(server, "bindings", lambda _: tools)
    monkeypatch.setattr(server, "MAX_RESULT_BYTES", 50)
    traces: list[str] = []
    async with Client(server.create_server(cast(BankingTools, object()), traces.append)) as client:
        for name, code in (("slow", "deadline_exceeded"), ("oversized", "output_limit")):
            result = await client.call_tool(name, {"query": "synthetic"})
            assert result.is_error and result.structured_content["code"] == code
    assert [json.loads(trace)["failure_code"] for trace in traces] == [
        "deadline_exceeded",
        "output_limit",
    ]
