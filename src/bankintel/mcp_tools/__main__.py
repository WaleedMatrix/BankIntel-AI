"""Run the local stdio process with operator-provided selections."""

import argparse
import asyncio
import logging
import sys
from contextlib import ExitStack
from pathlib import Path

from mcp.server.stdio import stdio_server
from pydantic import ValidationError

from bankintel.core.config import get_settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import ArtifactError, LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.generation.artifacts import Registry
from bankintel.generation.contracts import GenerationError
from bankintel.generation.runtime import open_local
from bankintel.generation.service import GroundedGeneration
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.service import RetrievalService

from .contracts import OperatorProfile
from .server import create_server
from .services import BankingTools


def _bounded_read(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError("operator_file_limit")
    return content


def _trace(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


async def run(profile: OperatorProfile, artifact_root: Path, generation_root: Path | None) -> None:
    settings = get_settings()
    engine = create_database_engine(settings)
    try:
        sessions = create_session_factory(engine)
        catalog = DocumentCatalog(sessions, LocalArtifactStore(artifact_root.resolve()))
        resolver = ScopeResolver(catalog, ExtractionHistory(sessions))
        retrieval = RetrievalService(sessions, resolver)
        with ExitStack() as stack:
            grounded = None
            if generation_root is not None:
                registry = Registry.model_validate_json(
                    _bounded_read(Path("configs/generation-models.json"), 65_536)
                )
                generator = stack.enter_context(
                    open_local(
                        registry.model("qwen"), registry.runtime(), generation_root.resolve()
                    )
                )
                grounded = GroundedGeneration(retrieval, generator)
            server = create_server(
                BankingTools(profile, catalog, resolver, retrieval, grounded), _trace
            )
            async with stdio_server() as (receive, send):
                await server.run(receive, send, server.create_initialization_options())
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the authorized BankIntel MCP stdio server.")
    parser.add_argument("--profile", type=Path, required=True, help="operator-owned selection JSON")
    parser.add_argument(
        "--artifact-root", type=Path, required=True, help="existing local artifact store"
    )
    parser.add_argument("--generation-root", type=Path, help="existing verified Qwen artifact root")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        profile = OperatorProfile.model_validate_json(_bounded_read(args.profile, 2_097_152))
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(run(profile, args.artifact_root, args.generation_root))
    except (OSError, ValidationError, ValueError, GenerationError, ArtifactError):
        _trace('{"event":"startup_failed","code":"operator_configuration_unavailable"}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
