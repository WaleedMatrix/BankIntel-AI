"""Connect to the pinned local Task 501 executable."""

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def local_mcp(
    profile: Path,
    artifacts: Path,
    *,
    generation_root: Path | None = None,
    checkout: Path | None = None,
    environment: dict[str, str] | None = None,
) -> AsyncIterator[ClientSession]:
    """Paths and environment are trusted host configuration for a fixed executable."""
    args = [
        "-m",
        "bankintel.mcp_tools",
        "--profile",
        str(profile.resolve()),
        "--artifact-root",
        str(artifacts.resolve()),
    ]
    if generation_root is not None:
        args.extend(("--generation-root", str(generation_root.resolve())))
    params = StdioServerParameters(command=sys.executable, args=args, cwd=checkout, env=environment)
    async with (
        stdio_client(params) as (receive, send),
        ClientSession(receive, send) as session,
    ):
        await session.initialize()
        yield session
