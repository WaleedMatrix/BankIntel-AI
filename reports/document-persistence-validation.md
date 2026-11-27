# Document persistence validation

This report records Task 204 engineering evidence from synthetic fixtures, disposable PostgreSQL and a private temporary artifact directory. The [architecture](../docs/architecture/08-document-persistence.md) describes the release scope and recovery limits.

## Test inventory

- Source registration, exact manifest replay, logical identity and physical deduplication across sources and access classes.
- Version metadata and fingerprint conflicts, predecessor binding, historical candidates and trusted rights approval and denial.
- Concurrent identical and conflicting writes in separate PostgreSQL transactions.
- Artifact failure and corruption, rollback after successful publication, orphan inspection and replay recovery.
- Sealed extraction runs, immutable history, ordered page and block reads, and exact native, OCR, table, partial and failed extraction reconstruction.
- Explicit Alembic upgrade and destructive downgrade on disposable infrastructure, with old revision and pgvector preserved.

## End-to-end reconstruction

The Windows and Linux PostgreSQL suites each passed 7/7 exact extraction run round trips. Each case admitted verified fixture bytes, committed an original artifact and version, ran a native or OCR extractor, and reconstructed the attempt through a fresh database session. All 7/7 returned manifests and artifact byte reads matched on each platform. All 7/7 version and run replays returned the accepted original. The circular was also re-extracted under a distinct UUID with the same configuration fingerprint. Both runs remained accessible.

| Case | Stored status | Evidence checked |
| --- | --- | --- |
| Native synthetic regulatory circular | Complete | Sections, bounds, physical page and stable text order |
| Native synthetic financial statement | Complete | Ruled table, empty cell, signed amount and footnote |
| Clean scanned circular | Complete | OCR method, page and unknown confidence |
| Multi-page mixed PDF | Complete | Native and OCR evidence, page provenance and mixed-layout flags |
| Native-only mixed PDF | Partial | Existing native blocks and OCR-required errors |
| Truncated PDF | Failed | Failed attempt and original diagnostic, with zero blocks |
| Circular revision | Complete | Distinct version ID, accepted predecessor and exact revised extraction |

Separate real transactions exercised concurrent identical and conflicting registrations and concurrent replay of a run UUID. A forced PostgreSQL failure after file publication rolled back the catalog rows. Read-only reconciliation reported the unreferenced verified file and a subsequent replay reused it. File corruption blocked reads and duplicate publication. PostgreSQL rejected cross-document predecessors, a second initial version, edits to immutable rows, late page inserts, and both an unsealed attempt and a sealed complete attempt with missing blocks. The migration tests verified all six named indexes.

## Regression and migration evidence

The clean starting checkout was `7d70572` on `Doc-intelligence`, with 173 existing tests passing. The native benchmark rerun matched all 14 outcomes, 0/830 character edits, 34/34 page and section references and 9/9 structured table cells. The actual Windows OCR run matched the Task 203 corpus metrics, including 12/12 recognized pages, 11/12 exact transcripts, 6/979 character edits, 1/127 word edits and zero merged duplicates.

`0002_document_persistence` is the new Alembic head. Disposable PostgreSQL exercises Phase 1 → Task 204 → Phase 1 → base → Task 204. The document table appears at the new revision and is absent at older revisions. The existing pgvector 0.8.7 extension and similarity operation survived the cycle. The persistent development database was inspected with `python -m alembic current` and remains at `0001_enable_vector`. Its volume `bankintel_postgres_data` retained creation timestamp `2026-11-25T23:38:22Z`.

## Windows and packaged validation

| Command | Actual result |
| --- | --- |
| `python -m pip check` | Passed. |
| `python -m ruff check .` and `python -m ruff format --check .` | Passed. |
| `python -m mypy src migrations scripts` | Passed across 39 source files. |
| `python -m pytest -m 'not database'` | 177 passed, 30 database tests deselected. |
| `python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 --cov-report=term-missing` | Passed at 92.64%. |
| `python -m pytest --database --require-database --cov=bankintel --cov-report=term-missing -rs --cov-fail-under=90` | Windows 207 passed, zero skipped. All-source coverage 93.37% combined, 1,509/1,586 statements and 377/434 branch outcomes. |
| `python scripts/evaluate_native_pdfs.py --repeats 1` and `python scripts/evaluate_ocr.py --require-engine` | Both passed with unchanged benchmark counts. |
| `python scripts/audit_dependencies.py constraints-windows-py311.txt` and the same command with `--dev` | Both reported no known Python package vulnerabilities. |
| `python -u scripts/validate_container.py --image bankintel-ai:task204-validation` | Build and smoke passed. UID 10001, head verification, HTTP health 200, production docs 404 and exit 0 passed. |

