# Phase 2 document intelligence validation

Task 206 outcomes below are historical. See the [Task 207 re-evaluation and updated acceptance recommendation](document-intelligence-hardening-validation.md).

**Conditional acceptance for internal, controlled evaluation.** Windows and Linux passed all 236 baseline tests, and the standard clean container passed on retry. Six public originals exercised admission, persistence, and durable ingestion. They exposed a structured-table coverage gap and an OCR retry classification problem. Human-verified samples, Pakistani corpus approval, and exact-commit hosted CI remain promotion gates.

The baseline checkout was clean on `Doc-intelligence` at `99f27442cac485d5a3d36eaad2f5eccf2dc5a45e`. The [architecture and Phase 3 handoff](../docs/architecture/10-document-intelligence-overview.md) describe implemented interfaces and transaction boundaries. The [public evaluation](real-world-document-evaluation.md) records the 13-candidate screen, six actual document outcomes and annotation scope.

## Consolidated synthetic comparison

| Task and metric | Previous | Current Windows and Linux | Denominator | Result and explanation |
| --- | ---: | ---: | --- | --- |
| 201 manifest admission and version cases | 7 passed | 7 passed | Seven starter cases | Pass. Expected admission, rejection, quarantine and distinct revisions matched. |
| 202 native outcome and extracted version | 14 / 14 each | 14 / 14 each | 14 native cases | Pass. Same cases and expected outcomes. |
| 202 native character edits | 0 / 830 | 0 / 830 | Reference characters | Pass. Same edit count. |
| 202 physical page, section and block order | 34 / 34 each | 34 / 34 each | Reference blocks | Pass. Each metric matched. |
| 202 native page status and ruled cells | 14 / 14, 9 / 9 | 14 / 14, 9 / 9 | Reference pages and cells | Pass. The annotated ruled table matched. |
| 202 native OCR routing | 3 TP, 0 FP/FN | 3 TP, 0 FP/FN | 14 annotated pages | Pass. Same routing. |
| 203 recognized and exact pages | 12 / 12, 11 / 12 | 12 / 12, 11 / 12 | OCR transcript pages | Pass. One degraded transcript remains inexact. |
| 203 character and word edits | 6 / 979, 1 / 127 | 6 / 979, 1 / 127 | Reference characters and words | Pass. Same edit counts. |
| 203 routing and physical references | 13 TP, 1 TN, 0 FP/FN, 36 / 36 page references | Same | 14 routes, 36 reference blocks | Pass. Same routing and page provenance. |
| 203 preserved native evidence and financial values | 4 / 4, 3 / 3, 0 duplicates | Same | Four native blocks, three values, 37 merged text blocks | Pass. Same preservation and deduplication. |
| 204 exact reconstruction, original and replay | 7 / 7 each | 7 / 7 each | Seven PostgreSQL cases per OS | Pass. Includes native, OCR, mixed, revised, partial and failed data. |
| 205 expected terminal jobs | 9 / 9 per batch | 9 / 9 per batch | Nine jobs per slot count | Pass. Eight completed, including one partial, and one expected permanent failure. |
| 205 replay and recovery | 1 replay, 1 recovered retry, 0 duplicate versions/runs and 0 lost jobs | Same | Ten attempts and nine versions and runs per batch | Pass. Same durable effects. |

Comparisons use the [manifest baseline](document-intelligence-baseline.md), [native evaluation](native-pdf-extraction-evaluation.md), [OCR evaluation](ocr-extraction-evaluation.md), [persistence validation](document-persistence-validation.md) and [ingestion benchmark](ingestion-orchestration-validation.md). Fixtures, labels and expected output were preserved.

## Public evaluation and recovery

Four Federal Reserve jobs completed, three with partial extraction. Two FDIC jobs failed. The 288-page case correctly hit the default page limit. The 13-page scan exhausted three attempts after the deterministic OCR page cap was treated as transient contention. Five of six jobs matched predeclared outcomes. All six originals and final run references verified through fresh sessions with zero lost jobs or duplicate durable effects. The H.8 release was marked complete with zero structured tables despite visible numeric tables. An assistant visually screened 24 pages. Human-verified accuracy coverage remains 0/24.

