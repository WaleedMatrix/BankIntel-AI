# ADR 0005 — Document identity and provenance

**Status:** Accepted (Phase 2, Task 201)

## Context

A regulator can publish a revision under the same URL or filename, and independent publishers can distribute the same bytes. Source attribution, applicability and reuse rights must survive these cases. Intake receives untrusted JSON and local files. This task supplies contracts and an offline validation decision.

## Decision

The corpus owner establishes stable source IDs and maintains an independently trusted registry of issuer names, provenance kinds, and public HTTPS origins. The document owner assigns a stable source-scoped document key and a version key. They use the original issuer's identifier where it is stable or record a curated key mapping. Both key types use lowercase ASCII letters, numbers, underscores and hyphens, up to 80 characters, beginning with a letter or digit. Retain the keys across title, filename or URL changes when the underlying document is the same.

- `document_id = SHA256(ASCII("bankintel:document:v1:" + source_id + ":" + document_key))`.
- `version_id = SHA256(ASCII("bankintel:version:v1:" + document_id + ":" + version_key))`.
- `content_sha256 = SHA256(file_bytes)`. All three digests use lowercase hexadecimal. Calculate content hashes over the bytes as supplied.

A repeated validated version with the same bytes and metadata is a duplicate. Return the existing manifest and preserve its first recorded location and retrieval time. The equality comparison excludes the local staging path and public retrieval timestamp. A changed hash, source reference, rights decision, applicability, title, lifecycle declaration or other manifest metadata for the same version is a conflict. Changed bytes with an unchanged declared hash fail integrity first.

A new work uses a new document key. A revision keeps its document key and names an existing predecessor in the same document using `supersedes`. Validate first editions before dependent revisions. Same-byte revisions can capture material corrections to version metadata. Distinct sources retain distinct identity and provenance when bytes match. Explicit predecessor references describe lineage. A corpus owner must resolve forks or overlapping effective ranges before using versions for applicability decisions.

Public records preserve the exact submitted HTTPS reference and a timezone-aware retrieval timestamp. The registry checks the reference's origin and issuer. Synthetic records include the generator, generator version and creation timestamp. The owner verifies public provenance and rights before approving source use. Classification and a rights state are mandatory. Redistribution eligibility requires Public access and separate trusted approval with a matching version, fingerprint and decision reference.

## Alternatives considered

| Alternative | Trade-off |
| --- | --- |
| Content hash as the sole identifier | Simplifies byte deduplication and loses attribution and metadata-only version changes. |
| Filename or URL as the sole identifier | Simple to derive. Renames, URL reuse and publisher mirrors can create false matches or splits. |
| A random ID allocated for every run | Convenient for persistence, with no reproducible relationship to the reviewed document or version. |
| Implicitly replace an existing version on re-ingestion | Reduces review effort and risks silently changing the evidence underlying prior citations. |

## Consequences

Identity is deterministic without persistence. Curated identity keys and sources require governance. SHA-256 verifies bytes against the submitted fingerprint. It supplies neither authenticity nor permission to redistribute. Accepting an input requires a trusted registry and controlled staging. Task 201 compares caller-owned snapshots. A later persistence task needs atomic rechecks and unique constraints for concurrent intake and independent records of review or lifecycle changes.
