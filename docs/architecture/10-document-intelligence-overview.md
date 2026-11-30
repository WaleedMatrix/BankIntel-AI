
# Phase 2 document intelligence

Phase 2 takes an approved local document from admission through immutable extraction history. The FastAPI application exposes health routes. The trusted intake and worker interfaces run inside the application boundary. See the [acceptance evidence](../../reports/phase-02-document-intelligence-validation.md) and [public corpus review](../../reports/real-world-document-evaluation.md).

```mermaid
flowchart LR
    O["Trusted corpus operator"] --> I["Manifest intake"]
    F["Approved staged bytes"] --> I
    I --> S[("Private originals")]
    I --> V[("PostgreSQL catalog and queue")]
    V -->|"Claim with lease token"| W["Dedicated ingestion worker"]
    S -->|"Read and verify digest"| W
    W --> P["Bounded native PDF parser"]
    P -->|"Selected pages"| Ocr["Local English OCR"]
    P --> E["Validated extraction"]
    Ocr --> E
    E -->|"Seal attempt and finalize job in one transaction"| V
    V --> H["Internal version, run and page history"]
```

## Lifecycle and ownership

1. A trusted operator records source, classification, attributable provenance and rights. Intake checks the staged file's SHA-256, metadata and admitted media.
2. The document catalog owns source-scoped document IDs, immutable versions, predecessor constraints and original artifact references. The private store publishes verified bytes before a reference can commit. Combined catalog registration and job submission share a PostgreSQL transaction. A filesystem success followed by database rollback can leave an orphan candidate.
3. The queue owns typed job requests and lease history. Requests distinguish idempotent replay from intentional reprocessing. Workers use short claims and renewals, process verified bytes outside the transaction and fence finalization with the current token. An expired attempt may be retried. Each finalized attempt has a distinct run identity when evidence exists.
4. Extraction owns physical page assessments, method attribution, raw and normalized evidence, structured tables and error codes. The history service stores sealed runs in PostgreSQL and exposes fresh-session reconstruction. Job completion and extraction completeness are separate fields.
5. Operations own authorization boundaries, database roles, private directory ACLs, backup and retention decisions. The evaluation run used disposable infrastructure and measured implementation behavior. The [runbook](../runbooks/local-development.md) covers migrations, OCR, worker startup and evaluation commands.

## Phase 3 handoff

| Interface | Existing evidence |
| --- | --- |
| `DocumentVersionIdentity.document.document_id` and `version_id` | Stable source-scoped logical document and immutable accepted version keys. |
| `DocumentCatalog.get_version`, `version_history`, `effective_candidates` | Accepted manifest, predecessor, effective and published date facts, declared lifecycle and access classification. As-of results are review candidates. |
| `VersionRecord.artifact` and `DocumentCatalog.read_artifact` | Original digest and size, with verified internal byte access. A digest conveys no authority. |
| `ExtractionHistory.history`, `get_run` | UUID addressing a sealed run. The result includes processing state, engine/configuration and page or document diagnostics. |
| `ExtractionHistory.get_page`, `ordered_blocks` | One-based physical page, optional printed label, stable order within a run, normalized source region when available, section path, native/OCR/manual attribution and optional confidence. |
| `ContentBlock.table`, page assessments and flags | Typed cell matrix and notes when supported, layout and review flags, OCR observations and per-page errors. |
| `DocumentCatalog.allows_redistribution` | Trusted version- and fingerprint-bound decision. A public label alone grants no redistribution or retrieval authority. |
| `evidence_eligibility.evaluate_eligibility` | Selected-run and version checks, review status and flags, manifest metadata and a separate tuple of eligible structured tables. It runs inside the trusted caller boundary. |

A downstream consumer needs a server-side authorization and retention decision for the selected version and evidence. Select a specific extraction run using recorded evidence quality and an explicit review decision. Exclude failed runs. Carry partial status and unresolved quality flags forward and withhold uncertain financial table evidence until reviewed. The H.8 finding demonstrates why a result marked complete also needs feature-level checks. Retain physical page locators and original version identity across downstream transformation. Treat publication and effective dates separately, and preserve unknown and inapplicable date states. Superseded or withdrawn evidence requires an explicit historical policy. Phase 2 stores the evidence for these decisions. Downstream indexing and retrieval remain planned.

Task 207 requires a selected run ID and exact document version. A current query admits declared active versions. An explicit historical date uses a known inclusive start and a known exclusive end or inapplicable end. A superseded version may qualify only for that historical scope. Withdrawn versions are excluded. The caller applies catalog succession and access policies before using the decision. A reviewer can confirm limited use of partial text while uncertainty remains attached. Only complete, unflagged table payloads can appear in the structured table output. Authorization and redistribution continue to use independent controls. See [ADR 0010](../adr/0010-extraction-quality-and-retry-classification.md).

The ingestion worker acts only on typed internal work and document bytes as untrusted data. [Security boundaries](03-security-and-threat-model.md), [data policy](04-data-governance.md), [catalog recovery](08-document-persistence.md), and [queue semantics](09-ingestion-worker-and-job-lifecycle.md) apply throughout.
