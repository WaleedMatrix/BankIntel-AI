# Task 401C-R bounded financial PDF extraction

The Windows pilot processed all 252 original pages across the two SBP editions. The 39-page Banks chapter completed native extraction. The 213-page full report was partial because the parser could not establish financial table structure on 22 pages. Linux reproduced the Banks result. The Linux full-report run retained native text on 175 pages and recorded time limits for the remaining 38. Both editions require evidence review. The pilot admitted zero financial observations and published zero real indexes. [Acquisition and stock-limit history](sbp-401c-research-batch.md) · [Financial input inventory](sbp-401c-financial-inputs.md)

## Approved originals

Both originals replayed offline against the version-bound acquisition approval and stored receipt. The report used the already acquired bytes. The named operator and retention owner are `bankintel-project-owner`. The original approvals expire on 30 November 2027. Extraction remains private, attributed research. The Banks chapter approval includes local E5 if evidence is eligible. The full report approval covers extraction only. The extraction pipeline made no publisher downloads or external inference calls. One header diagnostic printed source excerpts into the task session output. The project reports contain aggregate measurements and source metadata. [Private acquisition workflow](../docs/runbooks/sbp-data-acquisition.md)

| Version | Physical pages | Bytes | SHA-256 | Approval reference |
| --- | ---: | ---: | --- | --- |
| `sbp/fsafs-2023-banks/publisher-listing-1` | 39 | 801,530 | `33c24f75e1434fc5ada67483ba6a8464f62dde70857501cea95e008c76db56b5` | `401c-batch-fsafs-2023-banks` |
| `sbp/fsafs-2023/publisher-listing-1` | 213 | 2,056,187 | `914c5bb1b5de98df8f4675c790ada2d424d5156cf588a01010758f3940770860` | `401c-batch-fsafs-2023` |

