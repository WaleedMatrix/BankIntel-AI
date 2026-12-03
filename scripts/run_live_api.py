"""Launch the single-process live workspace on the loopback interface."""

import argparse
import asyncio
import os
from pathlib import Path

import uvicorn

from bankintel.core.config import get_settings
from bankintel.main import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--pid-file", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    settings = get_settings()
    if settings.live_profile is None:
        parser.error("Set BANKINTEL_LIVE_PROFILE to enable the local live workspace")
    if args.pid_file is not None:
        args.pid_file.write_text(str(os.getpid()), encoding="ascii")
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings),
            host="127.0.0.1",
            port=args.port,
            workers=1,
        )
    )
    # Psycopg async connections require a selector event loop on Windows.
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(server.serve())


if __name__ == "__main__":
    main()
