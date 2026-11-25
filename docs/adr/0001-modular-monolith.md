# ADR 0001 — Modular monolith

**Status:** Accepted

## Context

BankIntel AI will combine document intelligence, retrieval, compliance, financial risk analysis, and approval workflows. These capabilities have distinct rules but will share data and often participate in the same workflow. The initial project needs explicit ownership and testable boundaries while keeping local development and operations manageable.

## Decision

Build the backend as a modular monolith in one Python package under `src/bankintel/`, with a single deployable backend. Introduce modules as their capabilities are implemented. Keep domain rules in their owning module and have other modules interact through explicit interfaces.

Use FastAPI for HTTP, Pydantic v2 for boundary schemas, and PostgreSQL with pgvector for relational data and vector search. Use SQLAlchemy 2 for persistence and Alembic for schema migrations. Keep ownership of tables and writes explicit even when modules share a database. Enforce authorization and approval rules in the backend and keep financial calculations deterministic and independently testable.

The monorepo can host a later Next.js and TypeScript frontend that communicates with the backend over its API.

## Alternatives considered

| Alternative | Rationale |
| --- | --- |
| Microservices from the start | Independent deployment and scaling could help once workloads diverge. Early adoption would add network failure modes, service authentication, distributed tracing, and cross-service consistency work. |
| Single backend with loosely organized features | A flat structure would be quick to start. As capabilities grow, shared internals could obscure data ownership, authorization, and the dependencies between workflows. |

## Benefits

- One backend deployment simplifies local integration, troubleshooting, and release coordination.
- In-process calls and shared database transactions simplify workflows that require consistent updates.
- Explicit module ownership supports focused tests and creates seams for later extraction.

## Trade-offs

- Modules share deployment and process resources, so resource-intensive ingestion or retrieval can affect other workloads.
- Shared persistence can create coupling unless modules respect table ownership and use explicit interfaces.
- A backend failure or release can affect multiple capabilities. Revisit the decision if operational measurements show a need for independent scaling or stronger failure isolation.
