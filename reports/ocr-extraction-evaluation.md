# OCR extraction evaluation

This benchmark uses independently authored synthetic material. It measures both raw recognition and mixed-page preservation. The fixture annotations encode expected text and physical page numbers. [Fixture generator](../scripts/generate_ocr_fixtures.py) · [Reference annotations](../tests/fixtures/ocr/annotations.json)

| Fixture group | Coverage |
| --- | --- |
| Clean and low-resolution circular | Reference text and downsampled scan |
| Skew, PDF rotation and noise | Three-degree skew, PDF rotation metadata and deterministic raster speckles |
| Mixed and multi-page policies | Same-page native and scanned material, and native-only, scanned and mixed pages in one PDF |
| Overlay | Hidden native text aligned with the scanned title |
| Financial statement | Rows with grouped currency, parenthesized and signed negatives |
| Footnotes and Unicode | Small regulatory notes, accents, currency glyphs and punctuation |
| Blank scanned page | White raster and explicit blank evidence |
| Fault cases | Missing engine, missing language pack, unsupported Urdu selection, pixel ceiling and forced timeout. Adapter tests inject malformed raster responses and engine failures. |

Run `python scripts/evaluate_ocr.py --require-engine` after provisioning the engine and English data. For an isolated Linux comparison, add GNU Ocrad and GNU time and run `python scripts/evaluate_ocr.py --compare-ocrad /usr/bin/ocrad`. Each engine receives the same selected render, encoded in PNG for Tesseract and PGM for GNU Ocrad. OCR text metrics use Unicode NFC and whitespace collapse, then character and word Levenshtein distance. Punctuation, case and signs remain in the quality denominator. Exact-page and line-position matches check transcript and reading order. The coarse geometry check expects observations in the annotated top-left text zone. Mixed integrity compares native blocks for exact model equality. Duplicate rate counts repeated normalized text within a fixture's merged physical page. Financial-value recall checks exact strings. Cell accuracy is inapplicable to the scanned-table adapter.

The Unicode fixture uses a 36,460-byte subset of DejaVu Sans 2.37 from the signed Debian font package. FontTools 4.69.1 selected U+0020 through U+007E plus U+00A3, U+00E9 and U+20AC. The subset is bundled with its [font notice](../tests/fixtures/ocr/FONT-LICENSE.txt) for reproducible glyphs. Other pages use Pillow's bundled font. The rendered text and reading order were visually checked against the annotations.

The timing includes subprocess startup. The engine comparison uses GNU time peak RSS where available. The small repeated sample supports descriptive p50 timings. It does not establish a reliable p95 SLA. OCR is sensitive to scan quality and the figure denominators are synthetic only. The [native PDF benchmark](native-pdf-extraction-evaluation.md) remains the regression check for Task 202.

## Measured engine comparison

Linux amd64 used Tesseract 5.3.0 with fast English 4.1.0 and GNU Ocrad 0.28. Each engine received the same 12 nonblank page renders in a network-disabled experiment. GNU time measured thread-limited command wall time, CPU time and peak process RSS. Timing excludes render and assembly. The blank scan is handled by the renderer and was excluded from engine comparison.

| Engine | CER | WER | Exact pages | Nonempty pages | p50 wall ms | p50 CPU ms | Peak RSS KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tesseract | 6/979 (0.61%) | 1/127 (0.79%) | 11/12 | 12/12 | 740.92 | 730 | 45660 |
| GNU Ocrad | 17/979 (1.74%) | 12/127 (9.45%) | 8/12 | 12/12 | 94.76 | 85 | 6824 |

| Fixture / physical page | Tess char / word edits | Ocrad char / word edits | Tesseract ms / RSS KiB | Ocrad ms / RSS KiB |
| --- | ---: | ---: | ---: | ---: |
| clean / 1 | 0/0 | 0/0 | 643.39 / 45160 | 61.58 / 6640 |
| low-resolution / 1 | 0/0 | 9/6 | 737.02 / 44888 | 82.05 / 6516 |
| skew / 1 | 6/1 | 2/2 | 727.49 / 44120 | 81.48 / 6672 |
| rotation / 1 | 0/0 | 2/2 | 776.85 / 45660 | 79.98 / 6596 |
| noise / 1 | 0/0 | 0/0 | 872.86 / 45100 | 89.49 / 6824 |
| mixed / 1 | 0/0 | 0/0 | 1164.19 / 45148 | 215.63 / 6588 |
| financial / 1 | 0/0 | 0/0 | 744.82 / 44776 | 70.70 / 6716 |
| multi / 2 | 0/0 | 0/0 | 803.06 / 44888 | 123.77 / 6564 |
| multi / 3 | 0/0 | 0/0 | 658.66 / 44712 | 159.78 / 6568 |
| overlay / 1 | 0/0 | 0/0 | 639.78 / 44312 | 114.48 / 6636 |
| footnotes / 1 | 0/0 | 0/0 | 696.51 / 44744 | 127.70 / 6560 |
| unicode / 1 | 0/0 | 4/2 | 1001.20 / 44520 | 100.03 / 6716 |

