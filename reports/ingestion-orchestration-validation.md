
# Ingestion orchestration validation

Task 205 validation uses synthetic inputs, disposable PostgreSQL and temporary private artifact roots. See the [worker architecture](../docs/architecture/09-ingestion-worker-and-job-lifecycle.md) for transaction boundaries, lease and retry policy, telemetry and remaining operational risks.

## Baseline and regression coverage

The starting branch was clean at `d52a98b`. The baseline command `python -m pytest --database --require-database -q` passed all 207 tests. The persistent development revision was inspected read-only and was `0001_enable_vector`. The test harness creates separate disposable databases or containers. Both original and extracted fixtures remain synthetic.

New coverage exercises durable submission, atomic intake rollback, concurrent identical and conflicting requests, claim ownership, renewal, lease expiry and recovery, stale-worker rejection, completion rollback and replay, retry exhaustion, artifact corruption and absence, unsupported text, immutable extraction history, processor classifications, metrics, and graceful drain. The migration integration test covers revision `0003_durable_ingestion` and checks prior document tables and pgvector.

## Offline ingestion benchmark

`python -m scripts.benchmark_ingestion` on Windows and `python -m scripts.benchmark_ingestion --database-service` inside Linux each ran two batches. Each batch admitted nine accepted versions, produced nine distinct jobs and reached 9/9 expected terminal outcomes. Eight jobs completed, including one partial extraction. One invalid PDF failed permanently. One temporarily missing original was restored from verified fixture bytes and recovered on attempt two. The replay reused its original job. Each batch recorded ten attempts and nine durable extraction runs, with zero duplicate versions, duplicate runs or lost jobs.

Processing wall time starts after submission and ends after the last terminal state is observed. Queue and end-to-end intervals come from PostgreSQL timestamps. Throughput divides nine terminal jobs by processing wall time. Peak memory counts Python allocations traced in the parent process, including benchmark instrumentation. Native subprocess and total host memory are outside this measurement. These are local synthetic samples.

| Platform | Slots | Processing wall s | Batch wall s | Jobs/s | Mean queue wait s | Mean attempt s | Mean end-to-end s | Max end-to-end s | Peak traced bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1 | 23.513735 | 25.533905 | 0.382755 | 11.578980 | 2.261006 | 14.102164 | 23.497820 | 22,414,318 |
| Windows | 2 | 11.536214 | 13.403507 | 0.780152 | 5.347517 | 2.107421 | 7.706453 | 11.518798 | 42,557,770 |
| Linux | 1 | 8.096267 | 9.139722 | 1.111623 | 4.190290 | 0.753267 | 5.037972 | 8.026039 | 22,312,529 |
| Linux | 2 | 5.180168 | 6.079450 | 1.737395 | 2.348912 | 0.914088 | 3.373404 | 5.114059 | 21,947,562 |

The per-job columns show queue wait and end-to-end time in seconds. Outcomes and attempt counts matched in all four batches.

| Case | Job / extraction | Attempts | Windows 1 slot | Windows 2 slots | Linux 1 slot | Linux 2 slots |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Native regulatory PDF | completed / complete | 1 | 1.843358 / 3.552234 | 1.746691 / 3.445531 | 0.944246 / 1.598619 | 0.808738 / 1.629063 |
| Multi-page native PDF | completed / complete | 1 | 3.426283 / 5.077854 | 1.559510 / 3.319044 | 1.533522 / 2.136111 | 0.702639 / 1.486658 |
| Ruled financial table | completed / complete | 1 | 4.956439 / 6.437943 | 3.199949 / 4.928142 | 2.068443 / 2.594203 | 1.458932 / 2.072497 |
| Scanned circular | completed / complete | 1 | 6.325352 / 10.340045 | 3.049597 / 6.917559 | 2.554207 / 3.899592 | 1.390551 / 3.106121 |
| Mixed native/OCR PDF | completed / complete | 1 | 10.200970 / 16.975011 | 4.621233 / 10.446747 | 3.831046 / 6.144624 | 1.918565 / 4.610095 |
| Document revision | completed / complete | 1 | 16.823992 / 18.660283 | 6.609041 / 8.155621 | 6.088520 / 6.543855 | 2.965388 / 3.590086 |
| Native-only mixed PDF | completed / partial | 1 | 18.535216 / 20.398259 | 8.041417 / 9.647957 | 6.475593 / 6.999761 | 3.538519 / 4.129251 |
| Truncated PDF | failed / failed | 1 | 20.221264 / 21.980028 | 9.538633 / 10.978680 | 6.923503 / 7.398944 | 4.065734 / 4.622806 |
| Temporarily missing original | completed / complete | 2 | 21.877946 / 23.497820 | 9.761583 / 11.518798 | 7.293530 / 8.026039 | 4.291146 / 5.114059 |

## Validation commands and outcomes

All 207 baseline tests were retained. The final suite contains 236 tests, including 44 real PostgreSQL cases. Task 205 adds 14 PostgreSQL cases and 15 unit cases. The full suite passed with zero skips on both platforms.

