# Public banking data validation

The real-source inventory and adapter readiness were evaluated separately. Metadata validation covered 81 candidates, nine origin-bound publisher entries, 47 resolved artifact links and eight amendment relationships. Local-use approval, real captures, verified real bank fields, measured PDF extraction and real retrieval each had a denominator of zero. Real-source accuracy and retrieval performance remain unmeasured. The previous Task 401 synthetic corpus remains the controlled financial validation baseline. [Source screening](sbp-corpus-integration.md) · [Synthetic validation](banking-domain-data-validation.md)

## Structured validation

Mandatory fixtures are synthetic. Tests exercise mock HTTP responses, real private content-addressed writes, actual ZIP/XML and CSV parsing, same-origin redirect enforcement, permission and expiry checks, SHA-256 conflicts, independent original-coordinate expectations and revalidation against bytes.

The CSV fixture specifies five outcome states in advance, covering two present values, one missing value, one suppressed value and one ambiguous separator. XLSX scorer expectations specify two coordinates, original value or review state, and the matching unit and period. The formula cache case withheld its numeric result. Separate inputs exercise exact percentages, ratios, counts and a seven-decimal exchange rate. Currency and scale remain explicit, and stock, flow, population, fiscal/calendar, institution reporting basis and revision metadata are separate fields. Assistant-authored fixture judgments provide engineering references.

The observation verifier replays the approved receipt and recreates each observation. Source labels, unit labels, period labels and qualifications must match their reviewed coordinates. Accounting consistency across real institutions awaits comparable source-mapped statements. The readers have bounded CSV and OOXML inputs, as documented in the architecture. Original artifacts, spreadsheet derivatives and approval records stay in private storage. [Pipeline](../docs/architecture/21-real-banking-data-pipeline.md)

## Commands

```text
python -m scripts.sbp_corpus validate
python -m pytest tests/unit/test_public_banking_acquisition.py tests/unit/test_public_banking_tables.py -q
python -m scripts.evaluate_banking_data --out artifacts/task401b-synthetic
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
python scripts/evaluate_native_pdfs.py --repeats 1 --output artifacts/task401b-native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output artifacts/task401b-chunks.json
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output artifacts/task401b-e5.json
python -m pytest tests/embedding_runtime.py -q
python -m pytest tests/reranker_runtime.py -q
python -m pytest tests/generation_runtime.py -q
docker build --tag bankintel-ai:task401b-app .
python -u scripts/validate_container.py --image bankintel-ai:task401b-app --skip-build
git diff --check
```

Linux container testing uses the existing `--database-service` switch for the PostgreSQL suite and ingestion benchmark. Model gates use the existing private E5, MiniLM L6/L12 and Qwen/SmolLM configurations.

## Persistence and hosted validation

Structured observations are private reproducible files. PDF admission reuses the existing catalog and workflows. There is no schema change. The existing migration head is `0005_lexical_retrieval`. GitHub returned no workflow for exact baseline commit `089238c833df9b0f3c3ae594ed501e59d9aa7335` when checked through the repository workflow endpoint and the pull-request workflow lookup. The previously successful Task 309 workflow represents its own baseline. [Task 309 workflow](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46426956260)

## Platform validation results

| Check | Windows x64 | Linux x64 |
| --- | ---: | ---: |
| Python | 3.11.9 | 3.11.18 |
| Database-independent tests | 358 passed | 358 passed |
| Unit branch coverage | 90.60% | 90.68% |
| Full suite | 424 passed | 424 passed |
| Disposable PostgreSQL cases included | 66 | 66 |
| Required skips | 0 | 0 |
| Full application branch coverage | 93.00% | 93.05% |

All 385 baseline tests remain. The 39 new tests pass on both platforms. The metadata validator reports canonical tracked file SHA-256 `d63ec68d9d8abaf24a46ba5840f6e702d934ae925223205ee70b95ba6bda9671`. The Windows and Linux outputs agree. Local requirements, lint, format and type gates passed. Engineering test and metadata scope remains independent of publisher access.

### File inventory

- Created `public_inventory.py`, `public_acquisition.py`, `public_tables.py` and `public_observations.py` under `src/bankintel/banking/`. Added billion scale to its existing quantities.
- Created `scripts/sbp_corpus.py`, `scripts/score_sbp_structured.py` and two offline test modules with names matching `test_public_banking_*.py`.
- Created ADR 0020, architecture 21, the acquisition runbook, both Task 401B reports and the tracked inventory.
- Updated README, the roadmap and the technical debt register.

