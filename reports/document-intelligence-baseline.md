# Document intelligence baseline

Phase 2, Task 201 establishes a synthetic corpus and an offline manifest acceptance baseline. Extraction and OCR metrics below are future acceptance targets. Extraction accuracy has no measured result in Task 201.

## Synthetic fixture inventory

Copy the [fixture directory](../tests/fixtures/documents/sources.json) into temporary storage for tests. Fingerprints cover actual checked-in bytes. Tests use the trusted synthetic registry and carry forward the accepted version for the revision case.

| Case | Expected Task 201 result | Future annotation or purpose |
| --- | --- | --- |
| [Public-metadata placeholder](../tests/fixtures/documents/manifests/public-metadata.json) | Accepted, source remains synthetic. Public access with no redistribution approval. | Preserve unknown publication and inapplicable effective dates. Exercise the public provenance model separately with fictional issuer, reserved `.example` URLs and no DNS access. |
| [Regulatory-style circular](../tests/fixtures/documents/manifests/circular.json) | Accepted under its own document identity. | One logical page. `1 Scope`, then `2 Reporting`, each with one body block. |
| [Internal policy v1](../tests/fixtures/documents/manifests/policy.json) | Accepted as first edition. Re-ingestion is a duplicate. | One logical page, section `1 Review`, one body block, and a two-column table with one header row and `Training / 30 days`. |
| [Internal policy v2](../tests/fixtures/documents/manifests/policy-revision.json) | Accepted after v1. Same document ID, separate version ID, predecessor `rev-1`. | Same layout as v1. Table value becomes `14 days`. Adjacent effective ranges meet at exclusive/inclusive boundary 2025-04-01. |
| [Compliance procedure](../tests/fixtures/documents/manifests/procedure.json) | Accepted with its own identity. | One logical page, two ordered child steps under `1 Register evidence`, followed by sibling section `2 Escalate` and its body. |
| [Malformed manifest](../tests/fixtures/documents/manifests/malformed.json) | Rejected with `invalid_manifest`. | Missing required provenance and invalid access classification. |
| [Unsupported archive declaration](../tests/fixtures/documents/manifests/unsupported.json) | Quarantined with `unsupported_media`. | Plain synthetic sentinel exercises unsupported-media routing without packaging an archive. |

## Benchmark metrics and future gates

Freeze exact input bytes, fixture versions and expected output before running each benchmark. Count invalid or missing output as a failure where the expected annotations require output. Score native parsing and OCR separately. Expand the corpus before generalizing from this small synthetic set.

| Measure | Metric and acceptance target |
| --- | --- |
| Identity accuracy | Exact match on expected document/version groupings for every case. Include repeat, rename, same-source and cross-source byte matches, separate document keys and conflicts. Zero false merges or splits. |
| Metadata validation | Expected dispositions divided by all valid and invalid manifest cases. Require 100% and zero accepted cases without valid classification or registered provenance. |
| Page reference consistency | Correct physical page pointers divided by expected annotated blocks, with zero out-of-range references. Require 100% on the benchmark. On future synthetic multipage inputs, include conflicting printed page labels and missing pages. |
| Section hierarchy integrity | Exact ordered paths divided by expected annotated blocks. Require 100% on the starter cases, including nested procedure steps and their sibling. |
| Table structural integrity | Exact table dimensions, header-row count and ordered cell values divided by expected tables. Require exact matches for both policy revisions. Track cell precision and recall when the corpus expands. |
| Extraction completeness | Recall of annotated normalized content blocks and required table values. Require all starter expected blocks and report omissions. On the expanded suite target at least 95% native and 90% OCR per cohort. |
| OCR fallback | Compare per-page OCR decisions against a gold label on future synthetic born-digital, scanned, mixed and degraded pages. Require no missed scan-only pages or spurious fallback on clean digital starter pages. Report precision and recall and target at least 95% each on the expanded set. |
| Failed-document quarantine | Expected quarantine decisions divided by gold quarantine cases. Require 100% and zero promoted failed documents. Future parser cases include a truncated file and a document with no usable pages. Preserve partial and failed results distinctly. |
| Provenance preservation | Exact version key, original attribution, fingerprint and page locator match on every eligible output. Require 100%, with unknown confidence represented explicitly. |
| Version separation | Exact revision association on every block from both policy editions. Require zero mixed editions and preserve the predecessor and each effective interval. |

A future evaluation run should report denominators, confusion counts for disposition and OCR fallback, per-cohort misses, and spec version. Synthetic labels, source metadata and the authorized corpus decision remain independent of extracted text.


## Task 201 validation results

On 2026-11-27, the Windows virtual environment used CPython 3.11.9 and Pytest 9.2.0.

| Command | Result |
| --- | --- |
| `python -m pip check` | Passed. No broken requirements. |
| `python -m ruff check .` | Passed. |
| `python -m ruff format --check .` | Passed. |
| `python -m mypy src migrations scripts` | Passed across 23 source files. |
| `python -m pytest -m "not database"` | 109 passed, five database tests deselected. |
| `python -m pytest --database --require-database --cov=bankintel --cov-report=term-missing -rs` | 114 passed, zero skipped. The 81 Task 201 cases and all 33 existing tests ran, including six API and five PostgreSQL cases. |
| `python -m coverage json -o -` | 98.98% combined application coverage, with 480/483 statements and 105/108 branch outcomes. |
| `git diff --check` | Passed. Added files also passed a direct whitespace and targeted credential-pattern check. |

A local Linux container using the existing validation image and `--network none` passed all seven corpus cases and rejected a symlink that escaped staging. The Windows suite exercised the equivalent directory junction. All fixture payloads matched the recorded hashes. Internal Markdown links resolved. The existing development database volume was preserved, and `.env` and `.venv` remain ignored and untracked.