Tesseract recovered the low-resolution, correctly rotated and Unicode samples exactly. Ocrad had fewer character edits on the skewed sample, although both engines missed part of that transcript. Ocrad used less memory and time. The tested Ocrad plain-text interface did not supply the line boxes used by the application's merge. Tesseract supplies word coordinates through TSV and supports a separate upstream Urdu language file. The project provisions and validates English only. Ocrad's lexical support is oriented to Latin scripts. Neither engine was evaluated on Urdu. The Debian comparison packages added approximately 724 kB installed for Ocrad and GNU time. The production image excludes both. [GNU Ocrad](https://www.gnu.org/software/ocrad/) · [Tesseract language repository](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0)

## Integrated pipeline results

Both Windows Tesseract 5.4.0.20240606 and packaged Linux Tesseract 5.3.0 returned the same quality counts. Recognition succeeded on **12/12** nonblank selected pages. Exact transcript recovery was **11/12**, with CER **6/979 (0.61%)** and WER **1/127 (0.79%)**. The skew specimen accounted for all edits. Correct physical page and coarse region mapping were each **36/36**, and exact line-position matches were **35/36**.

Routing produced 13 true positives and one true negative across 14 annotated pages. Precision, recall and F1 were each 1.00 on this small set. This includes routing a wholly white raster to explicit blank inspection. All 4/4 native blocks were preserved. The overlay and visible native duplicates emitted no duplicate final blocks (0/37). All 3/3 scanned financial values, including signed and parenthesized negatives, were recovered as strings. Scanned row and column assignment remains unsupported.

OCR fault checks matched all 5 expected dispositions. missing engine → `ocr_engine_unavailable`, missing language → `ocr_language_unavailable`, unsupported language → `ocr_language_unavailable`, pixel limit → `ocr_raster_limit`, timeout → `ocr_timeout`. Adapter tests also exercised malformed responses and engine failure.

Windows pipeline p50 across 12 fixture calls was 4163.19 ms. Network-disabled packaged Linux p50 was 5309.50 ms. These calls include native extraction, rendering, recognition and merge. The complete benchmark command took 84.71 seconds on Windows and 107.27 seconds on Linux with concurrent local validation. The distribution is too small for a stable p95. Hosted CI timing has not been measured.

| Fixture | Result | CER edits / chars | WER edits / words | Exact text pages | Windows ms | Linux ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| clean | complete | 0/86 | 0/11 | 1/1 | 3499.31 | 4871.62 |
| low-resolution | complete | 0/86 | 0/11 | 1/1 | 3888.68 | 4446.11 |
| skew | complete | 6/86 | 1/11 | 0/1 | 3450.33 | 4657.29 |
| rotation | complete | 0/86 | 0/11 | 1/1 | 3849.68 | 6593.00 |
| noise | complete | 0/86 | 0/11 | 1/1 | 4873.31 | 6256.57 |
| mixed | complete | 0/85 | 0/11 | 1/1 | 4453.40 | 5928.13 |
| financial | complete | 0/80 | 0/9 | 1/1 | 4046.16 | 5749.39 |
| multi | complete | 0/173 | 0/22 | 2/2 | 8355.37 | 9164.70 |
| overlay | complete | 0/52 | 0/7 | 1/1 | 4476.38 | 5216.11 |
| blank | failed · no_content | 0/0 | 0/0 | 0/0 | 3280.78 | 3975.69 |
| footnotes | complete | 0/85 | 0/14 | 1/1 | 4819.96 | 5402.90 |
| unicode | complete | 0/74 | 0/9 | 1/1 | 4280.22 | 4454.50 |

| Category | CER edits / chars | WER edits / words | Exact pages | Region matches | Routing TP / FP / FN / TN |
| --- | ---: | ---: | ---: | ---: | ---: |
| baseline | 0/86 | 0/11 | 1/1 | 3/3 | 1/0/0/0 |
| degraded | 6/258 | 1/33 | 2/3 | 9/9 | 3/0/0/0 |
| orientation | 0/86 | 0/11 | 1/1 | 3/3 | 1/0/0/0 |
| mixed | 0/310 | 0/40 | 4/4 | 11/11 | 4/0/0/1 |
| financial | 0/80 | 0/9 | 1/1 | 4/4 | 1/0/0/0 |
| blank | 0/0 | 0/0 | 0/0 | 0/0 | 1/0/0/0 |
| footnotes | 0/85 | 0/14 | 1/1 | 3/3 | 1/0/0/0 |
| unicode | 0/74 | 0/9 | 1/1 | 3/3 | 1/0/0/0 |

The two main paths preserved the existing Task 202 native metrics. The native benchmark repeated all 14 outcomes, zero character edits over 830 reference characters, 34/34 page and section references, 9/9 ruled-table cells and the previous three routed pages. The 201 and 202 fixture files and CI coverage thresholds were preserved.

## Platform, CI and packaging

Windows used CPython 3.11.9 and the hash-verified x64 UB Mannheim release. The installer did not provision the isolated executable in this session. An isolated 7-Zip extraction of the verified release payload supplied the executable, its DLLs and the exact pinned English file. Linux used CPython 3.11.18 and Debian Tesseract `5.3.0-2` with `tesseract-ocr-eng` and `tesseract-ocr-osd` at `1:4.1.0-2`. The Debian and upstream English SHA-256 was `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`. The Windows extracted English data matched it. Debian requires OSD as a packaging dependency. The recognition path uses PDF rotation metadata and English TSV.

Production adds system OCR packages and their mandatory runtime libraries. PDFium 5.15.2 and Pillow 13.0.0 were already pinned and are now declared as direct dependencies. The Python constraints files are unchanged. FontTools, Ocrad and GNU time were used only for fixture or evaluation work. No OCR model binaries are in the repository. Preserve Apache-2.0 and native dependency notices when distributing the image. Python dependency auditing covers package advisories and leaves OS and bundled native-library scanning to a separate control.

The image is 337,007,683 bytes, up 88,461,564 bytes from the measured Task 202 image. The added pinned system layer built in about 138 seconds on this host with an empty layer cache. The OCI image used the existing non-root user and matched the required migration, HTTP health, production documentation and graceful shutdown checks. CI exercises the same wheel with read-only inputs and networking disabled. Its benchmark fails if the engine is unavailable or core gold gates fail. A local negative run with an empty executable setting returned exit 1 and `ocr_engine_unavailable`.

## Engineering validation

| Command | Actual result |
| --- | --- |
| `python -m pip check` | Passed on Windows, Linux and in the image builder. |
| `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | Passed on Windows. |
| `python -m pytest -m 'not database'` | Windows 168 passed, five database cases deselected. |
| `python -m pytest -m 'not database' --cov=bankintel --cov-fail-under=90 --cov-report=term-missing` | Existing Windows gate passed at 92.84%. |
| `python -m pytest --database --require-database --cov=bankintel --cov-report=term-missing -rs` | Windows 173 passed, zero skipped. Coverage JSON gave 93.25% combined, 1,073/1,131 statements and 295/336 branch outcomes. |
| `python -m pytest --database --require-database --database-service --cov=bankintel --cov-report=term-missing -rs` | Linux 173 passed, zero skipped, 93% rounded coverage. Disposable PostgreSQL was provisioned with the existing validation Compose file. The successful retry used a fresh editable development environment over the already pinned Linux runtime distributions. An initial fresh setup returned a dependency resolution error. |
| `python scripts/evaluate_native_pdfs.py --repeats 1` | All 14 baseline counts matched before and after the change. |
| `python scripts/evaluate_ocr.py --require-engine` | Actual Windows engine and packaged network-disabled Linux engine passed with identical quality counts. |
| `python scripts/evaluate_ocr.py --compare-ocrad /usr/bin/ocrad` | Network-disabled Linux comparison completed on 12 renders with both engines. |
| `python -u scripts/validate_container.py --image bankintel-ai:task203-validation` | Image built and smoke passed, including UID 10001, Alembic head, health responses, production documentation restrictions and exit 0. |
| `python scripts/audit_dependencies.py constraints-windows-py311.txt` and the same command with `--dev` | Both reported no known Python package vulnerabilities. |
| `python scripts/audit_dependencies.py constraints-linux-py311.txt` and the same command with `--dev` | Both reported no known Python package vulnerabilities. |
| `git diff --check` | Passed. All 64 internal links resolved. Credential and model-artifact checks passed. |

The 173 cases comprise 139 pre-existing tests and 34 new tests. All existing API and PostgreSQL cases ran. Generalization remains limited by the small synthetic cohort, English-only setup, use of PDF orientation metadata and the absence of validated scanned-table columns. The mixed-page overlap rule assumes compatible native and rendered page boxes. Crop offsets and mixed columns need targeted validation before use on those layouts. Windows relies on application bounds and the wall timeout for both children and needs an OS memory boundary for hostile workloads.

The local Linux wheel check used the same runtime isolation as the CI benchmark:

```bash
docker run --pull never --rm --network none --read-only --tmpfs /tmp:mode=1777 \
  --mount "type=bind,source=$PWD/scripts,target=/work/scripts,readonly" \
  --mount "type=bind,source=$PWD/tests/fixtures/ocr,target=/work/tests/fixtures/ocr,readonly" \
  bankintel-ai:task203-validation python /work/scripts/evaluate_ocr.py --require-engine
```

Git remains on `Doc-intelligence` at `4b63d4d`, aligned with the tracked remote, with seven modified and 24 new untracked files. Baseline documents and fixtures remain intact. `.env` and `.venv` are ignored and untracked. The persistent PostgreSQL volume retained its identity and creation time.
