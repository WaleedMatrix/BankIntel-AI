
# Document intelligence hardening validation

Task 207 hardens extraction classification, retry policy and internal evidence eligibility. It preserves the earlier [Task 206 baseline](phase-02-document-intelligence-validation.md). The starting branch was `Rag` at `f5ab32adf9f985e13884ce796fb9c63d50822cff`.

## Root causes and changes

| Defect | Reproduction and cause | Corrected behavior |
| --- | --- | --- |
| H.8 complete without tables | The synthetic expected-table case reported complete with text and no table. The ruled-table detector can miss borderless grids without emitting a table error. The result contract uses nonempty blocks and zero errors for complete, which gives no assurance about essential unobserved content. | A trusted request can name required physical pages. Final assembly flags a missing or uncertain expected table with `table_required` and `table_structure_uncertain`, retains all existing content and closes usable output as partial. A terminal completed job can point to partial evidence. |
| FDIC fixed OCR cap retried | The synthetic mixed PDF hit its configured cap and the classifier returned retryable `ocr_busy`. The earlier OCR code used `ocr_task_limit` for the page cap and the slot semaphore. | `ocr_page_limit` describes the fixed cap. `ocr_slot_busy` describes contention. Fixed budgets preserve partial evidence or end with a resource failure if no evidence survives. Slot contention uses existing bounded backoff. Missing engine or language data ends the job with `ocr_unavailable` and keeps evidence already assembled. |

The pre-fix command `python -m pytest --database --require-database tests/unit/test_ocr.py tests/integration/test_ingestion.py -k 'partial_pdf_keeps_native or expected_table_without_structure' -q` reproduced both failures. One comparison case passed. Existing fixture bytes and gold benchmark annotations were preserved.

Trusted table expectations are persisted in the immutable extraction configuration. An empty expectation is omitted from the canonical snapshot, preserving old fingerprints. A populated expectation changes the fingerprint. The table rule checks for at least one supported table on the declared page and avoids inferring numeric associations. It can miss undesignated pages or a second absent table on a page with one detected table. A mistaken trusted expectation can cause unnecessary review. See [ADR 0010](../docs/adr/0010-extraction-quality-and-retry-classification.md).

Ingestion retries transient storage loss, eligible slot contention and expired claims. Deterministic page, raster, byte, object and time limits follow the applicable terminal or partial policy. Invalid and encrypted documents retain their permanent classification. On partial results the configuration failure takes precedence over contention, and fixed limits prevent further unchanged requests. Existing `ocr_task_limit` and historical retryable outcomes remain readable. The historical journal is immutable.

## Internal evidence eligibility

The decision requires an explicitly selected run and matching version. It excludes failed, withdrawn and out-of-scope evidence. Current selection uses declared active status. Explicit historical dates require known validity bounds, with an inapplicable end treated as open. The trusted caller must apply catalog succession rules. Partial evidence and flagged extraction require review. Review preserves the original status, flags, native/OCR conflicts, version, access classification and date facts. Structured table eligibility excludes any partial or uncertain result even when the text is reviewed. Authorization and redistribution decisions use separate controls. See the [handoff interfaces](../docs/architecture/10-document-intelligence-overview.md).

## Pakistani sources and independent review

All seven prior Pakistani candidates remain pending local acquisition permission and redistribution review. No new Pakistani originals were acquired. The publisher review covers suitability for a future approved corpus, without authorizing ingestion or proposing implementation work.