PostgreSQL exercised concurrent duplicate submission and version conflicts, ownership and recovery, stale-worker fencing, temporarily missing and corrupt originals, retry exhaustion, finalization rollback, exact completion replay and graceful drain. Sealed history survived reprocessing. In a separate marked-disposable database, an independent session terminated only the evaluation client's active backend during an uncommitted DDL transaction. The driver reported interruption, the probe table rolled back and a fresh session connected. This verifies database recovery behavior separately from the worker's rollback and lease tests. Corrupt originals fail closed. Recovery after persistent loss requires coordinated backups and operator action.

## Worker performance

The workload is nine synthetic jobs and ten attempts per batch, with the same native, mixed, scanned, invalid and recoverable inputs. Windows ran both counts in the full suite and again through the standalone benchmark. Linux repeated both counts and reversed their order in the second pair. Debian CPython 3.11.18 reported eight visible CPUs and no per-container quota. The validation host was shared with other checks.

| Run | Slots | Processing wall s | Jobs/s | Mean wait s | Mean attempt s | Mean end-to-end s | Max end-to-end s | Python traced bytes | Linux CPU / peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Linux repeat 1 | 1 | 11.326 | 0.795 | 6.218 | 1.073 | 7.422 | 11.322 | 22,417,762 | 123.043% / 104,236 KiB |
| Linux repeat 1 | 2 | 7.095 | 1.268 | 3.004 | 1.198 | 4.349 | 7.000 | 43,279,715 | 159.608% / 104,860 KiB |
| Linux repeat 2 | 2 | 11.203 | 0.803 | 4.299 | 1.960 | 6.492 | 11.186 | 22,519,192 | 176.683% / 105,036 KiB |
| Linux repeat 2 | 1 | 13.484 | 0.667 | 6.856 | 1.275 | 8.284 | 13.409 | 22,269,620 | 125.014% / 104,372 KiB |
| Windows full suite | 1 | 25.851 | 0.348 | 12.807 | 2.472 | 15.565 | 25.765 | 21,949,669 | Unavailable |
| Windows full suite | 2 | 12.604 | 0.714 | 5.708 | 2.261 | 8.234 | 12.454 | 42,745,357 | Unavailable |
| Windows standalone | 1 | 27.541 | 0.327 | 13.667 | 2.637 | 16.609 | 27.477 | 22,354,993 | Unavailable |
| Windows standalone | 2 | 14.265 | 0.631 | 6.677 | 2.587 | 9.561 | 14.158 | 42,552,444 | Unavailable |

Throughput starts after submission and ends at last observed terminal state. The CPU and RSS columns use Linux `wait4` around the selected pytest invocation. CPU can exceed 100% across the process and reaped descendants. Peak RSS excludes the PostgreSQL service. Python traced bytes are a separate measure for the parent. The recovered case had one extra storage attempt and the configured 0.05-second retry delay. First claim to completion for that case was 0.762–2.251 seconds in the Linux repeats and 2.447–2.548 seconds in the Windows full run. These durations include the second extraction. They provide no isolated estimate of the extra cost of retry. The previous [Task 205 timings](ingestion-orchestration-validation.md) showed higher throughput. Host and instrumentation differences prevent attributing the change to application code.

One slot is the conservative local choice for OCR-heavy or constrained workloads. Two slots improved throughput in both Linux pairs and the Windows pair. Four slots were outside this evaluation budget because an individual process has two OCR permits and the host was shared. These observations are local measurements.

## Security and governance

