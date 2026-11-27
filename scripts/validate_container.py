"""Build and smoke-test BankIntel in an isolated, disposable Compose project."""

import argparse
import json
import os
import secrets
import subprocess
import time
from http.client import HTTPConnection, HTTPException

RUNTIME_CHECK = """
import importlib.metadata as metadata
import json
import os
from importlib.util import find_spec
from pathlib import Path

assert os.getuid() == os.getgid() == 10001
app = metadata.distribution('bankintel-ai')
assert not json.loads(app.read_text('direct_url.json') or '{}').get('dir_info', {}).get('editable')
assert '/opt/venv/' in str(app.locate_file('bankintel'))
for module in ('pytest', 'pytest_cov', 'httpx', 'httpx2', 'ruff', 'mypy',
               'pip_audit', 'pip', 'hatchling'):
    assert find_spec(module) is None, module
assert not Path('/app/.env').exists()
assert not Path('/app/tests').exists()
assert not Path('/var/run/docker.sock').exists()
print('Runtime package:', app.metadata['Name'], app.version, 'UID:', os.getuid())
"""

CREATE_API_ROLE = r"""
\getenv api_password POSTGRES_API_PASSWORD
CREATE ROLE bankintel_api LOGIN PASSWORD :'api_password';
GRANT CONNECT ON DATABASE bankintel_test TO bankintel_api;
"""


def verify_http(port: str) -> None:
    def get(path: str) -> tuple[int, bytes]:
        connection = HTTPConnection("127.0.0.1", int(port), timeout=4)
        try:
            connection.request("GET", path)
            with connection.getresponse() as response:
                return response.status, response.read()
        finally:
            connection.close()

    deadline = time.monotonic() + 30
    while True:
        try:
            ready = get("/health/ready")
            if ready[0] == 200:
                break
        except (OSError, HTTPException):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("Container did not become ready within 30 seconds")
        time.sleep(0.25)

    live = get("/health/live")
    assert live[0] == 200 and json.loads(live[1])["status"] == "ok"
    assert json.loads(ready[1]) == {"status": "ready", "database": "available"}
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert get(path)[0] == 404, path
    print("Liveness and readiness: HTTP 200. Production docs and OpenAPI: HTTP 404.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="bankintel-ai:validation")
    args = parser.parse_args()
    project = f"bankintel-smoke-{secrets.token_hex(6)}"
    db_password = secrets.token_urlsafe(32)
    env = {
        **os.environ,
        "BANKINTEL_VALIDATION_IMAGE": args.image,
        "BANKINTEL_VALIDATION_DB_PASSWORD": db_password,
        "BANKINTEL_VALIDATION_API_PASSWORD": secrets.token_urlsafe(32),
        "BANKINTEL_DB_PASSWORD": db_password,
    }
    compose = ["docker", "compose", "-p", project, "-f", "compose.validation.yml"]

    def run(*arguments: str, capture: bool = False, sql: str | None = None) -> str:
        result = subprocess.run(
            [*compose, *arguments],
            env=env,
            input=sql,
            text=True,
            stdout=subprocess.PIPE if capture else None,
            timeout=600,
            check=True,
        )
        return (result.stdout or "").strip()

    run("config", "--quiet")
    run("build", "api")
    image = subprocess.check_output(["docker", "image", "inspect", args.image], text=True)
    config = json.loads(image)[0]
    assert config["Config"]["User"] == "10001:10001"
    assert all("PASSWORD=" not in item for item in config["Config"]["Env"])
    print(f"Application image size: {config['Size']} bytes", flush=True)
    try:
        run("up", "-d", "--wait", "--wait-timeout", "60", "db")
        psql = (
            "exec",
            "-T",
            "db",
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "bankintel_ci",
            "-d",
            "bankintel_test",
        )
        run(*psql, sql=CREATE_API_ROLE)
        runtime = ("run", "--rm", "--no-deps")
        run(*runtime, "api", "python", "-c", RUNTIME_CHECK)
        migration = (
            *runtime,
            "-e",
            "BANKINTEL_DB_USER=bankintel_ci",
            "-e",
            "BANKINTEL_DB_PASSWORD",
            "api",
            "python",
            "-m",
            "alembic",
        )
        run(*migration, "upgrade", "head")
        revision = run(*migration, "current", capture=True)
        assert revision == "0002_document_persistence (head)", revision
        print(f"Alembic revision: {revision}", flush=True)
        run("up", "-d", "--no-build", "api")
        binding = run("port", "api", "8000", capture=True)
        host, _, port = binding.rpartition(":")
        assert host == "127.0.0.1", binding
        verify_http(port)
        container = run("ps", "-q", "api", capture=True)
        run("stop", "-t", "15", "api")
        exit_code = subprocess.check_output(
            ["docker", "inspect", "--format", "{{.State.ExitCode}}", container], text=True
        ).strip()
        assert exit_code in {"0", "143"}, exit_code
        assert "Application shutdown complete." in run("logs", "api", capture=True)
        print(f"Graceful shutdown confirmed (exit {exit_code}).", flush=True)
    finally:
        run("down")


if __name__ == "__main__":
    main()
