# Task 401 banking domain data validation

Task 401 establishes frozen domain contracts and independently specified synthetic validation cases. The measured domain outcomes are data quality checks. The compliance scenarios exercise contract shape, stated terms and provenance. Their authored comparison labels do not measure an automated compliance assessment.

## Inventory and provenance

| Synthetic records | Count |
| --- | ---: |
| Customers | 30 |
| Fiscal reporting periods | 2 |
| Financial statement snapshots | 60 |
| Loan facilities | 36 |
| Regulatory obligations and comparison scenarios | 24 |
| Internal policy requirements | 22 |
| Generated PDFs | 3 |

The generator uses seed `4012026`, schema version 1, generator version `v1` and the fixed timestamp `2026-11-30T00:00:00Z`. The local artifact set carries Internal classification and requires explicit export approval. Per-artifact SHA-256 hashes cover the financial and compliance payloads, references, document descriptions and three PDFs. The fixture author specified expected diagnostics and source references separately before running the evaluator. This was a synthetic engineering annotation exercise.

The financial corpus covers five fictional customer categories, five sectors and five currencies. The 24 fictional comparison scenarios include aligned (3), more restrictive (3), less restrictive (2), missing policy (2), conflicting (2), different applicability (2), different operator (2), unknown dates (2), superseded (2), exceptions (2) and ambiguous review (2). The domains cover onboarding, AML review, credit procedures, reporting, internal review, retention, exception approval and monitoring. These records describe fictional supervisory and institutional requirements.

## Structured financial results

| Observation | Actual result |
| --- | ---: |
| Financial records matching all annotated outcomes | 96/96 |
| Valid statements and facilities | 85/96 |
| Intentionally invalid records correctly identified | 11/11 |
| Accounting equations evaluated with compatible operands | 358 |
| Currency compatibility comparisons | 1,644 |
| Reporting-period compatibility comparisons | 1,572 |
| Dataset and generator version matches on structured source references | 1,758/1,758 |

| Fixture | Expected and observed diagnostic |
| --- | --- |
| statement-06-2026 | Missing total equity |
| statement-07-2026 | Inconsistent total assets in two equations |
| statement-08-2026 | Incompatible revenue currency |
| statement-09-2026 | Incompatible net income period |
| statement-10-2026 | Duplicate cash line |
| statement-12-2026 | Invalid negative capital expenditure |
| facility-13 | Maturity predates origination |
| facility-14 | Borrower identity mismatch |
| facility-15 | Incompatible debt-service period |
| facility-16 | Incompatible outstanding-balance currency |
| facility-17 | Invalid negative outstanding balance |

Valid alternatives include negative net income and equity, high obligations, zero liabilities and zero scheduled debt service. Declining revenue is represented across two consecutive fiscal periods. The evaluator does not compare solvency, risk or compliance.

## Document evidence

The PostgreSQL integration registers all three PDFs and uses the existing durable queue, extraction worker processor, explicit extraction-run selection, chunking and lexical publication. It rechecks the original artifact bytes and scopes each selected source. The native Marlow fixture binds the literal `GBP 2,501.25` in physical page 1, row 1, column 1, with the `GBP` unit and `FY-2026` period label. The correctly attributed exact amount matches its separately specified structured counterpart. The OCR fixture verifies the original procedure span and OCR method, while the Internal qualified financial row is withheld and excluded from the Public scope. Mutated values, mismatched runs and mismatched authorized scope fail closed.

## Reproduction

Use Python 3.11 with the project's platform-specific pins and an approved offline English Tesseract installation for PostgreSQL evidence tests. Keep emitted files in a private ignored directory. [Local runbook](../docs/runbooks/local-development.md)

```text
python -m scripts.evaluate_banking_data --out artifacts/task401
python -m pytest tests/integration/test_banking_document_evidence.py --database --require-database -q
```

The canonical manifest SHA-256 is recorded in the evaluator output, together with its individual artifact hashes. The local evaluator performs no network requests, needs no model artifacts or database, and does not export results to an external destination. The PDF test requires disposable PostgreSQL 17 with pgvector and the existing mandatory OCR setup.

[Architecture and Task 402 input handoff](../docs/architecture/20-banking-domain-foundation.md) · [Persistence decision](../docs/adr/0019-banking-domain-contracts.md)


## Replay fingerprints

Windows and Linux produced identical bytes for all seven payloads, the manifest and the machine-readable validation report. The network-disabled non-root application container reproduced the canonical manifest digest.

| Record | SHA-256 |
| --- | --- |
| Canonical manifest encoding | `e89f420dd2b1f61dd2cd4e2ea5089cc59165278810bbf14214fe4e2c98390c67` |
| `manifest.json` file bytes | `fc1136fa526700ac5c82f6e66bb694a9b485e3bfcb746386ac815cc67a840f5a` |
| `validation.json` file bytes | `0f95381823abb44b711b7157bc2b4086298fd646d82e2d0ed1228d2d8efb94ab` |

The canonical encoding uses sorted, compact ASCII JSON. File fingerprints include indentation and a trailing newline. The manifest lists the per-payload hashes.


## Engineering validation commands

