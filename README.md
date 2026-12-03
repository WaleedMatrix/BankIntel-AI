# BankIntel AI

[![CI](https://github.com/WaleedMatrix/BankIntel-AI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/WaleedMatrix/BankIntel-AI/actions/workflows/ci.yml)

BankIntel AI is a portfolio project for a production-oriented banking intelligence platform. The goal is to help banking teams find evidence in documents, assess policy and financial risks, and route consequential actions to authorized reviewers.

## Planned banking use cases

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

| Area | Stack |
| --- | --- |
| Backend | Python 3.11, FastAPI, Pydantic v2 |
| Persistence and retrieval | PostgreSQL with pgvector, SQLAlchemy 2, Alembic |
| Engineering checks | Ruff, MyPy, Pytest |
| Frontend | Next.js and TypeScript in a later phase |
| Local services and CI | Docker Compose, Docker, GitHub Actions |

## Development status

Version 0.1.0 is a Phase 1 engineering foundation for portfolio use. The implemented scope covers the FastAPI factory and health API, validated settings, async PostgreSQL persistence, the pgvector migration, cross-platform tooling, and a non-root Linux image with GitHub Actions validation. The banking workflows above are planned.

- [System overview](docs/architecture/01-system-overview.md) and [target architecture](docs/architecture/02-target-architecture.md)
- [Security threat model](docs/architecture/03-security-and-threat-model.md) and [data governance](docs/architecture/04-data-governance.md)
- [Engineering roadmap](docs/roadmap.md), [local development runbook](docs/runbooks/local-development.md), and [technical debt](docs/technical-debt.md)
- Phase 2 adds [offline manifest validation](docs/architecture/05-document-ingestion-contracts.md) and [native PDF extraction](docs/architecture/06-pdf-extraction-pipeline.md), including physical page evidence, ruled tables, and OCR routing. See the [synthetic evaluation](reports/native-pdf-extraction-evaluation.md). The [offline OCR pipeline](docs/architecture/07-ocr-and-mixed-page-pipeline.md) recognizes selected English scans. See the [OCR evaluation](reports/ocr-extraction-evaluation.md). Task 204 adds [internal versioned persistence](docs/architecture/08-document-persistence.md) and [validation evidence](reports/document-persistence-validation.md).
- Task 205 adds an internal PostgreSQL queue and a separate worker for [durable asynchronous document ingestion](docs/architecture/09-ingestion-worker-and-job-lifecycle.md). See the [ingestion benchmark and validation](reports/ingestion-orchestration-validation.md).
- Task 206 consolidates the [Phase 2 evaluation](reports/phase-02-document-intelligence-validation.md), [public corpus findings](reports/real-world-document-evaluation.md), and [document intelligence interfaces](docs/architecture/10-document-intelligence-overview.md). Local synthetic and reliability gates passed. Broader acceptance remains conditional on the quality and operational gates in the report.
- Task 207 adds trusted table expectations, separates fixed OCR budgets from temporary contention, and defines internal evidence eligibility. See the [hardening evaluation and controlled acceptance recommendation](reports/document-intelligence-hardening-validation.md).
- Task 301 prepares eligible sealed runs and produces deterministic chunks with exact span and table provenance. Use the [evidence preparation interfaces](docs/architecture/11-evidence-preparation-and-chunking.md) and run the [offline strategy comparison](reports/chunking-strategy-evaluation.md) with `python -m scripts.evaluate_chunks`.
- Task 302 compares three pinned CPU embedding models and publishes immutable pgvector generations for selected evidence. The [embedding architecture](docs/architecture/12-embedding-generation-and-indexing.md) and [benchmark report](reports/embedding-model-evaluation.md) describe model setup, bounded representations and exact validation.
- Task 303 adds separate internal PostgreSQL lexical and E5 semantic searches with explicit evidence scope and original source references. See the [retrieval architecture](docs/architecture/13-retrieval-services.md) and [benchmark](reports/retrieval-baseline-evaluation.md).
- Task 304 combines the two governed rankings with reciprocal rank fusion. See the [hybrid retrieval architecture](docs/architecture/14-hybrid-retrieval.md) and [fusion evaluation](reports/hybrid-retrieval-evaluation.md).
- Task 305 evaluates optional offline cross-encoder reranking of authorized parent evidence. See the [reranking architecture](docs/architecture/15-reranking-and-query-understanding.md) and [evaluation](reports/neural-reranking-evaluation.md).
- Task 306 adds controlled internal generation of verified literal evidence claims. See the [generation architecture](docs/architecture/16-rag-generation-and-citations.md) and [evaluation](reports/grounded-generation-evaluation.md).
- Task 306B measures where grounded generation loses answers and adds optional requested-field packing and a reviewed synthetic-only model comparison. [Diagnostics](reports/generation-quality-diagnostics.md) · [Evaluation runbook](docs/runbooks/stronger-model-evaluation.md)
- Task 306C measures original and requested-field packing across the development corpus and freezes the pair for a separately approved Qwen 7B evaluation. [Stronger-model comparison](reports/stronger-model-comparison.md)
- Task 307 evaluates the frozen CPU configuration on a fresh 200-case synthetic holdout. The [evaluation report](reports/final-rag-evaluation.md) separates parser-supported requests from broader questions. Release criteria and the next-phase interface handoff are in the [Phase 3 validation report](reports/phase-03-rag-validation.md).
- Task 308 adds [bounded query plans and financial table evidence](docs/architecture/18-query-planning-and-financial-evidence.md). The [development and regression report](reports/query-understanding-and-financial-evidence-evaluation.md) tracks coverage, the OCR scope correction and remaining review cases.
- Task 309 records the [fresh Phase 3 evaluation](reports/phase-03-independent-reevaluation.md), its [predeclared capability boundary](docs/architecture/19-phase-03-capability-boundary.md), and the [formal acceptance decision](reports/phase-03-acceptance-decision.md).
- Task 401 establishes the [banking domain contracts](docs/architecture/20-banking-domain-foundation.md) and [governed synthetic validation corpus](reports/banking-domain-data-validation.md) for future deterministic financial analysis.
- Tasks 401B through 401C-R add approval-gated source intake and bounded SBP PDF extraction. The selected originals require further review before financial calculation. [Corpus report](reports/sbp-corpus-integration.md) · [Real evidence handoff](reports/sbp-401c-financial-inputs.md)
- Task 402 adds eight versioned deterministic financial ratios using compatible governed statement evidence. [Calculation architecture](docs/architecture/22-financial-calculation-engine.md) · [Synthetic evaluation](reports/financial-calculation-evaluation.md)
- Task 403 extracts narrowly supported regulatory obligation candidates from verified provision text and preserves unresolved material for review. [Obligation architecture](docs/architecture/23-regulatory-obligation-engine.md) · [Evaluation](reports/regulatory-obligation-extraction-evaluation.md)
- Task 404 adds internal written-policy comparisons, synthetic financial risk indicators, and immutable analyst reports. [Banking intelligence services](docs/architecture/24-banking-intelligence-services.md) · [Phase 4 validation](reports/phase-04-banking-intelligence-validation.md)
- Task 501 exposes eight read-only banking tools to a trusted local MCP client over stdio. [Local launch](docs/runbooks/mcp-local-development.md) · [MCP architecture](docs/architecture/25-mcp-server.md) · [Integration validation](reports/mcp-integration-validation.md)
- Task 502 coordinates the MCP tools through bounded LangGraph workflows with explicit human review. [Workflow architecture](docs/architecture/26-multi-agent-orchestration.md) · [Local demonstrations](docs/runbooks/agent-workflow-development.md)
- Task 601 adds six local analyst views for recorded, governed synthetic analysis. [Frontend architecture](docs/architecture/27-enterprise-frontend.md) · [Browser validation and screenshots](reports/frontend-validation.md)
- Task 602 connects those views to scoped live evidence, calculations, MCP workflows and authorized review. [Local launch](docs/runbooks/local-full-stack-development.md) · [Full-stack validation](reports/full-stack-integration-validation.md)

### Launch the recorded workstation

Use Node.js 20.9 or newer and open `http://127.0.0.1:3000` after starting the app.

```bash
cd apps/web
npm ci
npm run dev -- --hostname 127.0.0.1
```

Start Analysis opens the recorded Copilot. Agent Operations contains the MCP trace and demo review checkpoint. The frontend uses packaged demonstration data, so this launch requires only Node.js and the frontend dependencies.

The [seven-phase portfolio roadmap](docs/roadmap.md) places tool integration and bounded orchestration in Phase 5, assurance and observability in Phase 6, and the analyst interface and portfolio release in Phase 7.
- [Foundation validation report](reports/phase-01-foundation-validation.md) and [changelog](CHANGELOG.md)

## Prerequisites

- Git and Python 3.11.
- Windows 11 x64 with PowerShell or glibc-based Linux x64 with Bash.
- VS Code is the reference editor. Use a project-local `.venv` for Python commands.
- Docker with a Linux engine and the Docker Compose plugin for database tests and image validation. Development PostgreSQL uses loopback port 5433.

## Local setup

Clone with the repository's GitHub Clone URL and enter the checkout.

```text
git clone <repository-clone-url> BankIntel-AI
cd BankIntel-AI
```

On Windows, create and activate a project virtual environment.

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3.11 -m venv .venv }
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install pip==26.3
python -m pip install --constraint constraints-windows-py311.txt --build-constraint constraints-windows-py311.txt -e '.[dev]'
python -m pip check
```

On Linux, use the Linux pins.

```bash
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install pip==26.3
python -m pip install --constraint constraints-linux-py311.txt --build-constraint constraints-linux-py311.txt -e '.[dev]'
python -m pip check
```

Use a clean environment for reproducible version sets. If Windows activation is unavailable, invoke `.\.venv\Scripts\python.exe` directly. The constraints pin direct, transitive, and isolated Hatchling build dependencies. They omit artifact hashes. Binary artifacts and platform libraries depend on the interpreter and environment.

To update the pins, resolve in a fresh environment on each target. Keep compatible pins and update or remove affected entries before resolving. Save the versions in the pip JSON report, excluding the local project, and keep the pip bootstrap version aligned with the pins.

```bash
python -m pip install --dry-run --ignore-installed --report resolve.json -c constraints-linux-py311.txt -e '.[dev]' 'hatchling>=1.27,<2' editables
```

After updating the pins, reinstall with both `--constraint` and `--build-constraint` and run quality checks, tests, and audits on each target.

## Configuration and local server

Operating-system variables with the `BANKINTEL_` prefix take precedence over the optional Git-ignored `.env` in the repository root. Use `development`, `test`, `staging`, or `production` for `BANKINTEL_ENVIRONMENT` and `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` for `BANKINTEL_LOG_LEVEL`. Restart the service after changing startup settings.

On a fresh clone, create `.env` before starting Compose or running Alembic. Compose requires `BANKINTEL_DB_PASSWORD`. A missing file or password leaves the backend without database credentials, so readiness can return 503. Preserve existing values and edit only the needed settings. The example credential is for the loopback-only development container. In production, inject a private password of at least 16 characters and use a dedicated database role. Production also rejects debug mode.

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

On Linux, use `[ -e .env ] || cp .env.example .env`. Edit the local database credentials as needed and then run these commands on either platform.

```bash
docker compose config --quiet
docker compose up -d --wait db
docker compose ps db
python -m alembic upgrade head
python -m alembic current
```

The expected revision is `0005_lexical_retrieval (head)`.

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

Run migrations explicitly before deploying schema-dependent code. The initial migration requires a PostgreSQL superuser to install pgvector, unless an administrator has provisioned the extension already. A separate migration role needs schema DDL and privileges to manage the Alembic version table. Downgrading below `0003_durable_ingestion` destroys queue and attempt history. Downgrading below `0002_document_persistence` also destroys persisted document and extraction data and leaves private artifacts in place. The vector extension is preserved.

On Windows, start Uvicorn from the repository root with a selector event loop.

```powershell
python -m uvicorn bankintel.main:app --loop asyncio:SelectorEventLoop
```

On Linux, use Uvicorn's standard loop selection.

```bash
python -m uvicorn bankintel.main:app --reload
```

- Liveness is available at `http://127.0.0.1:8000/health/live`. It returns HTTP 200 and the service name and installed package version.
- Readiness is available at `http://127.0.0.1:8000/health/ready`. It runs `SELECT 1` and returns HTTP 200 with `{"status":"ready","database":"available"}` or HTTP 503 with `{"status":"not_ready","database":"unavailable"}`. It checks database connectivity and query execution. Migration compatibility requires a separate check.
- Swagger UI is at `http://127.0.0.1:8000/docs`, ReDoc at `/redoc`, and the OpenAPI schema at `/openapi.json`. These routes are enabled in development and test.

Psycopg async requires a selector loop on Windows. The CLI option selects it for the server process and reload workers. Application imports leave the process-wide event-loop policy alone.

## Engineering checks

```powershell
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 --cov-report=term-missing
python -m pytest -v -m database --database --require-database
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
```

Run `python -m ruff format .` to apply formatting.

Database tests launch a disposable container from the pinned image with a random loopback port, generated credentials, and temporary in-memory storage. They use their own database and stop that container after the suite. The persistent Compose database is independent of the tests.

Starlette TestClient uses the pinned HTTPX2 transport. The former HTTPX fallback emitted a deprecation warning.

## Application container

Build the Linux x64 runtime image and run its smoke check.

```bash
docker build --platform linux/amd64 -t bankintel-ai:validation .
python scripts/validate_container.py
```

The smoke check uses a unique Compose project, temporary PostgreSQL storage, and generated migration and application passwords. It verifies the installed package and runtime user, runs migrations explicitly, checks the health endpoints and production documentation restrictions, and stops the API gracefully before cleanup.

To keep a local application container running, start the development Compose service first and use its `.env` settings. The application reaches PostgreSQL at `db:5432` on the Compose network.

```bash
docker run --rm --network bankintel_default --env-file .env -e BANKINTEL_DB_HOST=db -e BANKINTEL_DB_PORT=5432 bankintel-ai:validation python -m alembic upgrade head
docker run --rm --network bankintel_default --env-file .env -e BANKINTEL_DB_HOST=db -e BANKINTEL_DB_PORT=5432 -p 127.0.0.1:8000:8000 bankintel-ai:validation
```

Use separate runtime and migration roles in production. Alembic and the migrations are included in the runtime image for explicit execution.

## CI and dependency auditing

CI runs on pushes to `main`, pull requests targeting `main`, and manual dispatch. It runs quality and dependency audits on Linux, unit and API tests on Windows and Linux with a 90% coverage threshold, the full suite with a 90% all-source gate on Linux and disposable PostgreSQL, and a production-mode container smoke test with mandatory offline OCR. The database round trips require a configured local Tesseract and English data. Test jobs upload JUnit and coverage reports. The quality job uploads audit reports.

Use the matching constraints file for your platform.

```bash
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
```

The audit checks published Python package advisories for the versions selected by pip. It requires network access. OS packages, bundled native libraries, and unpublished vulnerabilities fall outside that scope.

Hosted CI evidence for the Task 004 commit is recorded in the [foundation validation report](reports/phase-01-foundation-validation.md). The private remote requires repository access to view run evidence.

## Known limitations

The pins and runtime image target CPython 3.11 on Windows x64 or glibc-based Linux x64 as applicable. They omit artifact hashes. PostgreSQL readiness checks connectivity and query execution, while Alembic verifies migration state separately. GitHub reports that the default branch is unprotected. See the [technical debt register](docs/technical-debt.md) for the enforcement gap.

## Portfolio demonstration

Use synthetic or suitable public data for all demonstrations. BankIntel AI is intended for education and portfolio review. Its outputs must not be used as financial, legal, or regulatory advice or to make real banking decisions.