| STRIDE area | Verified control | Open boundary |
| --- | --- | --- |
| Spoofing and elevation | Trusted typed calls, version/fingerprint-bound redistribution checks, lease fencing, health-only public routes | Production authentication, per-resource authorization and role design |
| Tampering | SHA-256 input checks, root-relative paths, symlink and Windows reparse rejection, trusted source and version lineage, sealed history | Directory ACLs and reviewed reconciliation |
| Repudiation | Durable attempt history and transactionally sealed results | Operator identity, external audit retention and recovery drills |
| Information disclosure | Non-root runtime, safe diagnostics, private data excluded from Git and container context, no public document endpoints | Processor host-account privileges and production isolation |
| Denial of service | Byte, page, object, wall-time and raster limits, OCR concurrency, encrypted or unsupported feature detection | Windows lacks an OS address-space cap. Unsupported features may coexist with complete status. |
| Dependency and supplier integrity | Version pins, Python audits, fail-closed build hashing and successful clean retry | OS and native-library scanning, hosted build evidence |

Retain the [data policy](../docs/architecture/04-data-governance.md) and [threat model](../docs/architecture/03-security-and-threat-model.md) when using these controls. Authorization, retention and coordinated database/filesystem restore, Urdu OCR, scanned tables, complex layouts and independent compliance assessment remain open. See the [technical debt register](../docs/technical-debt.md).

## Build, audits and exact-commit checks

The first `docker build --no-cache --progress plain --tag bankintel-ai:task206-clean .` failed in the pinned Python dependency stage. Pip reported `unknown package` and rejected expected SHA-256 `f3b60b20ffaadd4415ed7957212a38ac63fa4c5fa375bd0f4a797777940fad13` against received `2bb3e6b5621134e58227234e4ae90da2ca264cbbad7d6ed2beb2141e8bcc9932`. No failed bytes were accepted. The same clean command succeeded on retry without a change to verification, `Dockerfile` or constraints. The resulting image is `sha256:1d99faf0bede0ec3e1884f0d394f58b38e366198c2a67b9b309e010e1f21bb7f`, 337,295,596 bytes.

`python -u scripts/validate_container.py --image bankintel-ai:task206-clean --skip-build` confirmed the installed wheel, UID/GID 10001, runtime tool and private file exclusions, explicit Alembic head, HTTP 200 liveness/readiness, HTTP 404 production docs and graceful API and worker exit 0. `docker run --network none --read-only` ran the mandatory English OCR evaluation on that clean image with read-only mounts for scripts and synthetic OCR fixtures. Exact outputs matched the consolidated OCR counts. The earlier 337,665,166-byte Task 205 offline image also passed a separate smoke and no-network run.

Windows runtime and development and Linux runtime and development dependency audits reported no known Python package vulnerabilities. Initial Windows development and Linux audit attempts hit 15-second PyPI advisory response timeouts. Independent retries passed. Advisory checks have Python package scope. The audit job and coverage gates remain unchanged.

