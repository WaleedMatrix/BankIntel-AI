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

Phase 1, Task 001 establishes the repository layout, engineering standards, and first architecture decision. Application setup, dependency configuration, and runnable features are scheduled for later tasks.

## Prerequisites

- Git and Python 3.11.
- Windows 11 with PowerShell for the reference development environment.
- VS Code is the reference editor. Use a project-local `.venv` for Python commands.

Check the existing workspace tools from PowerShell.

```powershell
git --version
.\.venv\Scripts\python.exe --version
```

## Portfolio demonstration

Use synthetic or suitable public data for all demonstrations. BankIntel AI is intended for education and portfolio review. Its outputs must not be used as financial, legal, or regulatory advice or to make real banking decisions.
