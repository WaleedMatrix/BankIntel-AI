# ADR 0004 — Continuous integration and containerization

**Status:** Accepted

## Decision

Use GitHub Actions for quality and dependency audits, Windows and Linux unit/API tests, Linux PostgreSQL integration, and a production-mode container smoke test. Run for changes targeting or landing on `main` and allow manual dispatch. Pin actions by commit SHA, grant repository contents read access, and cancel redundant runs for the same ref.

Keep pip and Hatchling. Resolve and pin versions separately on Windows x64 and glibc Linux x64 with CPython 3.11. Include isolated build dependencies and pass the platform pins to both pip resolution paths. The pins reproduce package versions and omit artifact hashes.

Build a regular wheel on a digest-pinned Python slim base and install it with runtime dependencies into a virtual environment without pip. The final image runs as UID/GID 10001, includes Alembic files, and uses exec-form Uvicorn startup for signal handling. Migrations run separately. The smoke check uses a dedicated unprivileged application role and a separate migration role.

Unit and API tests run without PostgreSQL and must reach 90% coverage. PostgreSQL tests use a disposable pinned pgvector instance and fail in CI if required tests skip. The image smoke check uses a unique Compose project, temporary storage, generated credentials, and a loopback-only API endpoint.

On Windows, Uvicorn selects a selector event loop for Psycopg async. Starlette TestClient uses HTTPX2. Audit resolved Python runtime and development packages separately using pip-audit. Scan OS packages and bundled native libraries separately.

## Alternatives and trade-offs

| Alternative | Rationale |
| --- | --- |
| Cross-platform lock manager | Could simplify adding more platforms. Two pip constraints files fit the current workflow and make platform differences explicit. |
| Host or shared CI PostgreSQL | Lower startup cost. Disposable infrastructure keeps test state separate and protects the development database. |
| Editable runtime installation | Faster to edit locally. A regular wheel verifies how application code is packaged for deployment. |
| One CI job | Fewer job setup steps. Separate jobs isolate failures and support platform-specific checks. |

The separate pins need synchronized maintenance. PostgreSQL and container jobs require a Docker engine, and audits require network access. Reviewed updates also need to track the Python and pgvector base image digests.

## Repository rules

After the first hosted run, configure a `main` ruleset requiring a reviewed pull request and the quality, both platform test, PostgreSQL, and application container checks. Confirm their check names in the hosted run before enforcing the rules.
