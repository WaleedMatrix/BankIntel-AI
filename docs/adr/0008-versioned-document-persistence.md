# ADR 0008 — Versioned document persistence

**Status:** Accepted for Phase 2, Task 204

## Context

Task 201 defines deterministic document and version identities, immutable manifest claims and a version-specific redistribution check. Tasks 202 and 203 produce ordered extraction evidence from verified bytes. Durable intake needs to serialize competing registrations, survive restarts and preserve the evidence behind earlier decisions.

## Decision

Use PostgreSQL for trusted source and rights records, logical documents, accepted versions, artifact references and extraction history. Keep the source-scoped key and version digest algorithms from [ADR 0005](0005-document-identity-and-provenance.md). Database checks recompute both digests. A composite foreign key and predecessor-existence trigger enforce same-document lineage, and a partial index permits one initial version per document. Original manifest claims and provenance remain immutable.

Store original bytes in a private, operator-controlled local filesystem. Publish a verified object with an atomic same-filesystem hard link before committing its reference. Concurrent publication checks existing bytes and never replaces them. Unreferenced published objects are reported for reconciliation. Reconciliation has no delete operation.

Append trusted redistribution decisions through an internal policy-owner operation. A decision binds the accepted version, fingerprint, review reference and reviewer. Eligibility requires the latest decision to be an approval and must satisfy the original manifest's policy. A denial remains authoritative after an older approval is replayed.

Write each extraction attempt, its physical pages and ordered blocks in one transaction and seal the run before commit. A deferred database trigger requires a sealed run and checks collection shape. Intentional reprocessing uses a new UUID. Replaying the same UUID requires equal persisted evidence and configuration. Configuration snapshots exclude local paths and credentials.

## Alternatives considered

| Alternative | Trade-off |
| --- | --- |
| Store original files in PostgreSQL | A single transaction can cover bytes and metadata. It also enlarges database backups and couples document delivery to the database. |
| Publish the database reference first | Shortens the write path and leaves a committed version exposed to missing bytes if publication fails. |
| Store one mutable extraction per version | Simplifies reads and loses the evidence and failures from prior attempts. |
| Store the whole document and extraction in one JSONB field | Preserves payload shape with limited effort. It weakens relational lineage and makes stable page and block queries harder. |

## Consequences

The write path requires a private filesystem that supports hard links and a coordinated database and filesystem recovery process. Orphan candidates may include in-flight publications. A later phase can add authorized retention, storage providers and review or evidence selection. See the [persistence architecture](../architecture/08-document-persistence.md) and [validation report](../../reports/document-persistence-validation.md).
