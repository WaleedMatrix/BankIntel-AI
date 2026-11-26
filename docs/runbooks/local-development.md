# Local development runbook

Run commands from the repository root. Use CPython 3.11 x64, PowerShell on Windows or Bash on glibc Linux, and Docker with a Linux engine and the Compose plugin. See the [validation report](../../reports/phase-01-foundation-validation.md) for executed checks. Setup commands preserve an existing environment.

## Install

Windows PowerShell:

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3.11 -m venv .venv }
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install pip==26.3
python -m pip install -c constraints-windows-py311.txt --build-constraint constraints-windows-py311.txt -e '.[dev]'
python -m pip check
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

Linux Bash:

```bash
[ -x .venv/bin/python ] || python3.11 -m venv .venv
. .venv/bin/activate
python --version
python -m pip install pip==26.3
python -m pip install -c constraints-linux-py311.txt --build-constraint constraints-linux-py311.txt -e '.[dev]'
python -m pip check
(umask 077; [ -e .env ] || cp .env.example .env)
```

If PowerShell activation is blocked, use `.\.venv\Scripts\python.exe` in place of `python`. Set a private local password in the ignored `.env` before initializing a new database. For an existing database, use the existing PostgreSQL role credentials. Keep the file private and avoid printing resolved Compose environment values. OS variables can override the file.

## Start PostgreSQL and migrate

```bash
docker info --format '{{.OSType}}'
docker compose version
docker compose config --quiet
docker compose up -d --wait db
docker compose ps db
docker compose exec -T db pg_isready -h 127.0.0.1
python -m alembic heads
python -m alembic upgrade head
python -m alembic current
```

Expect a healthy service and `0001_enable_vector (head)` in both revision commands. `pg_isready` checks server availability. Alembic and API readiness check the application's actual connection. Host connections default to `127.0.0.1:5433`. Use an authorized extension installer on first migration and separate runtime and migration accounts for production-like environments.

## Start the API and check health

Run the Windows command in a dedicated terminal. Psycopg async needs the selector loop on Windows.

```powershell
python -m uvicorn bankintel.main:app --loop asyncio:SelectorEventLoop
```

Linux:

```bash
python -m uvicorn bankintel.main:app --reload
```

From another terminal:

```bash
curl -i http://127.0.0.1:8000/health/live
curl -i http://127.0.0.1:8000/health/ready
```

Use `curl.exe` on Windows PowerShell. Liveness returns 200 even when the database is down. Readiness returns 200 when `SELECT 1` succeeds or 503 on database error or timeout. Check migration compatibility separately with Alembic. Stop Uvicorn with Ctrl+C and stop PostgreSQL with `docker compose stop db` when finished. The named volume persists across restarts.

## Test, audit and smoke-check

```bash
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest tests/unit
python -m pytest -m 'not database' --cov=bankintel --cov-fail-under=90 --cov-report=term-missing
python -m pytest -v -m database --database --require-database -rs
python -m pytest --database --require-database --cov=bankintel --cov-report=term-missing -rs
docker build --platform linux/amd64 -t bankintel-ai:validation .
python -u scripts/validate_container.py
```

The PostgreSQL test fixture starts a separate temporary database on a random loopback port. The smoke script builds the image, starts an independent Compose project, validates the runtime package and user, applies migrations, checks health and documentation restrictions, then checks graceful shutdown and cleans up that project.

Use the matching constraints file for audits. These commands need Python registry and advisory service access.

```bash
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
```

```powershell
python scripts/audit_dependencies.py constraints-windows-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
```

## Troubleshooting

| Symptom | Diagnostic and recovery |
| --- | --- |
| Compose reports missing `BANKINTEL_DB_PASSWORD` | Confirm the root `.env` exists and contains the key or inject the variable privately. Use `docker compose config --quiet` to validate. |
| PostgreSQL authentication fails | Check host, port, database, role, and OS variable overrides without printing secrets. Try `python -m alembic current` after correction. |
| Volume initialized using different credentials | PostgreSQL applies its initialization variables only to empty storage. Use an authorized database session to rotate the existing role credential, then update local settings and restart the app. Preserve the volume. |
| Port 5433 or 8000 is in use | Identify the listener with `Get-NetTCPConnection -LocalPort 5433,8000 -State Listen` on Windows or `ss -ltn` on Linux. Pick an unused API port with Uvicorn `--port`. For PostgreSQL, align the Compose loopback mapping and `BANKINTEL_DB_PORT` if a local override is needed. |
| Docker daemon unavailable | Start Docker Desktop or the Linux service. Verify `docker info --format '{{.OSType}}'` returns `linux` and inspect `docker context show`. |
| Windows async Psycopg rejects the event loop | Launch Uvicorn with the selector command above. Alembic already selects that loop. |
| Alembic fails | Compare `heads` and `current`, verify the database and migration role, and inspect the failing revision locally. For initial extension creation, use an authorized installer or have an administrator provision pgvector. Preserve data and avoid stamping past an unapplied migration. |
| Required database tests report skips | Run the marked tests with `--database --require-database -rs`. Verify the Linux engine and pinned image. Diagnose the reported skip reason before treating the run as valid. |
| Pinned installation fails | Verify Python 3.11 x64 and pip 26.3, correct platform pins, package registry connectivity, and compatible wheels. Retry in a fresh project venv and retain both constraints flags. |
