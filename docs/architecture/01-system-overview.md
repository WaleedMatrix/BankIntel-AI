# System overview

BankIntel AI is a portfolio foundation for evidence-based banking intelligence. Policy and regulatory evidence is dispersed across long, changing documents, and manual analysis makes it difficult to reproduce findings and verify the source applicable to a given date. The intended users are compliance analysts, credit and risk analysts, internal auditors, and authorized reviewers. The project is for demonstration with synthetic and suitable public data.

## Implemented foundation

Python 3.11 packages a single FastAPI backend, version 0.1.0. It exposes liveness and database readiness and includes validated startup settings, async SQLAlchemy 2 and Psycopg 3 persistence, and explicit Alembic migration tooling. PostgreSQL 17.12 with pgvector 0.8.7 provides storage infrastructure. The initial revision enables the extension. There are no domain tables or business endpoints.

```mermaid
flowchart LR
    Probe["Developer or local HTTP probe"] -->|"HTTP health endpoints"| API["BankIntel FastAPI backend"]
    API -->|"Readiness SELECT 1"| DB[("PostgreSQL with pgvector")]
    Operator["Developer or migration operator"] -->|"Explicit Alembic command"| DB
```

## Application components

```mermaid
flowchart LR
    Server["Uvicorn ASGI server"] --> Factory["main.create_app / app"]
    Factory --> Config["core.config Settings"]
    Factory --> Router["api.router"]
    Router --> Health["api.routes.health"]
    Health --> Schemas["api.schemas.health"]
    Factory --> Engine["database.engine"]
    Factory --> Sessions["database.session"]
    Health -->|"Readiness uses the engine"| Engine
    Sessions --> Engine
    Engine --> DB[("PostgreSQL")]
    Migration["Alembic env and revision"] --> Config
    Migration --> Base["database.base metadata"]
    Migration --> DB
```

The module-level ASGI app uses the factory's default cached configuration. Tests can inject a frozen Settings instance. Application construction resolves the `BANKINTEL_` environment with OS variables taking precedence over the optional root `.env`. Restart the process after configuration changes. Production settings reject debug, common development role names, and missing or short passwords. Swagger, ReDoc, and OpenAPI routes are enabled in development and test.

The lifespan creates one lazy engine and session factory per application instance and disposes the engine on shutdown. Default pooling retains five connections with up to five overflow connections per process. Checkout uses pre-ping. Requests using the available session dependency get a session whose caller owns commit and transaction scope. Closing the session releases resources and rolls back unfinished work. Both shipped health routes bypass the session dependency.

```mermaid
sequenceDiagram
    participant C as HTTP client
    participant A as FastAPI routes
    participant E as Async engine pool
    participant P as PostgreSQL
    C->>A: GET health endpoint
    alt Current liveness
        A-->>C: 200 with service and version
    else Current readiness
        A->>E: Acquire connection within probe timeout
        E->>P: SELECT 1
        P-->>E: Result or failure
        E-->>A: Exit connection context
        A-->>C: 200 ready or sanitized 503
    end
    Note over A,E: No shipped route uses the session dependency
    opt Session lifecycle exercised by the integration tests
        A->>E: Open session with get_session
        Note over A,E: Caller owns commit and transaction scope
        A->>E: Close session and release any checked-out connection
    end
```

## Deployment and engineering

```mermaid
flowchart TB
    subgraph Development["Default local development"]
        Client["Host HTTP client"] -->|"Loopback 8000"| API["Host Uvicorn"]
        API -->|"Loopback 5433 to container 5432"| DB["Compose db container"]
        Alembic["Host Alembic CLI"] --> DB
        DB --> Volume[("Named development volume")]
    end
    subgraph Validation["Disposable container validation"]
        Smoke["Host smoke script"] -->|"Random loopback port"| Runtime["Linux API image, UID and GID 10001"]
        Runtime -->|"Compose db:5432, application role"| TestDB["Disposable PostgreSQL"]
        Job["One-off Alembic container"] -->|"Migration role"| TestDB
        TestDB --> Temp[("Temporary in-memory storage")]
    end
```

The runtime image packages the wheel and Alembic files. The supported local alternative connects the application image to `bankintel_default` and uses `db:5432`. Explicit online Alembic commands open a separate async engine with NullPool and run migrations in a transaction. The selector loop supports Windows. Offline SQL generation uses the PostgreSQL dialect. Downgrade to base clears the revision marker and preserves the possibly shared extension. Readiness confirms connectivity and query execution. Verify deployed revisions separately.

Platform constraints pin Windows and Linux dependencies and isolated builds. Ruff, MyPy, Pytest, branch-enabled coverage, pip-audit, Docker and GitHub Actions support validation. Hosted jobs run platform unit/API suites, Linux PostgreSQL integration, audits, and a container smoke check. See the [validation report](../../reports/phase-01-foundation-validation.md) and [runbook](../runbooks/local-development.md).

## Planned capabilities

Document processing, permission-aware retrieval, cited answers, compliance and financial risk analysis, MCP tools, orchestrated approvals, evaluation, monitoring, and an enterprise frontend are planned. The [target architecture](02-target-architecture.md) describes ownership and dependencies.
