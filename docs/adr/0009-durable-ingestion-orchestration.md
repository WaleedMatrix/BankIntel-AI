
# ADR 0009 — Durable ingestion orchestration

**Status:** Accepted for Phase 2, Task 205

## Context

The document catalog persists accepted versions and private originals. Extraction can exceed a request lifetime and must survive process interruptions while preserving every finalized result. The portfolio workload is small and PostgreSQL already owns the version and extraction records.

## Decision

Store typed jobs and append-mostly attempt history in PostgreSQL. Submission can share the catalog transaction after the file has been atomically published. Workers poll in short transactions and claim the earliest available row with `FOR UPDATE SKIP LOCKED`. A bounded, renewable lease is identified by a new UUID on every claim. PostgreSQL time governs eligibility and expiry. Each attempt uses its claim UUID as its extraction run UUID.

Run extraction outside the lease transaction. Under the current token, commit the sealed extraction, closed attempt, and updated job in one database transaction. The same completed claim can be acknowledged again only with equal persisted evidence and failure metadata. A process interruption before commit leaves the prior database state for expiry recovery. Delivery is at least once, with idempotent durable effects and fencing against stale results.

Use bounded exponential retry with token-derived jitter for transient storage and OCR availability failures and interrupted claims. Keep permanent and partial classifications explicit. Publish no external effects from the worker.

## Alternatives considered

| Alternative | Trade-off |
| --- | --- |
| Celery with Redis or a message broker | Offers distributed scheduling and richer routing. Requires another service and an outbox or equivalent protocol to coordinate version registration and queue submission. |
| FastAPI background tasks or a process-local queue | Offers simple execution while the API process lives. Queued and active work can be lost at restart. |
| PostgreSQL notifications | Could lower idle wake-up latency. Polling still gives recovery after disconnect and is sufficient at current volume. |

## Consequences

PostgreSQL serves queue traffic in addition to metadata, and polling and retained history place load on the database. Workers require access to the same private root. Benchmark results apply to a small synthetic batch. Revisit a broker when sustained queue depth, contention, retention cost, admission needs, or multi-site dispatch warrant the move. Preserve the PostgreSQL fencing and idempotency contracts. Introduce an outbox and document replay semantics before migrating delivery.

See the [worker architecture](../architecture/09-ingestion-worker-and-job-lifecycle.md) and [validation results](../../reports/ingestion-orchestration-validation.md).
