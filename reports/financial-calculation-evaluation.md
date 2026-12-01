# Task 402 deterministic financial ratio evaluation

The governed synthetic evaluation matched all 660 expected outcomes. Eight v1 formulas produced 290 ratios. All computed Decimal values and their separately rounded display values matched the reference. The other 370 requests produced the expected non-numeric outcomes. Task 401C-R did not release real SBP operands that qualify for these calculations. [Field inventory and conventions](../docs/architecture/22-financial-calculation-engine.md) · [Real evidence handoff](sbp-401c-financial-inputs.md)

## Reference workload

The evaluator uses the existing seed-4012026 synthetic corpus with 30 fictional customers and 60 statements over two aligned fiscal years. It evaluates the 11 requested formula identities against each statement. It supplies an explicitly selected prior statement only in the second year. Facility schedules are tested separately. The input series mixes eligible business accounts with individual accounts, invalid statements and nonpositive equity.

Formula and outcome expectations are declared independently in the evaluator. Expected values use exact rational arithmetic, independent integer ties-to-even rounding to 50 significant digits, and a separate cents-style display rounding step. The reference uses the original fixture amounts and its own scale factors. It uses the Task 401 authored fixture inventory for structurally invalid records. No independent banking-domain reviewer reviewed these synthetic judgments.

| Formula identity | Calculated | Unavailable | Incompatible | Not meaningful |
| --- | ---: | ---: | ---: | ---: |
| Debt service coverage | 0 | 60 | 0 | 0 |
| Debt to income | 0 | 60 | 0 | 0 |
| Debt to equity | 39 | 13 | 4 | 4 |
| Current ratio | 43 | 12 | 5 | 0 |
| Quick ratio | 0 | 60 | 0 | 0 |
| Operating-income interest coverage | 43 | 12 | 5 | 0 |
| Gross profit margin | 43 | 12 | 5 | 0 |
| Net profit margin | 43 | 12 | 5 | 0 |
| Operating cash flow ratio | 43 | 12 | 5 | 0 |
| Return on average assets | 19 | 36 | 5 | 0 |
| Return on average equity | 17 | 37 | 4 | 2 |
| **All requests** | **290** | **326** | **38** | **6** |

296 requests passed selection and structural evidence checks, including six non-meaningful equity cases. The corpus sweep produced zero undefined and zero review-required outcomes. Focused tests exercise both states, plus missing inputs, dates, currency, negative values, maximum monetary precision, unavailable sources, evidence restrictions and incompatible revisions.

| Validation | Agreement |
| --- | ---: |
| Outcome | 660/660 |
| Exact Decimal calculation | 290/290 |
| Terminating and nonterminating results | 89/89 exact terminating values, 201/201 at the defined precision |
| Exact two-place display expectation | 290/290 |
| Expected non-numeric result | 370/370 |
| Declared currency and reporting period | 660/660 each |
| Operand scale and exact source attribution | 630/630 each |
| Deterministic replay and serialized round trip | 660/660 each |

The expected-result corpus covers deterministic engineering behavior. The measures describe arithmetic, admission and reproducibility.

## Cross-platform replay and performance

Both hosts produced canonical SHA-256 `35d4e226be7473fac3b1ded1a1a1f70a5d80db43a82ffa830c066f0099e12783` over all 660 calculation result payloads. The hash includes audit records and excludes timing and environment metadata. The committed Task 401 input generator and the explicit arithmetic policy make the workload reproducible.

| Single-host benchmark | Windows x64, Python 3.11.9 | Linux x64, Python 3.11.18 |
| --- | ---: | ---: |
| Median single request | 2.321 ms | 0.956 ms |
| 660-request batch | 1.415 s | 0.655 s |
| Requests per second in the batch | 466 | 1,007 |
| Median standalone statement validation | 1.272 ms | 0.480 ms |
| Median audit record JSON serialization | 0.137 ms | 0.067 ms |
| Peak traced Python allocations during streaming calculation | 157,288 bytes | 133,576 bytes |

Windows ran on the Intel Core i7-8550U development laptop with approximately 16 GiB RAM. Linux ran on the same machine in a Debian container under Docker Desktop WSL2. Timings reflect individual local runs under concurrent activity. Peak means traced Python allocations for the streaming loop and excludes interpreter startup, previously built fixtures and process RSS.

## Evidence and obligation controls

The PDF regression uses a fictional native statement cell through PostgreSQL-backed extraction history, lexical retrieval and authoritative reconstruction. The bank adapter requires the selected exact entity, field and period cell. The scope verifier checks the evidence before the adapter returns an amount. The calculation separately requires an exact server-owned snapshot grant. The CSV regression exercises offline replay, exact coordinate mapping, source unit normalization, and rejection of a provisional observation.

Facility tests subtotal the selected scheduled principal and interest independently and preserve the exact facility revisions and components. They check duplicate selection, currency, period, access and missing obligations. The subtotal does not supply a DSCR or DTI denominator for the whole borrower. Those formulas remain unavailable, as does quick ratio.

## Task 401C-R diagnostic incident

The historical extraction report records that a local PDF header diagnostic printed publisher excerpts into the task session output. The output included contextual headers, financial line text and original numeric literals. This establishes that source material entered the assistant task session. Whether any further recipients, service retention or replication were involved remains unverified. The existing permissions covered attributed, private noncommercial research with retention until 30 November 2027. Redistribution required separate rights review.