The edition identity, exact official artifact links, final URLs and 30 November 2026 capture timestamps remain in the existing receipt inventory. [Publication listing](https://www.sbp.org.pk/our-operations/publications/financial-statement-analysis-of-financial-sector/415/financial-statement-analysis-of-financial-sector-2019-2023) · [Receipt and source metadata](sbp-401c-batch-inventory.json)

## Root cause and batch sizing

The stock worker counts physical pages while enumerating the page tree and stops above 100. It calls pdfplumber to materialize page layout, then sums the lengths of the grouped page objects. The counts cover parser-level elements such as characters, lines, rectangles and images. They do not count distinct PDF indirect object identities or the bytes needed to decode streams. The stock worker limits pages to 12,000 elements each and the single process to 100,000 cumulative elements and 15 seconds. A stock page/object/time limit terminates that native attempt, while an unreadable individual page can yield partial output in ordinary parsing. Its parent owns subprocess termination. Linux enforces the stock 768 MiB address-space limit. The stock Windows path retains its prior behavior.

On Windows, an in-process refactoring-free comparison profiled materialization, text extraction and table/layout work on the first 20 physical pages of each verified original. The sample grouped the same measured work at 5, 10 and 20 pages. These are grouped stage times from one parser initialization per source, prior to adding subprocess startup, response serialization and repeated page-tree enumeration. The selected five-page production-size experiment below measures the complete overhead.

| Original | Page-tree initialization | Layout materialization | Text | Table and layout extraction | Slowest 5 / 10 / 20 page group | Elements in first 20 |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| Banks | 0.03 s | 9.94 s | 1.01 s | 1.02 s | 3.90 / 7.57 / 11.96 s | 100,861 |
| Full report | 0.40 s | 9.99 s | 0.98 s | 1.38 s | 4.56 / 7.24 / 12.35 s | 81,528 |

The measured layout-materialization stage dominated sample cost. Table detection and text extraction added separate work. Five pages leave room under the fixed 15-second deadline for startup and for pages beyond this sample. The largest five-page group held 27,453 elements in that sample. The 55,000 batch ceiling provides room above those measurements while rejecting dense groups. Extrapolating 100,861 elements over the 213-page report at that sampled Banks rate gives approximately 1.07 million, below the 1.4 million document budget. The measured full report consumed 691,235. The larger cap, 420-second dispatch ceiling and 768 MiB per-child memory bound remain provisional limits for this exact reviewed path. [ADR and alternatives](../docs/adr/0021-bounded-large-document-extraction.md) · [Exact caps](../docs/architecture/06-pdf-extraction-pipeline.md)

## Windows extraction results

The Banks experiment ran first in a disposable PostgreSQL database through admission, durable ingestion, transactional finalization and exact sealed-run reconstruction. The full report used a separate disposable database. The review flags stayed on the resulting runs. Results below are from the primary Windows run. No pages were omitted.

| Measurement | Banks chapter | Full report |
| --- | ---: | ---: |
| Original physical pages with assessments and extracted native text | 39/39 | 213/213 |
| Failed pages | 0 | 0 |
| Pages with extraction errors | 0 | 22 |
| Pages counted as layout review or review-required by the evaluator | 9 | 14 |
| Native blocks | 2,359 | 15,295 |
| Table candidates / cells | 0 / 0 | 4 / 720 |
| Eligible tables | 0 | 0 |
| OCR routed or recognized | 0 | 0 |
| Batches / physical pages in final batch | 8 / 4 | 43 / 3 |
| Charged elements | 203,337 | 691,235 |
| Batch min / median / max | 4.88 / 5.91 / 6.70 s | 2.33 / 3.80 / 9.89 s |
| Repeated initialization | 0.59 s | 14.74 s |
| Layout / text / table and elements | 27.47 / 2.59 / 2.95 s | 87.41 / 7.98 / 9.92 s |
| Runner processing duration | 47.14 s | 189.11 s |
| Peak child working set | 59.3 MiB | 59.9 MiB |
| Combined response sizes | 1,043,286 bytes | 3,976,623 bytes |
| Timeouts and limit-triggered failures | 0 | 0 |
| Sealed extraction status | Complete with review flags | Partial |

Full-report layout warnings affect physical pages 191–207 and 209–213. Both documents have unsupported-feature and layout review flags. Structure stays page-local for tables. Running headers and section sequencing are reconciled across the document, while later pages cannot inherit sections across missing or unresolved assessments. The parser preserves original physical page numbers and geometry. Synthetic coverage checks compare a genuine later-range result against the ordinary native extraction result, including printed labels and original normalized regions. The current profile cannot prove continued rows, footnote scope or cross-page currency and period associations. The full-report table candidates therefore remain uncertain.

The primary Windows run used Windows 11 Pro 10.0.26300 and an Intel Core i7-8550U host with approximately 16 GiB of RAM. The Linux run uses a Debian container under the same host's Docker Desktop WSL2 kernel `6.18.58.1-microsoft-standard-WSL2`, with eight visible CPUs and approximately 7.66 GiB assigned to the Docker environment. These are local runs under varying concurrent workloads.

## Linux extraction results

The Linux runs used Python 3.11.18, original bytes on a read-only mount and an internal-only Docker network for disposable PostgreSQL. Both sealed runs maintained the complete ordered original page inventory.

| Measurement | Banks chapter | Full report |
| --- | ---: | ---: |
| Assessed original pages | 39/39 | 213/213 |
| Pages yielding native text | 39 | 175 |
| Failed or unprocessed pages | 0 | 38 |
| Native blocks | 2,359 | 13,881 |
| Table candidates and OCR pages | 0 | 0 |
| Batches launched / planned | 8/8 | 39/43 |
| Observed / charged layout elements | 203,337 / 203,337 | 576,178 / 796,178 |
| Batch min / median / max | 3.85 / 4.35 / 4.90 s | 3.78 / 10.82 / 15.06 s |
| Initialization / layout / text / table and elements | 0.38 / 17.51 / 1.81 / 1.82 s | 26.91 / 157.63 / 13.65 / 14.81 s |
| Runner processing duration | 35.71 s | 425.47 s |
| Peak child RSS | 121.3 MiB | 122.2 MiB |
| Combined response sizes | 1,043,307 bytes | 3,356,037 bytes |
| Sealed status | Complete with review flags | Partial with time-limit flags |

The full-report batches starting at physical pages 21, 31, 36 and 191 timed out. The original pages 196–213 were unprocessed after the dispatch deadline. All 38 unavailable pages have explicit time-limit assessments. The 425.47-second measurement includes reconciliation after the initial implementation's 420-second dispatch cutoff. The final profile reserves 15 seconds of its 420-second deadline for reconciliation and rejects a result assembled past that deadline. Child timeouts terminate subprocesses. Parent reconciliation checks the deadline cooperatively between pages. The pilot does not establish the performance of a quiet Linux host.

## Source-coordinate validation and retrieval disposition

A separate read of the immutable Banks original used PDFium text geometry to locate the printed institution heading, row label, year column, unit label and numeric character bounds. The sample covers physical pages 11, 17, 25, 28, 30 and 35. It covers total assets, total liabilities and deposits for 2019 and 2023 across six institutions. The original uses thousand rupees on the sampled pages. The private references retain exact numeral strings, decimal values, physical pages, row labels, year column positions, and original normalized bounds. The pilot did not adjudicate material qualifications, and the references have no independent human review.

| Measurement | Banks chapter |
| --- | ---: |
| Reference cells placed on the original grid | 36/36 |
| Exact original numeric strings in same-page native text | 36/36 |
| Exact strings in native blocks with matching physical page and overlapping original bounds | 36/36 |
| Eligible parsed cells with verified row, column, year, currency and scale | 0/36 |
| Accepted / withheld observations | 0 / 36 |

The block check compares literal presence and bounding containment with a 0.006 normalized coordinate tolerance. Original references establish the intended coordinate. The application emitted no typed bank tables, so parser row, column and year association accuracy are unmeasured. The four full-report table candidates and all 720 candidate cells remain withheld. They were outside the Banks-only coordinate sample.

The Banks rerun checked the sealed run with the existing evidence policy and received `review_required`. Trusted human review confirmation stayed unset. The full report is partial and also lacks local embedding permission. There were zero eligible derivatives to chunk, zero E5 segments and zero published generations. The private smoke inventory contains 20 queries, including 17 with independently located source pages and three absence controls. Zero reached real retrieval or generation. Recall@1, Recall@5, MRR@10, citation coverage, and unauthorized-candidate rates are unmeasured. The application review policy remains unchanged.

For Task 402, the 30 synthetic borrowers, 60 versioned statements and 36 facilities remain the governed inputs. The complete eligible synthetic snapshots supply the base line items for gross and net margins, debt-to-equity, current ratio and interest coverage, subject to calculation conventions. Quick assets, directly available debt-service cash and individual income still lack sufficient compatible evidence. There are zero verified real institution-level observations and zero normalized real sector-level indicators. Keep real bank-statement leads separate from commercial-borrower inputs. [Financial input inventory](sbp-401c-financial-inputs.md)

## Reproduction and retention

```text
python -m scripts.sbp_corpus replay --approval BANKS_APPROVAL --root PRIVATE_STAGING
python -m scripts.sbp_corpus replay --approval FULL_APPROVAL --root PRIVATE_STAGING
python -m alembic upgrade head
python -m scripts.evaluate_large_financial_pdf --approval BANKS_APPROVAL --staging PRIVATE_STAGING --private-root PRIVATE_BANKS_RUN
python -m scripts.evaluate_large_financial_pdf --approval FULL_APPROVAL --staging PRIVATE_STAGING --private-root PRIVATE_FULL_RUN
```

Apply the migration and run each experiment on a fresh PostgreSQL instance with `bankintel.disposable=on`. These commands consume the original approved `pdf-case` files. `--retain-private-run` optionally preserves the whole sealed extraction in the private run root for local checking. The developer retained only the Banks run for the coordinate comparison. Raw reports, extraction snapshots, exact literals, annotations and any future approved embeddings inherit the approval restrictions and deadline. The designated owner retains review and disposition responsibility. The parser creates no rewritten page artifacts. [Acquisition runbook](../docs/runbooks/sbp-data-acquisition.md)

## Engineering validation commands

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m alembic history
python -m alembic current
python -m scripts.sbp_corpus validate
python -m scripts.evaluate_banking_data --out PRIVATE_METRICS
python scripts/evaluate_native_pdfs.py --repeats 1 --output PRIVATE_NATIVE_JSON
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output PRIVATE_CHUNK_JSON
python -m scripts.benchmark_ingestion
python -m pytest -q tests/embedding_runtime.py
python -m scripts.evaluate_embeddings --model e5 --root LOCAL_E5_ROOT --split held --output PRIVATE_E5_JSON
python -m scripts.evaluate_retrieval --model-root LOCAL_E5_ROOT --artifact-root PRIVATE_ARTIFACTS --split held --selected-profile english-field --output PRIVATE_RETRIEVAL_JSON
python -m pytest -q tests/reranker_runtime.py
python -m pytest -q tests/generation_runtime.py
python scripts/audit_dependencies.py constraints-windows-py311.txt --output PRIVATE_RUNTIME_AUDIT
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev --output PRIVATE_DEV_AUDIT
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build --no-cache --pull=false --tag bankintel-ai:task401cr-verified .
python scripts/validate_container.py --image bankintel-ai:task401cr-verified --skip-build
git diff --check
```

The Linux full suite also passes `--database-service` against a marked disposable PostgreSQL 17/pgvector service. The migration test exercises the full chain and a separate downgrade from `0006_reviewed_pdf_ranges` to `0005_lexical_retrieval`. Ordinary CI remains synthetic. The original files, annotation text, private extraction result, private metrics and model weights remained excluded from Git.

| Gate | Windows | Linux |
| --- | ---: | ---: |
| Unit tests | 386 passed | 386 passed |
| Unit coverage | 90.25% | 90.08% |
| Full test suite | 453 passed | 453 passed |
| PostgreSQL integration cases | 67 passed | 67 passed |
| Full-suite skips | 0 | 0 |
| Full suite coverage | 92.66% | 92.52% |
| Full suite wall time | 266.65 s | 158.52 s |

The task added 24 unit cases and one PostgreSQL integration case. Both environments passed package, Ruff, format, MyPy, inventory and coverage checks. Early unit runs measured 89.78% on Windows and 89.88% on Linux in separate iterations. Additional limit and reconciliation tests brought both environments above the original coverage thresholds.

| Regression | Observed outcome |
| --- | --- |
| Native PDF | 14/14 expected extraction outcomes, 34/34 blocks attributed to the correct page, 9/9 expected table cells |
| English OCR | 13 correct OCR routes and one correct native route, zero false routes, 12/12 recognition pages, 3/3 numeric controls |
| Durable ingestion | 9/9 terminal jobs in each worker-slot arm, one expected invalid job, one recovered retry, zero lost or duplicate runs |
| Chunking | Fixed, recursive and structure-aware evaluations completed |
| Synthetic banking and structured provenance | 96/96 expected records and 1,758/1,758 structured provenance checks |
| Genuine model gates | Three E5 tests, three MiniLM-L6 tests and one Qwen test passed |
| Network-disabled Linux E5 | Official pinned revision `ffb93f3bd4047442299a41ebb6fa998a38507c52` returned a normalized 384-dimensional embedding |
| Synthetic E5 and retrieval evaluation | Held-out embedding benchmark passed. Disposable PostgreSQL retrieval benchmark completed 22 held-out queries for E5 and both lexical profiles. |

The first synthetic retrieval invocation correctly refused the ordinary environment. The retry used a marked disposable database and the previously selected lexical profile. The first Linux type check exposed Windows-only ctypes types. A platform guard resolved it. The first standard smoke test exposed the hardcoded previous migration head in the smoke script. The script now checks the new exact head.

The standard build passed with `--no-cache` using the pinned base image. The resulting image ID was `sha256:9c856e77af396bf21b863e15bba343886f296273955174a3763da9c67f66cd64`. The separate smoke run passed at UID 10001 and verified migration head, OCR worker startup and shutdown, HTTP 200 liveness/readiness, and HTTP 404 for production docs and OpenAPI. The earlier standard build reused the cached OCR system layer. Its smoke rerun also passed after the migration assertion update. Linux standalone native, OCR and chunking commands ran in the new runtime with network disabled.

Local runtime, development and embedding dependency audits returned zero known vulnerability matches. A separate OSV query returned zero matches for 78 Windows, 76 Linux and 16 embedding constraints. The started commit was `961e32b6de260b337ad558cc985c7f12da523bb4` on `banking-intelligence`. The exact-commit hosted Actions query returned zero runs. There is no committed candidate for this task. The development database and existing volume were checked read-only and stayed at `0005_lexical_retrieval`.

## Changed files

| Area | Created | Modified |
| --- | --- | --- |
| Extraction | `src/bankintel/documents/{large_pdf,pdf_range_worker,pdf_ranges,pdf_windows_limits}.py` | `src/bankintel/documents/{extraction,extraction_history,ingestion_contracts,ingestion_processor,pdf,pdf_worker,persistence_schema}.py` |
| Evaluation and smoke | `scripts/evaluate_large_financial_pdf.py` | `scripts/{evaluate_public_documents,validate_container}.py` |
| Database and tests | `migrations/versions/0006_reviewed_pdf_ranges.py`, `tests/unit/test_reviewed_pdf_ranges.py` | `tests/integration/{test_ingestion,test_postgres}.py` |
| Documentation | This report and ADR 0021 | Extraction architecture, ingestion lifecycle architecture, both local acquisition and development runbooks, roadmap, technical debt, and the earlier acquisition and financial input reports |

The 28 changed files remain unstaged on `banking-intelligence`. Git whitespace, local documentation links and restricted-file exclusions were checked. The task stopped at 401C-R.
