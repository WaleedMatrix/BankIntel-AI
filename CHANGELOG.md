# Changelog

## 1.0.0 release candidate

- Add the standalone recorded-only static build with a fail-closed Vercel guard, a branded social preview, per-view titles and a favicon.
- Package the six analyst views and the private live workflow with scoped evidence, deterministic financial and written-policy analysis, captured MCP traces and exact-draft human review.
- Document the release gates, private startup, public deployment, demo journey and approval-dependent release steps. [Release notes](docs/release/v1.0.0.md) · [Release evidence](reports/phase-07-release-validation.md)

## Unreleased - Banking domain foundation

- Added immutable banking records, exact financial quantities, authoritative evidence attribution, and synthetic validation fixtures for future deterministic calculations.

## Unreleased - Phase 3 closure

- Recorded the independent synthetic RAG evaluation and formal Phase 3 decision.

## Unreleased — Phase 3 RAG validation

- Added a frozen synthetic evaluation for retrieval, context packing, grounded generation, citations, abstention and evidence scope.
- Documented the [selected RAG configuration](docs/adr/0017-phase-03-rag-configuration.md), the [final holdout measurements](reports/final-rag-evaluation.md) and the [Phase 3 acceptance decision](reports/phase-03-rag-validation.md).

## Unreleased — Phase 2 document intelligence

- Added source-scoped identity, trusted provenance, verified intake and private versioned originals.
- Added native PDF extraction, page-level evidence, supported ruled tables and bounded offline English OCR.
- Added sealed extraction history and a durable PostgreSQL worker queue with retries, leases and fencing.
- Recorded synthetic regressions, reliability and performance checks, governed public-document findings, and the conditional [Phase 2 acceptance recommendation](reports/phase-02-document-intelligence-validation.md).
- Hardened table completeness and OCR retry handling, preserved historical runs during reprocessing, and documented evidence eligibility and the independent human review handoff. See the [Task 207 validation](reports/document-intelligence-hardening-validation.md).

## 0.1.0 — Phase 1 foundation

- Established the Python 3.11 modular monolith, wheel packaging, FastAPI factory, validated settings and health API.
- Added async PostgreSQL persistence, request-scoped session infrastructure, and explicit Alembic migrations with pgvector.
- Pinned Windows and Linux Python environments and introduced linting, type checks, tests, branch coverage and Python dependency auditing.
- Added a multi-stage non-root Linux image, isolated database and image validation, and GitHub Actions checks.
- Documented current and planned architecture, threats, data rules, roadmap, operations and remaining technical debt. Recorded the [foundation acceptance evidence](reports/phase-01-foundation-validation.md).
