# ADR 0002 — Python packaging and API foundation

**Status:** Accepted

## Context

The modular monolith needs an installable Python backend, predictable local tooling, and a health endpoint that reports process liveness. Tests need to run with controlled settings on the reference Windows and Python 3.11 environment.

## Decision

- Declare package metadata and dependencies in `pyproject.toml`. Use Hatchling to build the `src/bankintel` package and pip to install it in editable mode with the `dev` extra. Read the service version from installed package metadata.
- Maintain fully pinned constraints for Windows x64 and Python 3.11. Pass the file to pip for both normal dependency resolution and isolated builds. Update it by resolving `.[dev]` and the Hatchling build requirements under the reference environment and rerunning the engineering checks.
- Build FastAPI instances with `create_app(settings)` and expose a module-level instance for ASGI servers. Register liveness through the central router. Keep the health response independent of external services.
- Use Pydantic Settings with a `BANKINTEL_` prefix and an optional local `.env`. Operating-system variables override the file. The default settings accessor caches validated settings, and callers can inject a settings instance into the factory. Enable documentation and schema routes in development and test.

## Alternatives considered

| Alternative | Rationale |
| --- | --- |
| Use dependency ranges alone | There would be fewer pins to maintain. Fresh installations could resolve different transitive versions. |
| Adopt a separate lockfile manager | A dedicated tool could manage multiple platform resolutions. Pip constraints cover the current reference environment with the existing installer. |
| Define routes on a single global application | Startup would be straightforward, but tests would need to mutate global application state to exercise different settings. |
| Read raw environment variables in route handlers | Values could change per request, and invalid settings would surface during traffic instead of at startup. |

## Trade-offs

Pins require deliberate updates and need verification on each newly supported platform. They capture the resolved versions without artifact hashes. Editable installs reflect source changes immediately, while package metadata and dependency changes require reinstalling. Startup settings stay fixed for the life of the server process, so changes take effect after a restart.
