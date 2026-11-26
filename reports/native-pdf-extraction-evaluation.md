# Native PDF extraction evaluation

This report compares the Task 202 native extraction implementation against hand-authored synthetic expected outcomes. The benchmark describes the supported fixture set. It does not estimate performance on actual banking or OCR documents. See the [Task 201 acceptance criteria](document-intelligence-baseline.md) and the [pipeline](../docs/architecture/06-pdf-extraction-pipeline.md).

## Fixture construction and scope

[Generate fixtures](../scripts/generate_pdf_fixtures.py) writes small reproducible PDFs with standard fonts, deterministic byte offsets, a synthetic pixel label, and a legacy encrypted specimen for parser rejection. [Gold annotations](../tests/fixtures/pdf/annotations.json) specify expected physical pages, statuses, heading paths, block order, table rows and notes, and OCR routing. No real banking files are used.

| Fixtures | Gold cases |
| --- | --- |
| Regulatory circular, two-column circular | Native heading, list, Unicode-safe text, and column-major order |
| Two-page policy | Nested sections, continuation, repeated running text, and PDF labels 10 and 11 distinct from physical pages 1 and 2 |
| Financial statement | Three-by-three grid including one empty cell, a bold header, accented text, currency and parentheses, and an anchored footnote |
| Scan, mixed and blank | Raster-only, native plus raster pages, image and native text on a single page, and blank behavior |
| Truncated and encrypted | Safe error classification |
| Page limit and file limit | Three pages under a two-page policy and the circular under a 64-byte policy |
| Action marker and ambiguous | Catalog feature flagged while retaining text, plus vector-only page routed for review |
| Broken ruled grid | Retain native wording, flag table structure as uncertain, and return a partial result |

## Metrics and procedure

Run `python scripts/generate_pdf_fixtures.py` to regenerate and `python scripts/evaluate_native_pdfs.py --repeats 3` to evaluate. Use an isolated comparison environment with pdfplumber 0.11.11 and pypdf 7.2.0 for `--candidate pdfplumber` and `--candidate pypdf`. The comparison executes those libraries' default geometric text and pypdf layout mode respectively. Only the pdfplumber comparison also extracts glyph geometry and searches for ruled tables.

Evaluation normalizes text with Unicode NFC and whitespace collapse only. It retains case, symbols, decimal and grouping punctuation, and negation. Character errors are Levenshtein edits over concatenated ordered blocks and cells. Completeness is matched reference word occurrences. Reading order uses ordered block matching by type and text or cell payload. Page and hierarchy use the same matched alignment and the full reference-block denominator. Table cells match page, table order, row, column, and exact cell text, including empty cells. Table structure checks rows, header count, and notes. OCR reports true positives, false positives and false negatives over annotated physical pages. Overall outcomes compare document status, exact error codes and page numbers, page assessments, and expected document flags and labels.

Latency is a median of three runs. Runtime pipeline elapsed time includes worker startup and serialization. Candidate elapsed and CPU measurements cover in-process parsing on already loaded bytes. Peak Python allocation is measured in a separate `tracemalloc` call after imports. These peaks exclude interpreter baseline, native allocator use and process RSS. Metrics with zero reference denominator are inapplicable. Report raw counts by fixture and group.

## Measured parser comparison

On Windows with CPython 3.11.9, each engine returned all 11 physical pages in the seven-case subset and made 20 character edits over 685 reference characters (2.92%). All 20 edits came from interleaving the two-column fixture. Both preserved the Unicode and financial text. pdfplumber exposed 655 glyph regions and found the one expected ruled table. The tested pypdf API exposed neither structured cells nor glyph bounds. It was faster and lighter. pdfplumber supplied the geometry needed to implement the project correction and structured evidence with fewer custom parser rules.

Cells below give median wall milliseconds, median CPU milliseconds, and peak traced Python KiB. A CPU reading of 0.00 reflects timer resolution. The system was also running engineering validation jobs, so these are development measurements.

| Fixture | pdfplumber wall / CPU / KiB | pypdf wall / CPU / KiB |
| --- | ---: | ---: |
| circular | 29.75 / 31.25 / 198.9 | 3.15 / 0.00 / 55.2 |
| policy | 58.45 / 46.88 / 443.2 | 3.39 / 0.00 / 64.9 |
| statement | 42.06 / 31.25 / 240.0 | 6.36 / 0.00 / 68.0 |
| columns | 28.65 / 31.25 / 187.0 | 2.27 / 0.00 / 56.3 |
| scan | 7.05 / 0.00 / 18.3 | 1.64 / 0.00 / 49.9 |
| mixed | 30.53 / 31.25 / 226.9 | 8.50 / 15.63 / 68.2 |
| blank | 2.08 / 0.00 / 14.1 | 1.14 / 0.00 / 48.9 |

On Windows, the selected parser and seven dependency distributions occupied 44,431,853 installed bytes excluding bytecode caches. That total includes charset-normalizer, which the project already pinned. pypdf alone occupied 1,853,737 bytes at Python 3.11 with no optional extras. The selected parser ships the PDFium and Pillow dependencies required by pdfplumber packaging. Production extraction does not render pages or load model weights.

