# Versioned document persistence

Task 204 adds internal persistence functions in the documents module. They use the existing async SQLAlchemy session factory and require explicit transaction boundaries. Native and OCR extraction still run through their current interfaces. The API retains its health-only scope.

## Model

```mermaid
erDiagram
    DOCUMENT_SOURCES ||--o{ DOCUMENTS : registers
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : has
    DOCUMENT_VERSIONS o|--o{ DOCUMENT_VERSIONS : precedes
    DOCUMENT_ARTIFACTS ||--o{ DOCUMENT_VERSIONS : stores
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_RIGHTS_DECISIONS : binds
    DOCUMENT_VERSIONS ||--o{ EXTRACTION_RUNS : records
    EXTRACTION_RUNS ||--o{ EXTRACTION_PAGES : includes
    EXTRACTION_PAGES ||--o{ EXTRACTION_BLOCKS : locates
```

| Table | Primary identity and integrity |
| --- | --- |
| `document_sources` | Source ID and permitted provenance kind. A public registry entry requires an HTTPS origin. |
| `documents` | Recomputed deterministic digest and unique source/document key. |
| `document_versions` | Recomputed version digest and unique document/version key. One root per document. Composite predecessor FK and existence check reject cross-document or future predecessors. |
| `document_artifacts` | SHA-256 key and bounded byte size. References share bytes across independent documents, sources and access classes. |
| `document_rights_decisions` | Increasing decision ID, unique version/review reference, and composite FK binding the exact version and digest. |
| `extraction_runs` | UUID, version FK, time range, schema version, engine metadata, structured configuration fingerprint and result status. |
| `extraction_pages` | Run ID and one-based physical page number. A nullable structured assessment preserves the original optionality. |
| `extraction_blocks` | Run ID and zero-based block ordinal. Composite page FK, bounded confidence, type and method checks, and typed payload columns. |

Dates are separate SQL dates with explicit state columns for publication and both effective bounds. Operational times use PostgreSQL `timestamptz`, and reads normalize operational timestamps to UTC. JSONB represents the discriminated provenance record, page assessment with OCR observations, block section paths, bounding regions, table matrices with footnotes, quality flags, structured errors and bounded typed extraction limits. Relational columns and indices enforce identity, lineage, ordering and status. JSONB fields are reconstructed through the original Pydantic contracts.

Direct UPDATE or DELETE of evidence rows is rejected by database triggers. A run can change only once to seal it. Child rows can be added while its parent is unsealed. A deferred trigger rejects an unsealed or structurally incomplete attempt at commit. Page counts are bounded at 100. The physical page rows span a known page count, or the recorded block and error references when the count is unknown. History reads sort by completion timestamp and UUID. Pages sort by physical number and blocks sort by captured ordinal. Indexed access covers lineage, artifact references, rights decisions, run timelines and page-local block reads.

## Intake, artifact publication and recovery

A trusted caller validates the manifest and local input with Task 201, and supplies the accepted result and immutable bytes to `DocumentCatalog.register_version`. Use the persisted registry and version history to populate the optional preflight snapshots. The registration transaction rechecks the source and authoritative predecessor itself. It inserts or finds the logical document and locks its row before checking replay or lineage. Concurrent same-document calls serialize under PostgreSQL READ COMMITTED. A duplicate with equal version metadata returns the original manifest, accepted time and artifact metadata. Changes to the staging path and public retrieval time follow the Task 201 replay rule. Conflicting claims or new fingerprints fail without changing history.

A catalog has one configured artifact root and uses it consistently for all readers and writers. Create an absolute directory controlled by the service account on a filesystem with reliable same-volume hard links. Linux directory permissions and Windows ACLs must restrict untrusted writers. Artifact object names are derived from lowercase SHA-256, with the first two characters used as a directory prefix. Submitted filenames do not select artifact paths. The local adapter rejects reparse points and symlinks on traversed paths, rejects nonregular objects and verifies fingerprints and size on reads and writes. The root directory ownership assumption protects against concurrent external path replacement. It is unsuitable for a directory writable by an untrusted process.

The store stages in the destination shard and flushes the file before linking it. The link preserves immutable existing bytes. POSIX additionally flushes the destination and root directories. Windows uses file flush and NTFS publication, with durability of directory metadata after power failure dependent on the filesystem. PostgreSQL commits only after publication completes. If a database transaction fails or a process exits after publication, the object may remain while the metadata rolls back. Shared objects are never removed by rollback. Interruption can leave a staging file. A cancelled async call may finish publication in its file thread and leave an unreferenced object.

`orphan_candidates` compares canonical on-disk names with version references in a database snapshot. It is a read-only observation. A reported object may be in flight, and a crashed temporary file is outside the published-key inventory. Coordinate inspection with intake and retention owners before any manual deletion. A missing or corrupted referenced object returns a stable error. An exact, newly verified replay can restore a missing object. Corrupt objects require operator-led repair. Backups and restore need a coordinated recovery point across PostgreSQL and the artifact directory.

## Rights and evidence selection

Record trusted decisions through the policy-owner application function. Intake writes only submitted claims. Approval requires Public access, the matching original review reference and an approved latest decision for the exact accepted version and bytes. A newer denial remains effective after replay of an old decision. A submitted unreviewed claim stays ineligible under the existing version contract. Document and artifact identifiers confer no authority. Internal callers must enforce their own trusted role boundary. HTTP authorization and production role enforcement are planned.

History reads can retrieve any archived run, including failed attempts. No automatic current-run selection exists. Future evidence consumers must explicitly choose a run, require complete results for ordinary use and review conflicts or uncertain table structures before using them. Retain partial and failed runs for diagnosis and audit.

`effective_candidates(document_id, date)` returns review candidates from declared active versions with known inclusive starts and known exclusive ends. An explicitly inapplicable end is open. An unknown end or start prevents automatic inclusion. A direct successor's known start suppresses its predecessor by that date. Forks or disputed dates require review. Superseded and withdrawn declarations remain accessible through explicit history. Lifecycle and dates are submitted evidence and require authoritative review outside this service.

## Migration and operation

Revision `0002_document_persistence` upgrades `0001_enable_vector` and leaves pgvector installed. Run Alembic explicitly with a migration role allowed to create and drop tables, indexes, trigger functions and triggers in the application schema. A dedicated runtime role needs schema usage and only the required table and sequence grants. Run assembly needs UPDATE of the seal flag. Plan the privileges for the document row locks and the separate trusted rights writer. Avoid granting the API role catalog or rights administration by default. The database owner or administrators with DDL privileges remain outside normal immutability protections.

Downgrading removes Task 204 tables, rows and trigger functions. It preserves the vector extension and leaves filesystem objects for reviewed reconciliation. Test destructive migrations only on disposable databases. See the [runbook](../runbooks/local-development.md) and [validation evidence](../../reports/document-persistence-validation.md).