| Candidate | Access evidence | Outstanding review and likely evaluation value |
| --- | --- | --- |
| SBP fair-treatment framework | Circular lookup timed out in this review. The historical report records an attachment that returned HTML. | Confirm the exact applicable edition, attachment media and local-use terms. Useful for regulatory hierarchy, effective dates and comparative tables. [SBP circular](https://www.sbp.org.pk/circulars/bprd-circular-no-04-of-2025) |
| SBP SME prudential rules | Official circular and archive index reachable. The specific edition's download still needs confirmation. | Verify the permitted official PDF and dated edition. Useful for version and effective-date evidence. [Circular](https://www.sbp.org.pk/circulars/shsfd-circular-no-05-of-2025) · [Archive](https://archive.sbp.org.pk/publications/prudential/index.htm) |
| SBP microfinance prudential rules | Official archive index reachable and lists its May 2025 edition. | Verify local-use terms and page suitability. Useful for numbered rules and annexes. [SBP archive](https://archive.sbp.org.pk/publications/prudential/index.htm) |
| FMU national risk assessment STR guidance | Official guidelines index reachable. | Confirm publication rights and benchmark guidance only. Useful for short compliance guidance and hierarchy. [FMU guidelines](https://www.fmu.gov.pk/fmu-regulations-guidelines/) |
| FMU STR form guidance notes | Official forms index reachable. | Confirm specific guidance and use terms. Exclude completed forms or reporting records. Useful for public field definitions. [FMU forms](https://www.fmu.gov.pk/reporting-forms/) |
| HBL Annual Report 2024 | Investor index returned HTTP 403 to the reviewer. | Confirm a permitted acquisition path and screen material. Useful for statements and financial footnotes. [HBL investor index](https://www.hbl.com/investor-relations/annual-accounts) |
| MCB Annual Report 2024 | Official index reachable. The Task 206 linked attachment returned HTTP 403. | Confirm direct access, acceptable terms, and representative statement pages. Useful for table structure and notes. [MCB reports](https://revampurdu.mcb.com.pk/investor-relations/investor-information/financial-reports) |

The [human review worksheet](public-document-human-review.csv) indexes all 24 previously screened physical pages with empty annotation fields and a pending confirmation. Human-verified coverage is 0/24. Reviewers record independent references and confirmation in approved private storage. The tracked worksheet contains no reference passages.

## Hosted evidence

[GitHub Actions run 46047174535](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46047174535) succeeded for exact prior commit `f5ab32adf9f985e13884ce796fb9c63d50822cff`, in the `pull_request` event for `Doc-intelligence`. [PR #1](https://github.com/WaleedMatrix/BankIntel-AI/pull/1) was already merged when inspected. No open draft for the current branch was found.

The hosted Windows and Ubuntu unit jobs passed 192 tests each with 91.80% and 92.06% coverage. The required disposable PostgreSQL job passed 236 tests at 94.18% and its OCR setup succeeded. The standard container and mandatory offline OCR steps passed. Both hosted dependency audits reported no known Python package vulnerabilities. The current Task 207 working tree is validated locally. Hosted Task 207 evidence is pending.


## Six-document comparison

Both passes used the six approved staged originals in a disposable PostgreSQL database and a private scratch artifact volume on an internal Docker network. The baseline was recreated using the Task 206 image, committed corpus configuration and committed evaluator. The corrected pass used a Task 207 wheel installed offline on the pinned Task 206 runtime while the standard clean build was in progress. It replayed intake without creating a second version and explicitly scheduled new jobs. The public document bytes, extraction limits and six expected job outcomes were identical. H.8 alone received trusted page expectations.

In the following table the job and extraction outcomes are shown separately. Attempts include the initial attempt. The original Task 206 publication recorded 848 blocks, seven recognized pages and one OCR timeout for FDIC 1933. The recreated baseline recognized eight pages and had no timeout, which allows a same-environment comparison of the retry behavior. The original published finding remains intact. [Task 206 public evaluation](real-world-document-evaluation.md)

| Document | Expected job | Recreated baseline job / extraction | Corrected job / extraction | Attempts before → after | Blocks before → after |
| --- | --- | --- | --- | ---: | ---: |
| Interagency credit risk review guidance | Completed | Completed / partial | Completed / partial | 1 → 1 | 170 → 170 |
| Interagency operational resilience practices | Completed | Completed / partial | Completed / partial | 1 → 1 | 231 → 231 |
| Federal Reserve model-risk guidance | Completed | Completed / partial | Completed / partial | 1 → 1 | 269 → 269 |
| Federal Reserve H.8 release | Completed | Completed / complete | Completed / partial | 1 → 1 | 961 → 961 |
| FDIC 1933 Report of Operations | Completed | Failed / partial | Completed / partial | 3 → 1 | 880 → 880 |
| FDIC 1934 annual report | Failed | Failed / failed | Failed / failed | 1 → 1 | 0 → 0 |

- Expected job matches rose from 5/6 to 6/6. Complete, partial and failed extractions moved from 1/4/1 to 0/5/1. Retries fell from two to zero. Both passes ended all six jobs, verified all six original artifacts, and recorded zero lost jobs, duplicate versions, duplicate jobs and duplicate extraction completions.
- H.8 retained all baseline blocks. Physical pages 2, 5, 9 and 20 each raised `table_required` and the extraction carries `table_structure_uncertain`. The evidence policy exposed zero structured tables even with review confirmation.
- FDIC 1933 kept the 13 native-text pages, eight recognized OCR pages, eight unresolved conflicts and five capped pages. The latter warnings now carry `ocr_page_limit`. FDIC 1934 remains a permanent `resource_limit` at 288 pages with a `page_limit` warning.

### Immutable history

All eight baseline runs in the scratch database were reread after corrected processing and compared for equality with their pre-reprocessing values. The original Task 206 report preserves the earlier published measurements. The identifiers below belong to the paired Task 207 experiment. Its database and artifact volume were disposable.

| Case and reason | Earlier run or runs | Corrected run |
| --- | --- | --- |
| H.8, require tables on four declared pages | `1cf0e14a-ea7a-46f9-8ac4-00b0cc6f23dd` | `4446bb43-7b2a-49fa-8f8f-fba24e6c0d1a` |
| FDIC 1933, apply corrected OCR budget classification | `5884a96d-e9b9-4df8-96ec-e408e223a2b7`, `8f8eac62-6e9a-42ce-8282-b684a23ee46e`, `af92b8b3-3411-4f9b-90d1-22fb4028cfd4` | `fde23764-44da-475b-8287-c269f9ebd820` |

The default extraction configuration SHA-256 was `503b03044da0bad52cae66104f843a42d03862340e72d3974183d9b0cb171c52`. The changed H.8 configuration SHA-256 was `82b2b5ea497eb1d071f1806be08c1a54ded720d929537028bebb331816b32b73`. FDIC used the same configuration in a distinct run and job.

## Local validation

| Command | Result |
| --- | --- |
| `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | Passed on Windows and Linux. MyPy checked 51 source files on both. |
| `python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | Windows 200 passed at 92.15%. Linux 200 passed at 92.39%. |
| `python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs -s` | Windows 249 passed at 94.17%. Linux added `--database-service` for its isolated service and passed 249 at 94.38%. No required integration tests were skipped. Both full suites included persistence, retry exhaustion and the new regression cases. |
| `python -m scripts.benchmark_ingestion` | The one- and two-slot PostgreSQL benchmarks each ended nine jobs, eight completed and one intentionally failed. Each recovered one retry and recorded zero duplicate versions, duplicate runs and lost jobs. Linux executed the standalone command with `--database-service`. |
| `python scripts/evaluate_native_pdfs.py --repeats 1` | Both platforms matched 14/14 outcomes, 34/34 blocks for order, page and section, 117/117 reference words and 9/9 cells. Zero edits across 830 reference characters. All three OCR suggestions matched. |
| `python scripts/evaluate_ocr.py --require-engine` | Both platforms matched 13 OCR routes and one native route, with no false routes. Recognition succeeded on 12/12 text pages. CER was 6/979 (0.61%), WER 1/127 (0.79%), reading order 35/36, and page and region attribution 36/36. All three reference values were found, no duplicate blocks were emitted, and the blank page matched. |
| `python scripts/audit_dependencies.py constraints-windows-py311.txt` and with `--dev`. Repeat with `constraints-linux-py311.txt`. | All four Python advisory scans passed with no known package vulnerabilities. |
| `docker build --no-cache --progress plain --tag bankintel-ai:task207-clean .` | Passed on retry with the same dependency pins and Dockerfile. The first attempt reported an unavailable pinned SQLAlchemy distribution from the package index. The successful build installed SQLAlchemy 2.0.58. |
| `python scripts/validate_container.py --image bankintel-ai:task207-clean --skip-build` | Passed with explicit migration to `0003_durable_ingestion`, non-root API and worker, successful readiness and liveness, disabled production docs, and graceful shutdown. |
| `docker run --pull never --rm --network none --read-only` with temporary scratch space and read-only evaluator and fixture mounts, running `python scripts/evaluate_ocr.py --require-engine` | Passed on the clean image with the same Linux OCR metrics and expected diagnostic outcomes. |
| `python /evaluate.py /corpus.json /input /private` with committed script on the Task 206 image, then with the corrected script, Task 207 image and `--reprocess` | Both isolated passes ended six jobs and verified the original artifacts. Reprocessing preserved all eight baseline runs. |

The clean image ID was `sha256:4a441810e5f452f65260cf163797a317fe3c5b3e989611f3f5aeba5cfa2d06e0` for a 337,314,831-byte local image. The configured user and group were `10001:10001`.


The two original failures passed after the fix. The PostgreSQL regressions cover page-specific table warnings, partial evidence, explicit reprocessing and equality of the earlier sealed run. They also cover fixed OCR page and raster limits, absent OCR configuration, bounded contention retries and terminal retry exhaustion. Unit tests cover ordinary text, a supported ruled table, current and historical version selection, retained provenance and blocked structured output when OCR conflicts remain.

The Markdown scanner resolved 127 repository-relative link targets. Mermaid parsed all nine fenced diagrams. CSV validation matched all 24 scheduled pages and found empty review fields. `git diff --check` and the added-file whitespace check passed. `git check-ignore -v .env .venv/Scripts/python.exe artifacts/private/original.pdf` confirmed exclusions. Tracked PDFs were restricted to the existing synthetic fixtures, and the OCI context allowlist excluded private material. No new fixture PDFs or dependency changes were present. A read-only query on the persistent development database returned `0003_durable_ingestion`. `docker volume inspect bankintel_postgres_data` returned the original creation timestamp of `2026-11-25T23:38:22Z`.

The public rerun and required tests did not use persistent development artifacts. Python package audits do not cover operating-system or native libraries.

## Changed files

- Extraction and ingestion under `src/bankintel/documents/` updated `extraction.py`, `extraction_history.py`, `ingestion_contracts.py`, `ingestion_processor.py`, `ingestion_queue.py` and `ocr.py`. Added `extraction_quality.py` and `evidence_eligibility.py`.
- Tests updated `tests/integration/test_ingestion.py`, `tests/unit/test_ingestion_worker.py` and `tests/unit/test_ocr.py`. Added `tests/unit/test_evidence_eligibility.py`.
- Evaluation updated `scripts/evaluate_public_documents.py` and `reports/public-document-corpus.json`. Added this report and `reports/public-document-human-review.csv`.
- Documentation added `docs/adr/0010-extraction-quality-and-retry-classification.md`. Updated `README.md`, `CHANGELOG.md`, `docs/architecture/10-document-intelligence-overview.md`, `docs/roadmap.md`, `docs/technical-debt.md`, `docs/runbooks/local-development.md`, `reports/phase-02-document-intelligence-validation.md` and `reports/real-world-document-evaluation.md`.

## Acceptance recommendation

Accept Phase 2 for controlled internal evaluation using explicit run selection and the documented review rules. Borderless, merged-cell and multi-page financial tables still require manual review. A required page with one detected table can still have missing rows or other tables. Complex reading order, degraded scans, time-budget variability and oversized documents remain limitations. Independent human accuracy measurements and Pakistani-domain validation remain pending. Hosted CI for Task 207 remains pending while the work is local on `Rag` at the Task 206 commit. Production or external use remains outside this acceptance.