The selected MIT-licensed parser and its MIT-licensed pdfminer.six base are compatible with this portfolio use. pypdf is BSD-3-Clause. Preserve all upstream notices, including PDFium and its bundled component terms, if redistributing the runtime. [pdfplumber official docs and license](https://github.com/jsvine/pdfplumber) · [pypdf extraction docs](https://pypdf.readthedocs.io/en/stable/user/extract-text.html) · [pypdfium2 licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing)

## Windows pipeline results

The public extraction entry point matched **14/14** annotated case outcomes, **14/14** version IDs and **14/14** page assessments. It made **0/830** character edits (0% CER), retained **117/117** reference words and matched all **34** reference blocks in order, with correct physical pages and sections. All **9/9** predicted cells matched and all **9/9** reference cells were found. The single supported grid matched in full, including header count and footnote. The broken grid was correctly reported as unsupported for structured extraction, with its two text blocks retained. OCR routing yielded **3 true positives, 0 false positives and 0 false negatives** over 14 annotated pages (3/3 precision and recall, 11 true negatives).

Windows wall time includes child startup and was measured during concurrent engineering checks. The Python peak is from an in-process parser pass. The preflight file-limit case does not invoke a parser.

| Case | Status / codes | Edits / chars | Words found / expected | Page / section / order matches | OCR pages | Median ms | Peak Python KiB |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| circular | complete | 0/96 | 14/14 | 4/4/4 of 4 | — | 1448.26 | 229.0 |
| policy | complete | 0/231 | 33/33 | 11/11/11 of 11 | — | 1535.52 | 240.6 |
| statement | complete | 0/127 | 16/16 | 3/3/3 of 3 | — | 1749.88 | 258.3 |
| columns | complete | 0/109 | 15/15 | 5/5/5 of 5 | — | 2596.41 | 193.3 |
| scan | failed · ocr_required | 0/0 | 0/0 | 0/0/0 of 0 | 1 | 2362.08 | 15.2 |
| mixed | partial · ocr_required, ocr_required | 0/122 | 17/17 | 5/5/5 of 5 | 2, 3 | 1703.46 | 178.3 |
| blank | failed · no_content | 0/0 | 0/0 | 0/0/0 of 0 | — | 1939.26 | 12.4 |
| truncated | failed · invalid_pdf | 0/0 | 0/0 | 0/0/0 of 0 | — | 1983.40 | 1.4 |
| encrypted | failed · encrypted_pdf | 0/0 | 0/0 | 0/0/0 of 0 | — | 2152.45 | 9.3 |
| page-limit | failed · page_limit | 0/0 | 0/0 | 0/0/0 of 0 | — | 1393.33 | 11.8 |
| file-limit | failed · file_limit | 0/0 | 0/0 | 0/0/0 of 0 | — | 0.02 | — |
| active-marker | complete | 0/96 | 14/14 | 4/4/4 of 4 | — | 1718.49 | 170.7 |
| ambiguous | failed · page_review_required | 0/0 | 0/0 | 0/0/0 of 0 | — | 2035.16 | 12.5 |
| broken-grid | partial · unsupported_layout | 0/49 | 8/8 | 2/2/2 of 2 | — | 1898.34 | 117.7 |

| Category | Exact cases | Edits / chars | Words found / expected | Page states | Page / section / order matches | Cells matched / expected | OCR TP / FP / FN |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| regulatory | 1/1 | 0/96 | 14/14 | 1/1 | 4/4/4 of 4 | 0/0 | 0/0/0 |
| policy | 1/1 | 0/231 | 33/33 | 2/2 | 11/11/11 of 11 | 0/0 | 0/0/0 |
| financial | 2/2 | 0/176 | 24/24 | 2/2 | 5/5/5 of 5 | 9/9 | 0/0/0 |
| layout | 2/2 | 0/109 | 15/15 | 2/2 | 5/5/5 of 5 | 0/0 | 0/0/0 |
| raster | 3/3 | 0/122 | 17/17 | 6/6 | 5/5/5 of 5 | 0/0 | 3/0/0 |
| invalid | 2/2 | 0/0 | 0/0 | 0/0 | 0/0/0 of 0 | 0/0 | 0/0/0 |
| limit | 2/2 | 0/0 | 0/0 | 0/0 | 0/0/0 of 0 | 0/0 | 0/0/0 |
| unsupported-feature | 1/1 | 0/96 | 14/14 | 1/1 | 4/4/4 of 4 | 0/0 | 0/0/0 |

The synthetic starter meets the applicable Task 201 gates. The sample includes one supported table and three positive OCR routing pages. It cannot establish the expanded-cohort native completeness or OCR precision targets, and OCR text accuracy remains unmeasured. Add borderless and spanning grids, more varied page directions, hidden text layers, small raster tiles and realistic scans before generalizing. Fixture layout and expected reading order were reviewed against a rendered contact sheet.

## Dependency pins

Both Python 3.11 platform constraints pin pdfplumber 0.11.11, pdfminer.six 20260107, cffi 2.1.1, cryptography 50.0.2, Pillow 13.0.0, pycparser 3.12 and pypdfium2 5.15.2. The existing charset-normalizer 3.5.3 satisfies the parser dependency. Both direct parser APIs are declared in the package. pypdf is confined to the separate comparison environment. Docker and CI definitions remain the Phase 1 versions.

## Network-disabled Linux wheel run

The built Linux amd64 application image, running CPython 3.11.18 as UID 10001 with `--network none` and a read-only root filesystem, reproduced every Windows quality metric and all 14 case dispositions. Only the synthetic fixtures and benchmark script were mounted. The following are the observed per-case timings and Python allocation peaks.

| Case | Median ms | Peak Python KiB |
| --- | ---: | ---: |
| circular | 1946.63 | 228.9 |
| policy | 1744.78 | 238.0 |
| statement | 1912.45 | 258.8 |
| columns | 2503.82 | 193.3 |
| scan | 2326.81 | 15.2 |
| mixed | 1867.61 | 177.9 |
| blank | 1631.46 | 12.4 |
| truncated | 1621.21 | 1.4 |
| encrypted | 1461.25 | 9.3 |
| page-limit | 1494.34 | 11.8 |
| file-limit | 0.02 | — |
| active-marker | 1290.69 | 171.9 |
| ambiguous | 1714.50 | 12.5 |
| broken-grid | 1655.02 | 117.7 |

## Engineering validation

The checkout started clean on `Doc-intelligence` at `f120d49`, tracking `origin/Doc-intelligence`. The Task 201 report recorded 114 passing tests and 98.98% combined coverage. The baseline rerun preserved the 114 passing cases. Task 201 coverage highlighted the file-growth limit, multi-chunk PDF hashing route, and sanitized filesystem exception path. Task 202 adds a regression test for the sanitized exception. The stream-growth and multi-chunk branches remain listed by coverage.

| Command | Actual outcome |
| --- | --- |
| `python -m pip install pip==26.3` and `python -m pip install -c constraints-windows-py311.txt --build-constraint constraints-windows-py311.txt -e '.[dev]'` | Fresh Windows install passed on CPython 3.11.9. |
| `python -m pip install pip==26.3` and `python -m pip install -c constraints-linux-py311.txt --build-constraint constraints-linux-py311.txt -e '.[dev]'` | Fresh Linux amd64 install passed in the pinned slim-bookworm CPython 3.11.18 image. The parser graph was also resolved independently in Linux. |
| `python -m pip check` | Passed on both platforms. |
| `python -m ruff check .` and `python -m ruff format --check .` | Passed. |
| `python -m mypy src migrations scripts` | Passed across 28 source files. |
| `python -m pytest -m 'not database'` | Windows 134 passed, five database tests deselected. |
| `python -m pytest -m 'not database' --cov=bankintel --cov-fail-under=90 --cov-report=term-missing` | Existing gate passed at 93.32% on Windows. |
| `python -m pytest --database --require-database --cov=bankintel --cov-report=term-missing -rs` | Windows 139 passed, zero skipped. Coverage JSON reported 93.86% combined, 822/862 statements, 218/246 branch outcomes. |
| `python -m pytest --database --require-database --database-service --cov=bankintel --cov-report=term-missing -rs` | Linux 139 passed, zero skipped, 94% combined rounded. Used a unique disposable project from `compose.validation.yml`. |
| `python scripts/audit_dependencies.py constraints-windows-py311.txt` and `python scripts/audit_dependencies.py constraints-windows-py311.txt --dev` | No known Python package vulnerabilities in either audit. |
| `python scripts/audit_dependencies.py constraints-linux-py311.txt` and `python scripts/audit_dependencies.py constraints-linux-py311.txt --dev` | No known Python package vulnerabilities in either audit. |
| `python scripts/evaluate_native_pdfs.py --repeats 3` | Windows matched all annotated outcomes. The same command ran against the installed Linux wheel with networking disabled. |
| `python -u scripts/validate_container.py --image bankintel-ai:task202-validation` | Build and smoke passed. Verified non-root execution, Alembic head, liveness and readiness HTTP 200, production docs HTTP 404, and graceful exit 0. |
| `docker image inspect bankintel-ai:task202-validation` | Final image size 248,546,119 bytes, image ID `sha256:3efc559933d622c053e7fb681cab919204dcef1883040f4aaec376daa213b69b`. |
| `git diff --check` | Passed. Added files also passed direct whitespace checks. |

All 114 pre-existing cases ran on both platforms, including six API and five PostgreSQL cases. Task 202 adds 25 test cases. The persistent `bankintel_postgres_data` volume retained its identity and original creation time. `.env` and `.venv` remain ignored and untracked. The added PDFs are deterministic synthetic fixtures. Changed text files passed a targeted credential scan, and no model artifacts were added. Python package auditing leaves native-library and container OS scanning to a separate control.