The image size was 337,161,814 bytes. Its local image ID was `sha256:2aa1ac60702719948771483400d233db40d2f4c47d9a7732eee5b8a64507f300`. The Python dependency and platform constraints files were preserved. CI provisions Tesseract for the required real PostgreSQL round trips and retains the separate network-disabled OCR gate. The 90% all-source gate runs with PostgreSQL. The cross-platform unit and API job retains a 90% database-independent gate.

Both benchmarks also passed in a read-only Linux container with `--network none`. The native benchmark matched all 14 outcomes and 34/34 block orders. The packaged English OCR benchmark reproduced the Windows recognition counts and edit totals, with 13 correct OCR routes, one correct native route, 4/4 native blocks retained and 3/3 reference values found. The runs used the `bankintel-ai:task204-validation` image, read-only mounts for scripts and synthetic fixtures, and a temporary `/tmp` filesystem.

The first Linux test run exposed a platform assumption in an existing OCR fixture test. The Windows environment uses zlib 1.3.1 and the Linux image uses zlib 1.2.13. PDF stream compression and TrueType rasterization can vary across platforms. The portability regression test checks byte-for-byte repeatability within a runtime and compares generated and checked-in page counts, native text and rendered pages. An exact pixel match is required for every page except the Unicode scan, where the observed mean grayscale difference was 0.286% of full scale and the check permits at most 0.4%. Checked-in fixture files and benchmark reference data were preserved.

The first full `--database-service` run revealed that integration modules shared one database. The persistence tests had already applied the new revision when the migration-cycle test began. The service fixture now creates and drops one independently named database per module after verifying the disposable-service marker.

## Linux validation

Validation used Debian Linux and CPython 3.11.18 in a disposable application container with the checked-in Linux constraints, the packaged OCR engine and a disposable PostgreSQL 17 service. The test count on each operating system includes the original 173 tests, 25 new PostgreSQL cases and 9 new artifact unit cases. The full suite ran all 30 database tests on each platform.

| Command | Actual result |
| --- | --- |
| `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .` and `python -m mypy src migrations scripts` | Passed. The Linux test checkout contained 55 formatted files and 39 type-checked source files. |
| `python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | 177 passed, 30 database tests deselected, 92.95% combined coverage. |
| `python -m pytest --database --require-database --database-service --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs` | 207 passed, zero skipped, 93.61% all-source combined coverage. All seven exact fresh-session round trips passed. |
| `python scripts/audit_dependencies.py constraints-linux-py311.txt` and the same command with `--dev` | Both reported no known Python package vulnerabilities and returned exit code 0. |

The Python audits resolved the pinned dependencies on each platform. They cover Python package advisories. OS packages and bundled native libraries are outside this audit scope. The Linux retry exited successfully and removed its disposable Compose database and network.

## Repository checks and changed files

`git diff --check`, the 75 internal Markdown link checks, parsing for all six Mermaid diagrams, and a targeted scan for credential patterns and private artifact paths passed. `.env`, `.venv/` and `artifacts/` are ignored and absent from the tracked files. The Docker build context allowlist excludes `artifacts/`. The application container exposes its existing health endpoints.

| Area | Added | Modified |
| --- | --- | --- |
| Document services | `src/bankintel/documents/artifact_store.py`, `catalog.py`, `extraction_history.py`, `persistence.py`, `persistence_schema.py` | `src/bankintel/documents/validation.py` |
| Migrations and validation | `migrations/versions/0002_document_persistence.py` | `migrations/env.py`, `scripts/validate_container.py` |
| Test and CI | `.coveragerc-unit`, `tests/integration/conftest.py`, `tests/integration/test_document_persistence.py`, `tests/unit/test_artifact_store.py` | `.github/workflows/ci.yml`, `tests/integration/test_postgres.py`, `tests/unit/test_ocr.py` |
| Documentation | `docs/adr/0008-versioned-document-persistence.md`, `docs/architecture/08-document-persistence.md`, `reports/document-persistence-validation.md` | `README.md`, `docs/architecture/04-data-governance.md`, `docs/roadmap.md`, `docs/runbooks/local-development.md`, `docs/technical-debt.md` |

`git status --short --branch --untracked-files=all` reports `Doc-intelligence...origin/Doc-intelligence`, 11 modified files and 13 new untracked files. Work is local and uncommitted. GitHub Actions was not run remotely.
