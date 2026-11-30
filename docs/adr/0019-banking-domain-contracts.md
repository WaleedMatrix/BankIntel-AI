# Typed banking records and synthetic provenance

## Context

Phase 3 released a narrow, internally evaluated capability for exact governed records. Financial software needs typed quantities, explicit reporting periods, and access-aware references before it can evaluate downstream rules. Original evidence already belongs to the document and retrieval modules. [Phase 3 decision](../../reports/phase-03-acceptance-decision.md)

## Decision

Use frozen Pydantic contracts inside the modular monolith. Records and versions carry distinct namespaced identities. A canonical replay digest detects conflicts within each assembled batch. Exact decimal strings carry currency, scale and source literals. Domain validators diagnose consistency separately from shape validation. Fictional obligations and internal policy requirements share typed terms and retain their distinct source and evidence roles.

Use the existing authoritative citation, retrieval scope and verification interfaces for document evidence. A trusted caller rechecks exact retrieval evidence and the governed literal before binding an amount or requirement. The same reference preserves page, block, span or row and column, original value, extraction quality, dates and review status.

Store no new banking rows in Task 401. Generate deterministic local fixtures and validate them by exact replay. Document artifacts, extraction history and lexical generations for representative PDF tests use the existing schema in disposable PostgreSQL.

## Alternatives

A new PostgreSQL schema would require a durable publishing, authorization, conflict and retention policy ahead of the first calculation consumer. A document-only model would force independently governed structured records through PDF extraction and discard distinctions between missing and zero. A shared numeric field would lose unit and currency semantics.

## Consequences

The replay registry is process-local and assumes a complete batch. Future shared publication requires an explicit transaction and release boundary. Document references need revalidation in the authorized consumer scope. The synthetic corpus supports controlled engineering validation and has no legal or predictive authority. [Contracts and handoff](../architecture/20-banking-domain-foundation.md)
