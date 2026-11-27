
# Task 301 chunking strategy evaluation

Task 301 prepares accepted, explicitly selected extraction runs for future retrieval. The primary strategy groups ordered blocks using extracted headings and section paths. The fixed and recursive baselines share the same evidence gate, token budget, table packer and provenance validation. The comparison uses synthetic evidence and one existing annotated synthetic PDF. [Chunk contracts and handoff](../docs/architecture/11-evidence-preparation-and-chunking.md) · [Architecture decision](../docs/adr/0011-quality-aware-document-chunking.md)

## Baseline and implementation

The starting branch was `Rag` at `78813e658cf03c253326afee8dd7a7e655c69e9d`, matching `origin/Rag` and descended from Task 206. The pre-change Windows suite passed all 200 database-independent tests with 49 database tests deselected. Task 207's classified extraction outcomes, policy and history contracts were reused. GitHub returned zero workflow runs for the exact Task 207 SHA. The previously verified Task 206 pull-request workflow succeeded across all five jobs. Task 301 is a locally validated working tree. [Phase 2 hardening](document-intelligence-hardening-validation.md) · [Task 206 workflow](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46047174535)

Explicit selection binds a version and run. Access scope comes from the trusted caller. Failed runs, mismatches, unavailable versions, effective-date exclusions and evidence awaiting human review fail closed. After review, original errors, provenance and conflict flags stay attached, and unsupported financial structures are recorded in an exclusion ledger. PostgreSQL remains the authoritative store for accepted versions and sealed extraction. Task 301 builds and validates immutable chunk sets in memory. A transactional PostgreSQL publication design is recorded for when a downstream consumer requires durable selection. [Persistence decision](../docs/adr/0011-quality-aware-document-chunking.md#postgresql-publication-design)

## Corpus and method

| Fixture | Independently specified evidence |
| --- | --- |
| Regulatory sections | Nested headings, two physical pages, numbered procedure, footnote, repeated running headers and footers, three annotated requirements and three adjacent text section transitions. |
| Oversized clause | 12,664 code points including a financial value, an 8,401-character word and a terminal phrase. Two independent spans check both endpoints of the clause. |
| Segmented table | Thirty original rows, including one header, three columns, two notes, empty cells, Unicode currencies and negatives. One cell makes its whole row exceed the maximum. |
| Phase 2 ruled table | The annotated statement PDF has three rows, nine cells, one table note, and an independently annotated standalone note span. |
| Reviewed partial | Native and OCR text on two pages, unresolved conflict and unsupported financial structure, one allowed requirement and one excluded table record. |
| Unreviewed partial | Identical evidence with review confirmation withheld, expected rejection. |
| Policy 2020 | Explicit historical selection of the Internal version with bounded effective dates and unknown publication. |
| Policy current | Identical text in a distinct Public revision with unknown effective dates. |
| Failed document | Invalid document extraction with no blocks, expected rejection. |

The reference requirements name independently authored phrases or sets of phrases within specified blocks. Unique phrases are resolved to exact offsets from fixture inputs. The reused PDF references come from the Phase 2 gold annotation file. A requirement is preserved if one chunk contains every annotated span. A section transition is preserved when the adjacent annotated text blocks with different section paths remain in separate chunks. Source mapping measures original text and exact source block, physical page, type, method and path, plus original row and note position for tables. The runtime validator also checks regions, flags and sequence.

The estimate counts one token per four Unicode code points, rounded up, over the rendered representation including generated context. All strategies used target 384, maximum 480 and overlap up to 48. The structure-aware strategy can use room between target and maximum to preserve natural units. Duplicate source ratio is repeated emitted text coordinates divided by emitted text coordinates. Context overhead is explicit prefix characters divided by all rendered characters, including formatting. Timing is the median of five warm builds per eligible fixture, with setup and scoring excluded. Aggregate time sums those medians. Peak memory is incremental Python allocations measured with `tracemalloc` during a separate build and validation. The aggregate is the maximum fixture peak.

## Aggregate results

Windows measurements are shown below. Linux and the network-disabled image produced the same structural scores. Every strategy passed 9/9 eligibility checks, rejected both ineligible inputs, recorded the expected excluded table, and matched 33/33 original rows, 99/99 cells, and 3/3 table notes. Each exceeded the estimated-token maximum once with a matching oversized notice. Each omitted repeated header context for that row because the original alone exceeded the budget.

| Strategy | Chunks | Mean / median / max tokens | Text positions | Source references | Section boundaries | Requirements | Duplicate source | Context | Build ms | Peak KiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Fixed | 25 | 222.08 / 382 / 583 | 14,585/14,585 | 37/37 | 1/3 | 9/9 | 11.60% | 0.45% | 128.13 | 263.2 |
| Recursive | 25 | 222.16 / 371 / 583 | 14,585/14,585 | 36/36 | 1/3 | 9/9 | 11.61% | 0.45% | 256.50 | 263.7 |
| Structure-aware | 27 | 209.33 / 216 / 583 | 14,585/14,585 | 34/34 | 3/3 | 9/9 | 10.59% | 3.03% | 125.73 | 279.4 |

## Per-fixture results

The failed and unreviewed fixtures produced zero chunks under all three strategies. Each was rejected with its expected reason. A dash marks a metric with no eligible denominator.

| Fixture | Strategy | Chunks | Mean / median / max tokens | Over / flagged | Duplicate source | Context chars / rendered | Build ms | Peak KiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Regulatory sections | Fixed | 4 | 116.50 / 39 / 384 | 0 / 0 | 10.12% | 0/1,862 | 19.98 | 155.4 |
| Oversized clause | Fixed | 10 | 359.80 / 384 / 384 | 0 / 0 | 12.01% | 0/14,392 | 37.14 | 263.2 |
| Segmented table | Fixed | 4 | 346.25 / 382.5 / 583 | 1 / 1 | ? | 100/5,535 | 40.69 | 118.9 |
| Phase 2 ruled table | Fixed | 3 | 17.00 / 10 / 33 | 0 / 0 | 0.00% | 0/197 | 11.56 | 64.6 |
| Reviewed partial | Fixed | 2 | 12.00 / 12 / 13 | 0 / 0 | 0.00% | 0/94 | 10.56 | 49.4 |
| Policy 2020 | Fixed | 1 | 14.00 / 14 / 14 | 0 / 0 | 0.00% | 0/54 | 5.12 | 28.4 |
| Policy current | Fixed | 1 | 14.00 / 14 / 14 | 0 / 0 | 0.00% | 0/54 | 3.09 | 27.6 |
| Regulatory sections | Recursive | 4 | 116.75 / 41 / 381 | 0 / 0 | 10.22% | 0/1,862 | 94.67 | 152.6 |
| Oversized clause | Recursive | 10 | 359.90 / 384 / 384 | 0 / 0 | 12.01% | 0/14,392 | 87.11 | 263.7 |
| Segmented table | Recursive | 4 | 346.25 / 382.5 / 583 | 1 / 1 | ? | 100/5,535 | 55.80 | 118.9 |
| Phase 2 ruled table | Recursive | 3 | 17.00 / 10 / 33 | 0 / 0 | 0.00% | 0/197 | 8.32 | 65.1 |
| Reviewed partial | Recursive | 2 | 12.00 / 12 / 13 | 0 / 0 | 0.00% | 0/94 | 5.35 | 50.1 |
| Policy 2020 | Recursive | 1 | 14.00 / 14 / 14 | 0 / 0 | 0.00% | 0/54 | 2.90 | 28.7 |
| Policy current | Recursive | 1 | 14.00 / 14 / 14 | 0 / 0 | 0.00% | 0/54 | 2.35 | 28.0 |
| Regulatory sections | Structure-aware | 5 | 88.60 / 14 / 377 | 0 / 0 | 0.00% | 99/1,765 | 13.98 | 152.8 |
| Oversized clause | Structure-aware | 10 | 365.20 / 384 / 384 | 0 / 0 | 12.01% | 210/14,602 | 36.55 | 279.4 |
| Segmented table | Structure-aware | 5 | 283.20 / 358 / 583 | 1 / 1 | ? | 222/5,656 | 50.52 | 141.5 |
| Phase 2 ruled table | Structure-aware | 3 | 27.00 / 20 / 43 | 0 / 0 | 0.00% | 120/317 | 7.74 | 66.0 |
| Reviewed partial | Structure-aware | 2 | 16.00 / 16 / 17 | 0 / 0 | 0.00% | 32/126 | 8.99 | 50.6 |
| Policy 2020 | Structure-aware | 1 | 14.00 / 14 / 14 | 0 / 0 | 0.00% | 0/54 | 4.87 | 28.7 |
| Policy current | Structure-aware | 1 | 14.00 / 14 / 14 | 0 / 0 | 0.00% | 0/54 | 3.07 | 27.9 |

| Fixture | Strategy | Text positions | Source refs | Section boundaries | Requirements | Rows | Cells | Notes | Excluded tables | Eligibility violations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Regulatory sections | Fixed | 1,652/1,652 | 16/16 | 1/3 | 3/3 | ? | ? | ? | 0 | 0 |
| Oversized clause | Fixed | 12,664/12,664 | 10/10 | ? | 2/2 | ? | ? | ? | 0 | 0 |
| Segmented table | Fixed | ? | 4/4 | ? | ? | 30/30 | 90/90 | 2/2 | 0 | 0 |
| Phase 2 ruled table | Fixed | 67/67 | 3/3 | ? | 1/1 | 3/3 | 9/9 | 1/1 | 0 | 0 |
| Reviewed partial | Fixed | 94/94 | 2/2 | ? | 1/1 | ? | ? | ? | 1 | 0 |
| Policy 2020 | Fixed | 54/54 | 1/1 | ? | 1/1 | ? | ? | ? | 0 | 0 |
| Policy current | Fixed | 54/54 | 1/1 | ? | 1/1 | ? | ? | ? | 0 | 0 |
| Regulatory sections | Recursive | 1,652/1,652 | 15/15 | 1/3 | 3/3 | ? | ? | ? | 0 | 0 |
| Oversized clause | Recursive | 12,664/12,664 | 10/10 | ? | 2/2 | ? | ? | ? | 0 | 0 |
| Segmented table | Recursive | ? | 4/4 | ? | ? | 30/30 | 90/90 | 2/2 | 0 | 0 |
| Phase 2 ruled table | Recursive | 67/67 | 3/3 | ? | 1/1 | 3/3 | 9/9 | 1/1 | 0 | 0 |
| Reviewed partial | Recursive | 94/94 | 2/2 | ? | 1/1 | ? | ? | ? | 1 | 0 |
| Policy 2020 | Recursive | 54/54 | 1/1 | ? | 1/1 | ? | ? | ? | 0 | 0 |
| Policy current | Recursive | 54/54 | 1/1 | ? | 1/1 | ? | ? | ? | 0 | 0 |
| Regulatory sections | Structure-aware | 1,652/1,652 | 12/12 | 3/3 | 3/3 | ? | ? | ? | 0 | 0 |
| Oversized clause | Structure-aware | 12,664/12,664 | 10/10 | ? | 2/2 | ? | ? | ? | 0 | 0 |
| Segmented table | Structure-aware | ? | 5/5 | ? | ? | 30/30 | 90/90 | 2/2 | 0 | 0 |
| Phase 2 ruled table | Structure-aware | 67/67 | 3/3 | ? | 1/1 | 3/3 | 9/9 | 1/1 | 0 | 0 |
| Reviewed partial | Structure-aware | 94/94 | 2/2 | ? | 1/1 | ? | ? | ? | 1 | 0 |
| Policy 2020 | Structure-aware | 54/54 | 1/1 | ? | 1/1 | ? | ? | ? | 0 | 0 |
| Policy current | Structure-aware | 54/54 | 1/1 | ? | 1/1 | ? | ? | ? | 0 | 0 |

The structure-aware strategy preserved all three annotated section boundaries, compared with one for either baseline. All three kept the same nine requirements intact, including the multi-block regulatory deadline and retention requirement. Both baselines merged cross-section text where their windows allowed. Heading and header context increased rendering overhead for the structure-aware strategy. The segregated oversized table row measured 583 estimated tokens and was flagged by all strategies. The row remained intact and its original source range stayed available. Automatic financial table reconstruction and retrieval accuracy are outside the measured work. These structural measurements give a baseline for later evaluation with independent query and relevance judgments.

## Engineering validation

Collection compared the starting commit and final tree and preserved all 249 existing test identifiers. The final suite adds 25 cases. The real PostgreSQL test verifies an explicitly requested earlier run, a distinct later run, wrong-version rejection, historical successor boundaries, exact chunk replay and unchanged extraction history.

| Command | Result |
| --- | --- |
| `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | Passed on Windows and Linux. Strict MyPy checked 62 source files. |
| `python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | Windows 224 passed at 91.95%. Linux 224 passed at 92.13%. |
| `python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs -s` | Windows 274 passed at 93.58%. Linux used `--database-service` and passed 274 at 93.70%. Zero required skips on both. The existing 90% requirements passed. |
| `python scripts/evaluate_native_pdfs.py --repeats 1` | Both platforms matched 14/14 outcomes, 34/34 block order, attribution and sections, 9/9 table cells and three OCR routing suggestions. Zero edits over 830 characters. |
| `python scripts/evaluate_ocr.py --require-engine` | Both platforms matched 13 OCR and one native route. Recognition succeeded on 12/12 text pages, CER was 6/979, WER was 1/127, and source page and region matches were 36/36. |
| `python -m scripts.benchmark_ingestion` | Both slot counts reached nine terminal jobs, eight completed and one intentional failure, with one recovered retry and zero lost jobs or duplicate versions/runs. Linux used `--database-service`. Persistence round trips and disposable migration exercises passed in the full suites. |
| `python -m scripts.evaluate_chunks --repeats 5` | Windows, Linux and the read-only network-disabled image ran the complete synthetic comparison. The tests also block socket connections during evaluation. |
| `python -m alembic history` | Verified base → `0001_enable_vector` → `0002_document_persistence` → `0003_durable_ingestion`. Task 301 adds no migration. |
| `docker build --progress plain --tag bankintel-ai:task301-release .` and `python scripts/validate_container.py --image bankintel-ai:task301-release --skip-build` | Standard OCI build and smoke passed. The runtime uses UID/GID 10001, explicit migration head, healthy API readiness and liveness and graceful API and worker shutdown. |
| `docker run --pull never --rm --network none --read-only --tmpfs /tmp:mode=1777` with read-only script and synthetic fixture mounts | Mandatory OCR and chunking passed using the packaged Linux application. |
| `python scripts/audit_dependencies.py constraints-windows-py311.txt` and with `--dev`. Repeat for `constraints-linux-py311.txt`. | All four Python package audits reported no known vulnerabilities. OS packages and native-library advisories are outside these scans. |


The final local image was `sha256:32cbe0467a441a3d1b9f3c4719a7ad487bc4fc469ece8a49e2b7946b86a908ba` with a size of 337,424,266 bytes. The packaged offline run and Windows had identical canonical serialization hashes for all 21 eligible fixture and strategy pairs. The overlap regression also passed 300 seeded strategy runs using varied block lengths, separators and budgets.

The packaged offline commands use repository paths on the host and read-only mount targets inside the container.

```bash
docker run --pull never --rm --network none --read-only --tmpfs /tmp:mode=1777 \
  --mount "type=bind,source=$PWD/scripts,target=/work/scripts,readonly" \
  --mount "type=bind,source=$PWD/tests/fixtures,target=/work/tests/fixtures,readonly" \
  bankintel-ai:task301-release python /work/scripts/evaluate_ocr.py --require-engine

docker run --pull never --rm --network none --read-only --tmpfs /tmp:mode=1777 --workdir /work \
  --mount "type=bind,source=$PWD/scripts,target=/work/scripts,readonly" \
  --mount "type=bind,source=$PWD/tests/fixtures,target=/work/tests/fixtures,readonly" \
  bankintel-ai:task301-release python -m scripts.evaluate_chunks --repeats 5
```

The repository scan resolved 139 relative Markdown link targets and parsed all 10 Mermaid diagrams. Git whitespace checks, credential pattern checks, and private-path and model-weight exclusions passed. The development database's read-only revision remained `0003_durable_ingestion`, and the existing `bankintel_postgres_data` volume retained its `2026-11-25T23:38:22Z` creation timestamp. The working tree remains uncommitted on `Rag`. CI settings, dependency pins, the Dockerfile, Phase 2 document modules and migrations were preserved.

## Changed files and follow-through

- Added `src/bankintel/retrieval/__init__.py`, `contracts.py`, `evidence.py`, `tokens.py`, `rendering.py`, `text.py`, `tables.py`, `chunking.py` and `validation.py`.
- Added `scripts/chunking_fixtures.py`, `scripts/evaluate_chunks.py` and `tests/unit/test_chunking.py`. Extended `tests/integration/test_document_persistence.py`.
- Added the architecture, ADR and this report. Updated `README.md`, `docs/roadmap.md` and `docs/technical-debt.md`.

The code-point estimate requires model-specific calibration. Sentence splitting uses limited English punctuation rules. Oversized fallback can divide a word or grapheme sequence while retaining exact offsets. Uncertain table structure remains excluded and original text can still contain extractor errors. The benchmark has synthetic evidence only. These results leave retrieval, model selection, publication, authorization, and public-corpus accuracy evaluation to their scheduled work. Task 302 can take an explicitly selected `ChunkSet`, preserve its scope and provenance on derivatives, and use a versioned `TokenCounter` with matching configuration before measuring model input sizes.
