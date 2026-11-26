# BankIntel AI

BankIntel AI is a portfolio project for a production-oriented banking intelligence platform. The goal is to help banking teams find evidence in documents, assess policy and financial risks, and route consequential actions to authorized reviewers.

## Banking use cases

- **Document review** — Extract and summarize information from policies, financial statements, and credit memos with references to the source.
- **Compliance analysis** — Compare internal policies and controls against public regulatory guidance and flag potential gaps for analyst review.
- **Financial risk analysis** — Apply reproducible calculations to synthetic financial statements to assess liquidity, leverage, and exposure.

## Planned capabilities

- Document ingestion, extraction, and search.
- Advanced retrieval-augmented generation (RAG) with permission-aware retrieval, ranking, and source citations.
- Evidence-backed compliance analysis and deterministic financial risk calculations.
- Model Context Protocol (MCP) tools and multi-agent orchestration with bounded permissions.
- Human approval for consequential actions, server-side authorization, and audit trails.
- Evaluation of retrieval quality, answer grounding, and workflow outcomes, with observability across application, model, and tool calls.

## Architecture and stack

The monorepo uses a Python `src/` layout and a modular monolith for the backend. See [ADR 0001](docs/adr/0001-modular-monolith.md) for the rationale and trade-offs.

| Area | Planned stack |
| --- | --- |
| Backend | Python 3.11, FastAPI, Pydantic v2 |
| Persistence and retrieval | PostgreSQL with pgvector, SQLAlchemy 2, Alembic |
| Engineering checks | Ruff, MyPy, Pytest |
| Frontend | Next.js and TypeScript in a later phase |
| Local services and CI | Docker Compose for PostgreSQL, GitHub Actions planned |

## Development status

Phase 1, Task 003 adds PostgreSQL 17 with pgvector, async SQLAlchemy, Alembic, and a database readiness endpoint. See [ADR 0002](docs/adr/0002-python-packaging-and-api-foundation.md) for packaging and API decisions and [ADR 0003](docs/adr/0003-postgresql-pgvector-and-persistence.md) for database decisions.

## Prerequisites

- Git and Python 3.11.
- Windows 11 with PowerShell for the reference development environment.
- VS Code is the reference editor. Use a project-local `.venv` for Python commands.
- Docker Desktop with its Linux engine and the Docker Compose plugin for the local database and database integration tests. Development PostgreSQL uses loopback port 5433.

## Local setup

From the repository root in PowerShell, create `.venv` if needed, then activate it.

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3.11 -m venv .venv }
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install pip==26.0.1
python -m pip install --constraint constraints-windows-py311.txt --build-constraint constraints-windows-py311.txt -e '.[dev]'
python -m pip check
```

The constraints file pins the runtime, development, and isolated Hatchling build dependencies resolved on Windows x64 with CPython 3.11. Use a clean virtual environment to reproduce that dependency set. If script activation is unavailable, use `.\.venv\Scripts\python.exe` in place of `python`.

## Configuration and local server

Operating-system variables with the `BANKINTEL_` prefix take precedence over the optional Git-ignored `.env` in the repository root. Use `development`, `test`, `staging`, or `production` for `BANKINTEL_ENVIRONMENT` and `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` for `BANKINTEL_LOG_LEVEL`. Restart the service after changing startup settings.

Copy the local development example only if `.env` does not exist. For an existing file, add the database settings as needed while preserving its values. The example credential is for the loopback-only development container. In production, inject a private password of at least 16 characters and use a dedicated database role. Production also rejects debug mode.

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up -d --wait db
docker compose ps db
python -m alembic upgrade head
python -m alembic current
```

| Variable suffix after `BANKINTEL_DB_` | Default and purpose |
| --- | --- |
| `HOST`, `PORT` | `127.0.0.1` and `5433` for connections from the host |
| `NAME`, `USER` | `bankintel` for the development database and PostgreSQL initialization role |
| `PASSWORD` | Required by Compose. Application settings have no password by default |
| `CONNECT_TIMEOUT` | `3` seconds for connections and the readiness probe budget |
| `POOL_SIZE`, `MAX_OVERFLOW` | `5` retained and up to `5` additional connections per API process |
| `POOL_TIMEOUT` | `3` seconds to wait for a pooled connection |

The Compose service binds `127.0.0.1:5433` to container port `5432`. Its PostgreSQL 17.12 and pgvector 0.8.7 image is pinned by OCI index digest. `docker compose stop db` stops the service and preserves the `bankintel_postgres_data` volume. PostgreSQL applies Compose initialization credentials when creating the database in an empty volume. To change credentials for an existing volume, change them in PostgreSQL and then update the application settings.

If startup fails, run `docker compose ps db` and inspect recent logs locally with `docker compose logs --tail 30 db`. Use `Get-NetTCPConnection -LocalPort 5433 -State Listen` to identify a port conflict. Leave unrelated containers and the persistent volume in place.

Run migrations explicitly before deploying schema-dependent code. The initial migration requires a PostgreSQL superuser to install pgvector, unless an administrator has provisioned the extension already. A separate migration role needs privileges to manage the Alembic version table. Downgrading to `base` removes the revision marker and preserves the extension.

```powershell
python -m uvicorn bankintel.main:app --loop asyncio:SelectorEventLoop --reload
```

- Liveness is available at `http://127.0.0.1:8000/health/live`. It returns HTTP 200 and the service name and installed package version.
- Readiness is available at `http://127.0.0.1:8000/health/ready`. It runs `SELECT 1` and returns HTTP 200 with `{"status":"ready","database":"available"}` or HTTP 503 with `{"status":"not_ready","database":"unavailable"}`. It checks database connectivity and query execution. Migration compatibility requires a separate check.
- Swagger UI is at `http://127.0.0.1:8000/docs`, ReDoc at `/redoc`, and the OpenAPI schema at `/openapi.json`. These routes are enabled in development and test.

The explicit selector loop keeps Psycopg asynchronous connections compatible with Windows.

## Engineering checks

```powershell
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m pytest -v -m 'not database'
python -m pytest -v -m database --database
python -m pytest --database --cov=bankintel --cov-report=term-missing
```

Run `python -m ruff format .` to apply formatting.

Database tests launch a disposable container from the pinned image with a random loopback port, generated credentials, and temporary in-memory storage. They use their own database and stop that container after the suite. The persistent Compose database is independent of the tests.

Task 004 carries two tooling issues forward. Starlette currently warns that TestClient's HTTPX transport is deprecated. The dependency constraints are scoped to Windows x64 and Python 3.11.

## Portfolio demonstration

Use synthetic or suitable public data for all demonstrations. BankIntel AI is intended for education and portfolio review. Its outputs must not be used as financial, legal, or regulatory advice or to make real banking decisions.