| Check | Windows result | Linux result |
| --- | --- | --- |
| `python -m pip check` | Passed | Passed |
| `python -m ruff check .` and `python -m ruff format --check .` | Passed | Passed |
| `python -m mypy src migrations scripts` | Passed | Passed |
| `python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | 192 passed, 44 database tests deselected, 91.80% coverage | 192 passed, 44 database tests deselected, 92.06% coverage |
| `python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs -s` | 236 passed, 93.95% coverage | Same command with `--database-service` gave 236 passed and 94.18% coverage |
| `python scripts/evaluate_native_pdfs.py --repeats 1` | Matched the prior regression baseline | Matched the prior regression baseline |
| `python scripts/evaluate_ocr.py --require-engine` | Matched the prior regression baseline | Matched the prior regression baseline |
| `python scripts/audit_dependencies.py constraints-<platform>-py311.txt` and the same command with `--dev` | No known Python package vulnerabilities | No known Python package vulnerabilities |

Linux used Debian and CPython 3.11.18 with pinned dependencies, local English Tesseract and a disposable PostgreSQL service. The native regression matched 14/14 outcomes, 0/830 character edits, 34/34 block orders and 9/9 table cells. OCR matched 12/12 recognized pages, 11/12 exact transcripts, 6/979 character edits, 1/127 word edits, 4/4 native blocks and zero duplicates. Python audits cover resolved package advisories. OS and native libraries remain outside that audit.

The concurrency suite verified one valid owner among four competing workers, progress past a locked earlier job, renewal and expiry, stale completion rejection, rollback after inserting extraction evidence, and exact replay after a successful commit. The expired attempt was recorded before another worker completed the job. Tests also verified delayed retry, exhaustion, partial status and processing history. No changes were made to either constraints file or the synthetic fixture files.

## Container, migration, and repository checks

Two default builds with `python -u scripts/validate_container.py --image bankintel-ai:task205-validation` timed out while fetching the pinned pip wheel. For local verification, `docker build --network none --tag bankintel-ai:task205-offline` used a temporary build context with the unchanged, validated Task 204 runtime dependencies and seven cached pinned build-tool wheels. It built and installed the current project wheel and copied in the current Alembic files. The checked-in Dockerfile and Compose configuration were preserved.

`python -u scripts/validate_container.py --image bankintel-ai:task205-offline --skip-build` passed. The image was 337,665,166 bytes with ID `sha256:d003e6f5aa4eed078c8bf3713b80552a91a5e1c812ab2d1dd4acae3f948dda70`. The application wheel and UID/GID 10001 checks passed. The worker connected under its disposable worker role, detected packaged OCR and exited 0 after SIGTERM. The API returned 200 for liveness and readiness and 404 for production documentation endpoints, then exited 0. A separate read-only `docker run --network none` against this image passed `python /work/scripts/evaluate_ocr.py --require-engine` with the same OCR counts and edit totals.

`python -m alembic heads` reported `0003_durable_ingestion`. Disposable upgrade and downgrade tests exercised revisions `0001_enable_vector`, `0002_document_persistence`, `0003_durable_ingestion`, base, and re-upgrade to head. `python -m alembic current` inspected the development database read-only and reported `0001_enable_vector`. Its existing `bankintel_postgres_data` volume retained creation timestamp `2026-11-25T23:38:22Z`. Verification used temporary artifact roots. The workspace's ignored `artifacts/` path was absent, and no persistent artifact storage was modified.

`git diff --check`, 85 internal Markdown links, eight Mermaid diagrams and targeted credential checks passed. `.env`, `.venv/` and `artifacts/` are ignored and absent from tracked files. The Docker build context allowlist excludes private storage. Hosted GitHub Actions was not run. Its existing suite and OCR gates now exercise the worker and publish benchmark lines through the required PostgreSQL job.

## Changed files

| Area | Added | Modified |
| --- | --- | --- |
| Ingestion implementation | `src/bankintel/documents/ingestion_contracts.py`, `ingestion_schema.py`, `ingestion_queue.py`, `ingestion_processor.py`, `ingestion_worker.py`, `ingestion_metrics.py` | `src/bankintel/documents/artifact_store.py`, `catalog.py`, `extraction_history.py` |
| Schema | `migrations/versions/0003_durable_ingestion.py` | `migrations/env.py` |
| Validation and CI | `scripts/__init__.py`, `scripts/benchmark_ingestion.py`, `tests/integration/test_ingestion.py`, `tests/unit/test_ingestion_worker.py` | `scripts/validate_container.py`, `tests/integration/test_postgres.py`, `.github/workflows/ci.yml`, `.coveragerc-unit` |
| Documentation | `docs/adr/0009-durable-ingestion-orchestration.md`, `docs/architecture/09-ingestion-worker-and-job-lifecycle.md`, `reports/ingestion-orchestration-validation.md` | `README.md`, `docs/roadmap.md`, `docs/runbooks/local-development.md`, `docs/technical-debt.md` |

`git status --short --branch --untracked-files=all` reported `Doc-intelligence...origin/Doc-intelligence` with 12 modified and 14 new files. Changes are local and uncommitted.