Task 402 uses synthetic fixtures and performs no publisher capture. The calculation diagnostic exposes registered formula ID, outcome status and stable code only. The default result and operand representations redact subjects, exact values, input snapshots and source references. The offline evaluator prints aggregate counts, identities and timing metadata. Exact audit records remain under explicit caller access. Regression tests exercise redacted failure records, metadata-only diagnostics and provenance on authorized records. The historical incident report was preserved. [Task 401C-R record](large-financial-document-extraction.md)

## Reproduction

```text
python -m scripts.evaluate_financial_calculations --measure --output PRIVATE_RATIO_REPORT.json
python -m scripts.evaluate_banking_data --out PRIVATE_BANKING_OUTPUT
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python scripts/evaluate_native_pdfs.py --repeats 1 --output PRIVATE_NATIVE_JSON
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output PRIVATE_CHUNK_JSON
python -m scripts.benchmark_ingestion
python -m pytest -q tests/embedding_runtime.py
python -m scripts.evaluate_embeddings --model e5 --root LOCAL_E5_ROOT --split held --output PRIVATE_E5_JSON
python -m pytest -q tests/reranker_runtime.py
python -m pytest -q tests/generation_runtime.py
python scripts/audit_dependencies.py constraints-windows-py311.txt --output PRIVATE_RUNTIME_AUDIT
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev --output PRIVATE_DEV_AUDIT
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build --pull=false --tag bankintel-ai:task402 .
python -u scripts/validate_container.py --image bankintel-ai:task402 --skip-build
docker build --network none --tag bankintel-ai:task402-verified PRIVATE_BUILD_CONTEXT
python -u scripts/validate_container.py --image bankintel-ai:task402-verified --skip-build
python -m alembic history
python -m alembic current
git diff --check
```

The Linux full suite uses `--database-service` and a disposable PostgreSQL 17/pgvector service. Synthetic inputs and raw calculation results stay in approved local paths. [Local runbook](../docs/runbooks/local-development.md)

| Engineering gate | Windows | Linux |
| --- | ---: | ---: |
| Database-independent tests | 409 passed | 409 passed |
| Unit branch coverage | 90.74% | 90.58% |
| Full suite | 476 passed | 476 passed |
| PostgreSQL cases | 67 passed | 67 passed |
| Required skips | 0 | 0 |
| Full application branch coverage | 92.78% | 92.63% |
| Full suite wall time | 285.49 s | 172.32 s |

The new tests add 23 cases and extend the existing PostgreSQL banking evidence case. Package checks, Ruff, formatting, MyPy and the inventory checks passed on both platforms.

Windows passed the native, required OCR, chunking, durable ingestion, held E5, MiniLM L6 and L12, and Qwen and SmolLM checks using the pinned local models. Both ingestion worker-count arms reached nine expected terminal jobs, with one expected invalid-file failure and one recovered retry each. The Windows synthetic banking report matched all 96 expected record outcomes. The original Phase 3 scopes and verifier regressions remain part of the required PostgreSQL suite.

Network-disabled Linux containers passed the deterministic evaluator, native PDF, required OCR and chunking checks. A separate Linux E5 probe returned a normalized 384-dimensional embedding using the pinned revision `ffb93f3bd4047442299a41ebb6fa998a38507c52`. The standalone MiniLM and generation gates ran on Windows.

The first synthetic PDF fixture lacked an explicit parsed table header. The next fixture used a heading style that made the layout require review. Both were withheld by the evidence controls. The final synthetic fixture has a supported heading and bold table header and passed the actual PostgreSQL evidence check. An intermediate lint run also caught a long line, which the formatter corrected.

The Windows runtime, development, and embedding dependency audits returned zero known matches. A separate OSV scan reported zero matches across the 78 Windows, 76 Linux and 16 embedding pins. The standard Docker build passed and its non-root smoke check returned HTTP 200 for liveness and readiness, HTTP 404 for production documentation, and a clean shutdown. The final image uses the standard image as its base and copies only the current banking Python modules into the installed package. Its offline build and separate smoke passed.

Alembic head is `0006_reviewed_pdf_ranges`. The read-only development check returned `0005_lexical_retrieval` and verified the existing `bankintel_postgres_data` volume. No persistent data migration was performed. The exact hosted workflow lookup for baseline `69f8500bcacdc564b06e2659aee72a94c6b02bf8` returned zero runs. Task 402 changes remain uncommitted on `banking-intelligence`. Hosted validation therefore remains unavailable for this candidate.

The engine returns in-memory audit records. There is no calculation migration. Future consumers must preserve scope, exact versions, reporting windows, formula conventions and non-numeric states. [Decision record](../docs/adr/0022-deterministic-financial-calculations.md) · [Task 406 and tool handoff](../docs/architecture/22-financial-calculation-engine.md#risk-and-tool-handoff)

## Change inventory

- Added `calculation_engine.py`, `ratio_formulas.py`, `ratio_contracts.py`, `ratio_eligibility.py` and `scheduled_obligations.py` under `src/bankintel/banking`. Extended the existing evidence and statement validation modules.
- Added `scripts/evaluate_financial_calculations.py` and `tests/unit/test_financial_calculations.py`. Extended the structured-source unit test module and the disposable PostgreSQL banking evidence test.
- Added ADR 0022, the financial calculation architecture, and this report. Updated the README, roadmap, technical debt register and development runbook.

All 18 changed files are unstaged. Git whitespace, local documentation links and the exclusions for credentials, private artifacts and model files were checked. Work stopped at Task 402.
