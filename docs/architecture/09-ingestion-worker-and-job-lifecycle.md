
# Ingestion worker and job lifecycle

Task 205 connects verified document intake, PostgreSQL, private artifacts and bounded extraction. The worker is a separate process using the same Python package. Internal callers submit typed requests after applying the portfolio data policy and validating the manifest. The API retains its existing health routes.

## State and schema

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Running : claim
    RetryWait --> Running : scheduled claim
    Running --> Running : renew current lease
    Running --> RetryWait : retryable result or expired lease with attempts left
    Running --> Completed : complete or accepted partial result
    Running --> Failed : permanent error or attempts exhausted
    Completed --> [*]
    Failed --> [*]
```

| Relation | Stored data and integrity |
| --- | --- |
| `ingestion_jobs` | Job UUID, globally unique trusted request key, accepted version FK, typed extraction configuration and SHA-256, correlation UUID, timestamps, state, attempt budget and count, current worker and lease token, failure enum, and optional durable result FK. |
| `ingestion_attempts` | Job and ordinal primary key, unique token used as the optional extraction run UUID, worker UUID, timestamps, safe failure code, outcome, and optional extraction status. One open attempt per job. Finished history is immutable. |
| `extraction_runs`, `extraction_pages`, `extraction_blocks` | Task 204 evidence tables. The queue links attempts to a sealed run for the exact document version and extraction status. |

State, counter, lease and terminal field constraints are checked in PostgreSQL. Triggers enforce allowed transitions and require closing the current attempt before moving out of Running. Runnable and expiring rows have partial indexes. A version index supports internal lookups. Migration `0003_durable_ingestion` follows `0002_document_persistence`. Downgrade removes jobs, their attempt journal and queue database objects. Version records, sealed extraction evidence, original files and pgvector persist. Downgrade is destructive to queue state and should be exercised on disposable databases.

A request key identifies the accepted version, configuration, optional schedule and attempt budget. An exact replay retains the first job and first correlation ID. Reusing a key with different work raises a safe conflict. Intentional reprocessing submits a new key for the same accepted version. Job status tracks processing. Extraction has distinct `complete`, `partial` and `failed` statuses. Future evidence approval is a separate decision.

## Transactions, scheduling and recovery

```mermaid
sequenceDiagram
    participant I as Trusted intake
    participant F as Private artifact store
    participant D as PostgreSQL
    participant W as Worker
    I->>F: Verify and publish immutable original
    I->>D: Write accepted version and queued request
    Note over I,D: One database commit for combined intake
    W->>D: Claim a due job and open attempt
    W->>F: Read and reverify bytes
    W->>W: Extract with bounded PDF and optional OCR
    opt Work still running
        W->>D: Renew current lease in a short transaction
    end
    W->>D: Lock job and check token and expiry
    W->>D: Seal extraction, finish attempt, update job
    Note over W,D: One database commit for completion
```

For a previously accepted version, verify the stored reference and read the published bytes before admitting a new job. For combined registration and submission, publish the artifact first and commit both catalog and queue records together. A rollback can leave a verified orphan candidate. Catalog reconciliation reports verified unreferenced digests, missing references and unreadable objects through a trusted internal operation. A scan can race an active submission and never deletes files. Worker reads create no new original files. Coordinate database and file recovery with the [catalog recovery policy](08-document-persistence.md).

Each worker uses its own sessions for short commands and releases connections during extraction. Claim order is availability, creation time and UUID among unlocked rows. Each claim generates a new token and attempt ordinal. The worker renews at one-third of the configured lease while processing. Claims and milestones use PostgreSQL timestamps. Finalization checks token, worker and expiry under a row lock, and the terminal update rechecks expiry after inserting the result. A successful update serializes completion before a competing recovery can replace its claim. A recovery poll closes up to 16 expired attempts at a time. Their failure is recorded as `lease_expired` and consumes an attempt. The job is rescheduled or fails at its budget.

If a worker crashes after obtaining the bytes or loses the database before finalization commits, a later worker can execute the same job. It receives a distinct token. If commit succeeds and acknowledgment is lost, only the original result can be replayed under that attempt ID. A stale worker whose expired attempt was recovered cannot write evidence. Attempt records without extraction evidence represent interruption or failure before extraction. Earlier sealed evidence remains accessible.

## Processing policy

| Condition | Treatment |
| --- | --- |
| Native or OCR extraction completes | Persist evidence and complete the job. |
| Partial evidence with a review or deterministic limitation | Persist evidence and complete the job with extraction status `partial`. |
| Missing or temporarily unreadable artifact | Record a retryable failed attempt. The artifact is reread and verified on the next attempt. |
| Corrupt or unsafe artifact | Fail permanently. |
| Unsupported text, invalid or encrypted PDF, deterministic resource limit | Persist an extraction failure when a validated result exists. Fail permanently. |
| OCR engine, language data or process OCR slots unavailable | Retry up to the attempt budget if the result was partial or failed. Native-only jobs can proceed. |
| OCR timeout | Preserve partial evidence when available. A fully failed extraction is a permanent timeout for this request configuration. |
| Database unavailable during polling, renewal or finalization | Poll again after the configured interval. Persisted lease expiry governs recovery if the current transition cannot commit. |

Backoff is base seconds multiplied by powers of two, capped at the configured maximum. The claim UUID seeds bounded downward jitter so an attempted retry decision is repeatable. An explicit timeout or retry budget protects unavailable dependencies. A worker configured without OCR can serve native work and reports the availability issue at startup using a safe code.

## Runtime and observability

Use `python -m bankintel.documents.ingestion_worker --artifact-root <absolute-private-root>`. One process runs 1–8 slots. Synchronous PDF and OCR calls run in executor threads and retain the parser and OCR subprocess bounds. Graceful stop handles SIGINT and SIGTERM, stops polling for new work and drains existing claims. A claim already in flight may finish acquiring. After the configured grace period the CLI exits 2, and any uncommitted claim is reclaimed after its lease. Normal shutdown exits 0 and startup errors exit 1. See the [runbook](../runbooks/local-development.md).

Structured events contain event names, aggregate concurrency, safe dispositions and error enums. Internal `queue_metrics` reports state counts, attempts-per-job distribution, recovery counts, failure and extraction distributions, and mean waiting, processing and end-to-end durations with sample counts. Waiting begins at submission and includes intentional scheduling delay. An expired attempt's duration ends when recovery records it. The report contains no job or document identifier labels.

The worker runs with a trusted private directory and database principal. Keep construction and admission behind authorized server-side code. Queue access, document retention, and artifact-directory ACLs remain operator responsibilities. Keep asynchronous extraction separate from future agent workflows and any evidence publication. One worker process bounds work locally. A process-wide OCR slot limit and PostgreSQL pool constrain concurrency, and horizontal capacity requires separate load testing. See [ADR 0009](../adr/0009-durable-ingestion-orchestration.md).
## Reviewed native ranges

The trusted local evaluator can attach the reviewed native range profile to a single-attempt job. The ordinary worker starts without a reviewed version allowlist. The scoped worker binds the selected version and original digest, processes serial ranges in one claim, and returns only the reconciled extraction to the existing finalizer. Lease renewal, stale-token rejection, retries for ordinary jobs and atomic history publication use the existing queue. No batch progress becomes authoritative history. [ADR 0021](../adr/0021-bounded-large-document-extraction.md)
