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
| Local services and CI | Docker Compose and GitHub Actions in later tasks |

## Development status

Phase 1, Task 002 adds an installable Python package, validated settings, and a FastAPI service with a liveness endpoint. See [ADR 0002](docs/adr/0002-python-packaging-and-api-foundation.md) for the packaging and API decisions.

## Prerequisites

- Git and Python 3.11.
- Windows 11 with PowerShell for the reference development environment.
- VS Code is the reference editor. Use a project-local `.venv` for Python commands.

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

Defaults work for local development. To customize them, copy `.env.example` to the Git-ignored `.env` in the repository root. Operating-system variables with the `BANKINTEL_` prefix take precedence over the file. Use `development`, `test`, `staging`, or `production` for `BANKINTEL_ENVIRONMENT` and `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` for `BANKINTEL_LOG_LEVEL`. Production rejects debug mode. Restart the service after changing startup settings.

```powershell
python -m uvicorn bankintel.main:app --reload
```

- Liveness is available at `http://127.0.0.1:8000/health/live`. It returns HTTP 200 and the service name and installed package version.
- Swagger UI is at `http://127.0.0.1:8000/docs`, ReDoc at `/redoc`, and the OpenAPI schema at `/openapi.json`. These routes are enabled in development and test.

## Engineering checks

```powershell
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m pytest -v
python -m pytest --cov=bankintel --cov-report=term-missing
```

Run `python -m ruff format .` to apply formatting.

## Portfolio demonstration

Use synthetic or suitable public data for all demonstrations. BankIntel AI is intended for education and portfolio review. Its outputs must not be used as financial, legal, or regulatory advice or to make real banking decisions.