Run these with the repository's pinned platform-specific development environment and configured local OCR. Linux in the validation container adds `--database-service` to PostgreSQL pytest and ingestion benchmark commands and uses a temporary PostgreSQL service with the disposable marker. The Windows pytest fixture allocates independent temporary PostgreSQL instances.

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m alembic heads
python -m alembic current
python -m alembic history
python -m scripts.benchmark_ingestion
python scripts/evaluate_native_pdfs.py --repeats 1 --output artifacts/task401/native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output artifacts/task401/chunks.json
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output artifacts/task401/e5.json
python -m pytest tests/embedding_runtime.py -q
python -m pytest tests/reranker_runtime.py -q
python -m pytest tests/generation_runtime.py -q
python scripts/audit_dependencies.py constraints-windows-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build --tag bankintel-ai:task401-app .
python -u scripts/validate_container.py --image bankintel-ai:task401-app --skip-build
actionlint
git diff --check
```

Use `BANKINTEL_MODEL_ROOT` with `BANKINTEL_EMBEDDING_MODEL=e5` for the E5 gate, and the approved reranker artifact root with `BANKINTEL_RERANKER=minilm-l6` and `minilm-l12` for the two reranker runs. Set `BANKINTEL_GENERATION_ROOT` to the verified native runtime and model bundle with `BANKINTEL_GENERATION_MODEL=qwen` and `smollm` for the generation runs. The network-disabled application image repeated the corpus and OCR evaluators with repository scripts and applicable synthetic inputs mounted read-only.

The existing Alembic head is `0005_lexical_retrieval`. The domain records use validated in-memory replay. The development database remained reachable at the existing head with its persistent named volume. Local documentation links and change whitespace were checked, including newly created files. Git and Docker ignore rules exclude credentials, generated fixtures and model files from version control and build inputs.


## Platform results

| Validation | Windows x64 | Linux x64 |
| --- | ---: | ---: |
| Python | 3.11.9 | 3.11.18 |
| Database-independent tests | 319 passed | 319 passed |
| Database-independent branch coverage | 90.27% | 90.35% |
| Full suite | 385 passed | 385 passed |
| Disposable PostgreSQL cases included in full suite | 66 | 66 |
| Required skips | 0 | 0 |
| Full application branch coverage | 92.94% | 92.97% |

The suite preserves the 370 historical tests and adds 14 unit cases and one disposable PostgreSQL integration case. Existing persistence, retrieval, reranking, generation-boundary and migration regressions passed within the suite. The production-style container smoke passed as UID/GID 10001, with healthy database and HTTP endpoints, production documentation restrictions and graceful API and OCR worker shutdown. The corpus and OCR gates also passed with container networking disabled.

All seven hosted CI jobs passed on baseline commit `066b319d748914699fe986f0f1d919450688dd5f`. Task 401 is a local working tree. Candidate-specific hosted validation awaits a published revision. Local workflow syntax passed `actionlint`. [GitHub Actions baseline run](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46426956260)

## Scope of the results

The financial annotations are per-record. A consolidated ledger reconciliation across facility balances and financial statements requires its own evidence and rules. The document integration covers one supported monetary cell, one OCR procedure span and one qualified table holdback. The Phase 3 limitations still govern document-derived evidence. Task 402 receives typed financial inputs and source references, with calculation definitions and policy approval as separate work.


## Existing regression checks

| Check | Windows and Linux result |
| --- | --- |
| Native PDF evaluator | 14/14 expected outcomes, 34/34 ordered source blocks and 9/9 reference table cells |
| Required English OCR evaluator | 12/12 text pages recognized, 11/12 exact text pages, 3/3 original financial strings and zero routing misses or false routes |
| Durable ingestion benchmark | Both delivery modes matched all nine expected terminal outcomes, with one expected invalid-file failure and one recovered retry per mode |
| Fixed, recursive and structure-aware chunk evaluators | All three strategies completed on both platforms |
| E5 model gate and held regression | 3/3 runtime checks per platform. Recall@5 was 20/20 answerable queries and MRR@10 was 0.9167 on the same 20. The suite included two additional unanswerable queries. |
| MiniLM L6 and L12 model gates | 3/3 checks per model per platform |
| Qwen and SmolLM CPU generation gates | 1/1 check per model per platform |
| Application container | Build, non-root smoke and offline OCR passed |

The initial targeted PostgreSQL run lost the OCR environment because of the test suite's per-test isolation. Reusing the existing session-scoped OCR fixture resolved it. An initial offline OCR invocation omitted its fixture mount. The replay with the synthetic fixture mounted passed. The production code and evidence rules remained the same during those retries.

## Change inventory

- Created the 11 modules in `src/bankintel/banking/`.
- Created `scripts/banking_financial_corpus.py`, `scripts/banking_compliance_corpus.py`, `scripts/banking_reference.py` and `scripts/evaluate_banking_data.py`.
- Created `tests/unit/test_banking_domain.py` and `tests/integration/test_banking_document_evidence.py`.
- Added this report, ADR 0019 and architecture 20. Updated README, CHANGELOG, roadmap, the local-development runbook and technical debt.


## Dependency audits

The repository's default PyPI audit timed out resolving or querying package metadata. Windows runtime and development resolution completed successfully on retry with the OSV advisory service, returning zero known matches across 33 runtime packages and 74 development packages. Direct OSV scans covered all 78 Windows, 76 Linux and 16 embedding pins, with zero matches. A separate OSV batch query returned zero matches for the same exact versions. Scanning the complete Linux constraints covered the runtime and development pins after the normal Linux audit stopped during its PyPI retries. The Windows and Linux pinned environments passed `pip check`.

```text
python -m pip_audit --strict --disable-pip --no-deps --timeout 10 --vulnerability-service osv --requirement constraints-windows-py311.txt --format json --output audit-osv-windows.json
python -m pip_audit --strict --disable-pip --no-deps --timeout 10 --vulnerability-service osv --requirement constraints-linux-py311.txt --format json --output audit-osv-linux.json
python -m pip_audit --strict --disable-pip --no-deps --timeout 10 --vulnerability-service osv --requirement constraints-embedding-py311.txt
```

The Windows scoped retries preserved the repository's pinned resolution command and added `--vulnerability-service osv --timeout 10` to its advisory command. The fallback uses the existing exact versions and requirements with no dependency changes.