## Regression and container results

Both platforms passed the existing native PDF, English OCR, durable ingestion and chunking checks. Native extraction matched 14/14 expected outcomes and 9/9 annotated cells. OCR recognized 12/12 expected text pages and preserved 3/3 annotated financial strings. Both disposable ingestion configurations reached nine expected terminal states. The held E5 regression retained Recall@5 of 20/20 and MRR@10 of 0.9167 for its 20 answerable queries. Both platforms passed the pinned E5 (3), MiniLM L6 (3), MiniLM L12 (3), Qwen (1) and SmolLM (1) gates. The Task 401 synthetic evaluator preserved 96/96 outcomes and the canonical manifest digest.

The regular Docker build failed twice with upstream file-transfer timeouts from files.pythonhosted.org. A pinned Windows wheel build succeeded after enabling its normal isolated build backend. Installing that pure-Python wheel over the unchanged Task 401 runtime image and dependency set produced the fallback image with build networking disabled. The non-root smoke test passed as UID/GID 10001, including Alembic checks, HTTP health, production documentation restrictions and graceful API and OCR worker shutdown. A separate --network none run passed English OCR and exercised the metadata validator, synthetic PDF staging, structured intake and standalone scorer. Windows produced the same synthetic PDF and CSV digests and the scorer matched 1/1 values, coordinates and unit/period associations. The first offline smoke invocation found that the standard image had yet to build. The fallback invocation ran successfully.

```text
python -m pip wheel --no-deps --build-constraint constraints-windows-py311.txt --wheel-dir PRIVATE_BUILD_ROOT .
docker build --network none --tag bankintel-ai:task401b-offline PRIVATE_BUILD_ROOT
python -u scripts/validate_container.py --image bankintel-ai:task401b-offline --skip-build
```

The temporary fallback Dockerfile used the standard pinned Python base to install the local wheel with `--no-index --no-deps --target /staging`. It copied the installed package into the existing Task 401 image site-packages and inherited its runtime user. Dependency pins and the repository Dockerfile stayed the same. The persistent development database and named volume were checked before and after validation. Disposable integration and smoke projects used their own storage.

The reference PDF and CSV used by the CLI smoke had SHA-256 `e31793371dbd39839b488d5f4cd1b6074d0fb85e8a8d87651ee7685c36133a16` and `da30272d1bbff6c15672d687ee6feb5201ab06ff609a27e88fd70dc6aa8ab6bf`, respectively. They were synthetic temporary inputs. The inventory's fingerprint identifies metadata only. Real artifacts have no receipts or fingerprints at this boundary.


## Dependency and release checks

The standard PyPI service returned zero known vulnerabilities on both runtime audits, the Windows and Linux development audits after one timeout and retry each, and the embedding audit on both platforms. The first Windows embedding attempt timed out. The bounded twelve-second socket retry passed. The independent OSV provider returned zero known matches across 78 Windows platform pins, 76 Linux platform pins and 16 embedding pins. These scans sent package names and pinned versions.

```text
python scripts/audit_dependencies.py constraints-windows-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
python -m pip_audit --no-deps --timeout 12 -r constraints-embedding-py311.txt
```

The OSV fallback parsed each constraint into a PyPI package/version pair and issued a single HTTPS `/v1/querybatch` request to `api.osv.dev`. The response count matched the number of submitted pairs, and the results were counted per constraint file. The Linux test and audit runner exited successfully after its standard retries.

Local workflow lint, changed-file whitespace and relative documentation links passed. Git exclusions covered dotenv credentials, private captures and weights. No confidential records or real publisher artifacts were captured in this task. The PostgreSQL service and persistent `bankintel_postgres_data` volume remain reachable. The 18 changes are local on `banking-intelligence`, based on `089238c`.

## Task 401C research batch

Task 401C admitted two approved original PDFs and verified both stored byte streams on separate disposable runs. Both originals hit extraction resource limits. The Task 401B results above retain their original scope. [Task 401C validation](sbp-401c-research-batch.md) · [Financial input handoff](sbp-401c-financial-inputs.md)
