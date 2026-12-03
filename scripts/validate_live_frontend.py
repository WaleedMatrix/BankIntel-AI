"""Run the live browser suite on loopback with disposable PostgreSQL."""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter, sleep
from urllib.error import URLError
from urllib.request import urlopen

from scripts.generation_resources import _peak

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "bankintel_live_validation"
IMAGE = (
    "pgvector/pgvector:0.8.7-pg17-bookworm"
    "@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd"
)


def wait_ready(api: subprocess.Popen[bytes], port: int) -> None:
    for _ in range(50):
        if api.poll() is not None:
            raise RuntimeError("Live API exited before startup")
        try:
            with urlopen(f"http://127.0.0.1:{port}/openapi.json", timeout=1) as response:
                if response.status == 200:
                    return
        except URLError:
            sleep(0.2)
    raise RuntimeError("Live API startup timed out")


def validate(root: Path, screenshots: Path, port: int, channel: str | None) -> None:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None:
        raise RuntimeError("Install the locked frontend dependencies first")
    db_secret = secrets.token_urlsafe(32)
    env = {
        **os.environ,
        "POSTGRES_PASSWORD": db_secret,
        "BANKINTEL_DB_PASSWORD": db_secret,
        "BANKINTEL_DB_HOST": "127.0.0.1",
        "BANKINTEL_DB_USER": DATABASE,
        "BANKINTEL_DB_NAME": DATABASE,
        "BANKINTEL_ENVIRONMENT": "test",
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    for variable in ("BANKINTEL_LIVE_PROFILE", "BANKINTEL_LIVE_ARTIFACTS", "BANKINTEL_LIVE_MODELS"):
        env.pop(variable, None)
    container = subprocess.check_output(
        [
            "docker",
            "run",
            "--detach",
            "--rm",
            "--publish",
            "127.0.0.1::5432",
            "--env",
            "POSTGRES_PASSWORD",
            "--env",
            f"POSTGRES_USER={DATABASE}",
            "--env",
            f"POSTGRES_DB={DATABASE}",
            IMAGE,
        ],
        env=env,
        text=True,
    ).strip()
    try:
        for _ in range(50):
            ready = subprocess.run(
                [
                    "docker",
                    "exec",
                    container,
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    DATABASE,
                    "-d",
                    DATABASE,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if ready.returncode == 0:
                break
            sleep(0.2)
        else:
            raise RuntimeError("Disposable PostgreSQL did not start")
        binding = subprocess.check_output(
            ["docker", "port", container, "5432/tcp"], text=True
        ).strip()
        host, _, db_port = binding.rpartition(":")
        if host != "127.0.0.1":
            raise RuntimeError("Disposable PostgreSQL must use loopback")
        env["BANKINTEL_DB_PORT"] = db_port
        with TemporaryDirectory(prefix="bankintel-602-") as temporary:
            path = Path(temporary)
            profile, artifacts = path / "profile.json", path / "artifacts"
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True
            )
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.prepare_live_workspace",
                    str(artifacts),
                    str(profile),
                ],
                cwd=ROOT,
                env=env,
                check=True,
            )
            env.update(
                {
                    "BANKINTEL_LIVE_PROFILE": str(profile),
                    "BANKINTEL_LIVE_ARTIFACTS": str(artifacts),
                    "BANKINTEL_LIVE_MODELS": str(root),
                    "BANKINTEL_LIVE_API_PORT": str(port),
                    "BANKINTEL_LIVE_ORIGIN": "http://127.0.0.1:3417",
                    "BANKINTEL_TEST_LIVE": "1",
                    "BANKINTEL_LIVE_ANALYST_SECRET": secrets.token_urlsafe(32),
                    "BANKINTEL_LIVE_REVIEWER_SECRET": secrets.token_urlsafe(32),
                    "BANKINTEL_LIVE_SCREENSHOTS": str(screenshots),
                }
            )
            frontend = {
                key: value
                for key, value in os.environ.items()
                if not key.startswith(("BANKINTEL_DB_", "BANKINTEL_LIVE_"))
            }
            frontend.update(
                {
                    "BANKINTEL_LIVE_API_PORT": str(port),
                    "NEXT_TELEMETRY_DISABLED": "1",
                }
            )
            browser = {
                **frontend,
                **{
                    key: env[key]
                    for key in (
                        "BANKINTEL_TEST_LIVE",
                        "BANKINTEL_LIVE_ANALYST_SECRET",
                        "BANKINTEL_LIVE_REVIEWER_SECRET",
                        "BANKINTEL_LIVE_SCREENSHOTS",
                    )
                },
            }
            if channel:
                browser["BANKINTEL_BROWSER"] = channel
            subprocess.run([npm, "run", "build"], cwd=ROOT / "apps/web", env=frontend, check=True)
            pid_file = path / "api.pid"
            api = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "scripts.run_live_api",
                    "--port",
                    str(port),
                    "--pid-file",
                    str(pid_file),
                ],
                cwd=ROOT,
                env=env,
            )
            stop = Event()
            peak = [0]

            def measure() -> None:
                while not stop.wait(0.1):
                    if api.poll() is not None:
                        return
                    try:
                        sample = _peak(int(pid_file.read_text(encoding="ascii")))
                    except (OSError, ValueError):
                        continue
                    peak[0] = max(peak[0], sample or 0)

            monitor = Thread(target=measure, daemon=True)
            monitor.start()
            start = perf_counter()
            try:
                wait_ready(api, port)
                subprocess.run([npm, "test"], cwd=ROOT / "apps/web", env=browser, check=True)
            finally:
                stop.set()
                monitor.join(timeout=3)
                api.terminate()
                try:
                    api.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    api.kill()
                    api.wait(timeout=10)
            print(
                json.dumps(
                    {
                        "live_browser_seconds": round(perf_counter() - start, 2),
                        "sampled_peak_api_rss_bytes": peak[0],
                        "logical_cpu_count": os.cpu_count(),
                        "model_qwen_bytes": sum(
                            path.stat().st_size
                            for path in (root / "qwen").rglob("*")
                            if path.is_file()
                        ),
                        "model_runtime_bytes": sum(
                            path.stat().st_size
                            for path in (root / "runtime").rglob("*")
                            if path.is_file()
                        ),
                    }
                )
            )
    finally:
        subprocess.run(["docker", "stop", container], stdout=subprocess.DEVNULL, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--api-port", type=int, default=48162)
    parser.add_argument("--browser")
    args = parser.parse_args()
    validate(args.model_root.resolve(), args.screenshots.resolve(), args.api_port, args.browser)