The GitHub connector found no PR-triggered workflow runs for the exact committed SHA. `gh api 'repos/WaleedMatrix/BankIntel-AI/actions/runs?head_sha=99f27442cac485d5a3d36eaad2f5eccf2dc5a45e'` returned `total_count: 0`, and `gh pr list --state open --head Doc-intelligence --base main` returned an empty list. Hosted verification is pending for the entire workflow. [Repository Actions](https://github.com/WaleedMatrix/BankIntel-AI/actions).

## Commands and validation outcomes

Windows used CPython 3.11.9. Linux used Debian CPython 3.11.18 in a disposable container with pinned packages and the Compose service mode. All 236 tests executed on each platform, including 44 real PostgreSQL cases. The unit and API job explicitly deselects these 44 cases.

| Command | Observed outcome |
| --- | --- |
| `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | Passed on Windows and Linux. The Task 206 evaluator passed the final workspace lint, format and strict type checks. |
| `python -m pytest --collect-only -q --database --require-database` | 236 test IDs collected. |
| `python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | Windows 192 passed, 91.80%. Linux 192 passed, 92.06%. |
| `python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs -s` | Windows 236 passed, 0 skipped, 93.99%. Linux with `--database-service` had 236 passed, 0 skipped, 94.14%. |
| `python scripts/evaluate_native_pdfs.py --repeats 1` and `python scripts/evaluate_ocr.py --require-engine` | Both platforms matched the recorded quality metrics. |
| `python -m pytest -q tests/unit/test_document_manifest.py` and `python -m pytest --database --require-database -q tests/integration/test_document_persistence.py -k exact_end_to_end_extraction_round_trip` | Windows standalone manifest suite 67 passed. Exact persistence suite 7 passed, 18 deselected. |
| `python -m scripts.benchmark_ingestion` | Windows standalone benchmark passed both slot counts with 9/9 expected outcomes in each batch. |
| `python -m pytest --database --require-database --database-service -q -s tests/integration/test_ingestion.py -k 'benchmark_batch[1]'` and the `[2]` variant | Each of two passes per slot count reached 9/9 outcomes. `wait4` recorded process CPU and RSS. |
| `python /evaluate.py /corpus.json /input /private` in the non-root runtime with read-only mounts and an internal-only disposable database network | Six public originals submitted, six terminal, 6/6 byte checks, five expected terminal statuses. The script is `scripts/evaluate_public_documents.py` in the repository. |
| `python scripts/audit_dependencies.py constraints-windows-py311.txt` and with `--dev`. Repeat with `constraints-linux-py311.txt`. | Four successful final advisory checks. |
| `python -m alembic history` and `python -m alembic current` | The chain is base → `0001_enable_vector` → `0002_document_persistence` → `0003_durable_ingestion`. Both real PostgreSQL suites passed disposable downgrade and re-upgrade. |

The persistent database read-only revision was `0003_durable_ingestion` before and after. The `bankintel_postgres_data` volume retained its `2026-11-25T23:38:22Z` creation timestamp. All destructive migration and interruption tests used disposable databases. Original public PDFs and visual scratch files remain outside the worktree under the local temporary evaluation directory. No persistent artifact root was used. The evaluation created no new document APIs or schema changes.

## Acceptance gates and files

| Criterion | Status |
| --- | --- |
| Synthetic intake, native PDF, OCR, persistence, jobs and reliability | Passed on Windows and Linux. |
| Clean non-root container, migrations, offline OCR and Python audits | Passed. Standard build and advisory timeouts are documented above. |
| Public operational ingestion | Measured with all originals verified. One unexpected worker failure and missing structured tables prevent broad quality acceptance. |
| Pakistan cohort permissions, coverage and independent quality | Pending. 7/7 Pakistani candidates held. 0/24 visually screened pages have human-verified labels. |
| Real financial tables and OCR retry classification | Open. Close TD-16 and TD-17 and repeat targeted quality and recovery checks. |
| Exact-commit hosted CI | Pending. All hosted job evidence must be recorded when available. |
| Phase 3 interface handoff | Documented. Retrieval work remains outside this task. |

Added `reports/phase-02-document-intelligence-validation.md`, `reports/real-world-document-evaluation.md`, `reports/public-document-corpus.json`, `docs/architecture/10-document-intelligence-overview.md` and `scripts/evaluate_public_documents.py`. Updated `README.md`, `CHANGELOG.md`, `docs/roadmap.md`, `docs/technical-debt.md`, `docs/runbooks/local-development.md` and `docs/architecture/04-data-governance.md`. The [overview](../docs/architecture/10-document-intelligence-overview.md) specifies the artifact, provenance, selection and authorization requirements for future consumers.

`git diff --check`, 113 internal Markdown links, nine Mermaid diagrams and targeted credential and private-path checks passed. `.env`, `.venv/` and `artifacts/` remain ignored and untracked. Runtime source, fixtures, migrations, Dockerfile, Compose, dependency constraints and CI comparison against the starting commit found no differences. `git status --short --branch` showed six modified and five new files on `Doc-intelligence`. The changes are local and uncommitted.
