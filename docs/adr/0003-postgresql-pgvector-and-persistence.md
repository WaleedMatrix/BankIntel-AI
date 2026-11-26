# ADR 0003 — PostgreSQL, pgvector, and persistence

**Status:** Accepted

## Context and decision

Use PostgreSQL 17 for transactional persistence and pgvector for vector data and similarity queries. This keeps relational and vector data in one database and gives the modular monolith a single source of transactional consistency. Docker Compose runs the official pgvector image on loopback with a named development volume. The pinned image resolves to PostgreSQL 17.12 and pgvector 0.8.7.

Use SQLAlchemy 2 with async Psycopg 3. FastAPI lifespan owns the engine and disposes it at shutdown. Connections are checked out on demand with pre-ping and configured pool limits. A request-scoped session is closed after use and unfinished transactions roll back. Callers own transaction boundaries and commits. On Windows, async Psycopg runs on the selector event loop.

Readiness executes `SELECT 1` under a bounded probe budget covering pool checkout, connect, and execution. It returns a structured availability response and leaves migration compatibility to deployment checks. Liveness is independent of persistence.

## Migrations and privileges

Run Alembic explicitly using application settings and shared declarative metadata. The initial revision runs `CREATE EXTENSION IF NOT EXISTS vector`. The extension installer needs PostgreSQL superuser privileges when pgvector has yet to be installed in the target database. Operators can provision it in advance and run migrations as a dedicated role with the necessary schema and version-table privileges. The ordinary production application role should have only the privileges needed by the running API. Configuration and connection strings are kept out of Alembic configuration files and normal migration output.

Downgrade removes the revision marker and preserves the extension. The extension can predate BankIntel or be used by other objects in that database. An operator who owns the extension must review dependencies before any separate removal.

## Alternatives and trade-offs

| Alternative | Rationale |
| --- | --- |
| Dedicated vector database | Independent scaling could be useful later. It adds infrastructure and consistency work for data shared with PostgreSQL. |
| Synchronous SQLAlchemy | Simpler event-loop setup. Async SQLAlchemy lets FastAPI await database operations without occupying a worker thread per query. |
| Run schema changes at service startup | Convenient locally. Explicit migrations give operators control over privileges, concurrency, and rollout timing. |

Database operations share PostgreSQL resources with future vector workloads. Each application process owns its own pool, so deployed worker counts affect connection budgets. Local Compose uses development-only initialization credentials. Production injects private credentials and separates application and migration privileges. Docker-dependent tests use their own temporary PostgreSQL container and storage.
