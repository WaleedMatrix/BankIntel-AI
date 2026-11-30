
# Task 303 retrieval baseline evaluation

Task 303 adds separate internal PostgreSQL lexical and E5 semantic services. The common result preserves the selected version, extraction run, parent, matched segment where applicable, and exact source provenance. The ranking paths share the trusted candidate scope. [Architecture](../docs/architecture/13-retrieval-services.md) · [Decision](../docs/adr/0013-lexical-and-semantic-retrieval.md)

## Scope and baseline

Work started on a clean `Rag` branch at `cdeb3baa660eb287c9766ebf4bb614789a265b2e`. The baseline had 291 standard tests and three separately required, genuine E5 tests. A hosted run for the Task 302 commit became visible during validation. Run 46075703018 failed before any jobs started. GitHub CLI reported a likely workflow file issue. Task 303 results below come from local validation.

The evaluator reuses [Task 302 judgment version 1](../tests/fixtures/embedding/judgments-v1.json) and verifies the frozen parent identities against rebuilt catalog and run data. The judgment SHA-256 is `1f2dab4d4e82e4ef3b5be0de448e1ea38641cf026768d4809e5ecc7871a90675`. Development has 40 answerable and two unanswerable queries. The regression holdout has 20 answerable and two unanswerable queries. The retained Task 302 held-out queries have already been evaluated. Task 307 should freeze a separate final corpus with independent human judgments before comparing later pipelines.

Exact identifier and signed-amount probes use two separate fictional records. They do not change the frozen pool or its relevance judgments. English and simple dictionaries and uniform and field-weighted native ranks were compared on development. Raw lexical ranks and cosine distances remain distinct. Recall divides hits by judged relevant parents, precision divides hits by returned eligible depth up to K, MRR uses the first relevant rank, and nDCG uses exponential graded gain and logarithmic discount. Query categories use the frozen labels. Answerability remains separate.

## Ranking quality

English field weighting was frozen after the development comparison. It gave the highest lexical development nDCG@10. Its held-out scores tied the uniform English baseline. The real PostgreSQL E5 service reproduced the Task 302 ranking metrics on both splits. Held-out aggregate scores matched across Windows and Linux.

| Platform / split | Method | N | R@1 | R@3 | R@5 | R@10 | P@1 | P@3 | P@5 | P@10 | MRR@10 | nDCG@10 | Distinct parents |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Linux dev | English uniform | 40 | 0.700 | 1.000 | 1.000 | 1.000 | 0.725 | 0.421 | 0.323 | 0.278 | 0.858 | 0.893 | 29/29 |
| Linux dev | English field | 40 | 0.725 | 1.000 | 1.000 | 1.000 | 0.750 | 0.421 | 0.323 | 0.278 | 0.871 | 0.902 | 29/29 |
| Linux dev | Simple uniform | 40 | 0.675 | 0.938 | 0.938 | 1.000 | 0.700 | 0.392 | 0.278 | 0.203 | 0.818 | 0.859 | 25/29 |
| Linux dev | Simple field | 40 | 0.700 | 0.963 | 0.988 | 1.000 | 0.725 | 0.400 | 0.288 | 0.203 | 0.844 | 0.880 | 25/29 |
| Linux dev | E5 cosine | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.195 | 0.938 | 0.949 | 28/29 |
| Linux held | English uniform | 20 | 0.650 | 0.950 | 1.000 | 1.000 | 0.650 | 0.342 | 0.250 | 0.197 | 0.812 | 0.861 | 28/29 |
| Linux held | English field | 20 | 0.650 | 0.950 | 1.000 | 1.000 | 0.650 | 0.342 | 0.250 | 0.197 | 0.812 | 0.861 | 28/29 |
| Linux held | E5 cosine | 20 | 0.850 | 1.000 | 1.000 | 1.000 | 0.850 | 0.333 | 0.200 | 0.100 | 0.917 | 0.938 | 27/29 |
| Windows held | English uniform | 20 | 0.650 | 0.950 | 1.000 | 1.000 | 0.650 | 0.342 | 0.250 | 0.197 | 0.812 | 0.861 | 28/29 |
| Windows held | English field | 20 | 0.650 | 0.950 | 1.000 | 1.000 | 0.650 | 0.342 | 0.250 | 0.197 | 0.812 | 0.861 | 28/29 |
| Windows held | E5 cosine | 20 | 0.850 | 1.000 | 1.000 | 1.000 | 0.850 | 0.333 | 0.200 | 0.100 | 0.917 | 0.938 | 27/29 |

The distinct-parent column counts parents returned anywhere in the split, including unanswerable queries. The denominator is the 29-parent frozen pool. Per-query candidate counts vary with trusted access and effective-date selection.

### Category results

Cells show Recall@1 / nDCG@10. Counts exclude unanswerable questions.

**Development**

| Category | N | English uniform | English field | E5 cosine |
| --- | --- | --- | --- | --- |
| access | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| acronym | 2 | 0.500 / 0.815 | 0.500 / 0.815 | 1.000 / 1.000 |
| aml | 1 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| credit | 1 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| date | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| direct | 4 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| hard_negative | 7 | 0.143 / 0.665 | 0.143 / 0.665 | 0.429 / 0.789 |
| multiple | 2 | 0.500 / 0.960 | 0.500 / 0.960 | 0.500 / 0.898 |
| numeric | 5 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| paraphrase | 5 | 0.600 / 0.852 | 0.600 / 0.852 | 1.000 / 1.000 |
| regulatory | 1 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| section | 4 | 0.750 / 0.908 | 0.750 / 0.908 | 0.750 / 0.908 |
| table | 2 | 0.500 / 0.815 | 1.000 / 1.000 | 1.000 / 1.000 |
| version | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |

**Regression holdout**

| Category | N | English uniform | English field | E5 cosine |
| --- | --- | --- | --- | --- |
| access | 1 | 0.000 / 0.431 | 0.000 / 0.431 | 1.000 / 1.000 |
| acronym | 2 | 0.500 / 0.815 | 0.500 / 0.815 | 1.000 / 1.000 |
| credit | 1 | 0.000 / 0.631 | 0.000 / 0.631 | 1.000 / 1.000 |
| hard_negative | 4 | 0.000 / 0.631 | 0.000 / 0.631 | 0.250 / 0.690 |
| numeric | 3 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| paraphrase | 3 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| regulatory | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| section | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| table | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |

### Exact references and representative failures

| Probe | Expected | English field returned | E5 returned |
| --- | --- | --- | --- |
| CIRC-2025/07 | probe-negative | probe-negative | probe-negative, probe-positive |
| CIRC-2025/70 | probe-positive | probe-positive | probe-positive, probe-negative |
| (£1,250.75) | probe-negative | probe-negative | probe-negative, probe-positive |
| £1,250.75 | probe-positive | probe-positive | probe-positive, probe-negative |

Both methods placed the expected record first for all four probes. The exact lexical path excluded the near match in each case. Exact cosine returned that other eligible record second.

On development query credit-3, lexical ranked the KYC document first for a question about probability of default. E5 ranked the judged credit-quality evidence first. For settlement-2, lexical put the card-batch cutoff first, and E5 put the failed-securities-settlement rule first. On held-out verification-4, lexical led with the marketing refresh, while E5 identified the beneficial ownership control. On collateral-1, lexical led with the general credit-quality rule, and E5 returned the warehouse appraisal control first.

The 60 answerable frozen queries yielded zero unique weighted-lexical top-one wins over E5. The paired reference probes show a separate advantage in narrowing literal matches. Later combined-method evaluation will require independent judgments.

### Unanswerable cases

| Split / query | Eligible parents | English field matches / first | E5 matches / first | Ground-truth condition |
| --- | --- | --- | --- | --- |
| Dev / no-safe-date | 0 | 0 / no_eligible_evidence | 0 / no_eligible_evidence | No eligible dated evidence |
| Dev / no-internal-export | 11 | 4 / tokenpublic | 10 / cutoff | The internal record is outside Public scope |
| Held / no-such-metric | 28 | 2 / allowance | 10 / liquidtest | Semantically similar records are irrelevant |
| Held / no-values | 28 | 6 / allowance | 10 / allowancecalc | The eligible synthetic evidence cannot establish an actual bank result |

The frozen questions produced one no-eligible outcome per method on development. The held-out unanswerable questions all returned candidates. The separate PostgreSQL tests returned no_matches for the unavailable identifier and no_search_terms for English stop-word-only input. Scores carry no calibrated abstention threshold.

## Latency, physical storage and query plans

Linux used a Python 3.11 image on the local Docker host, with eight logical CPUs and 8.23 GB assigned RAM. The Windows host had eight logical CPUs and 16.98 GB physical RAM. The evaluator and PostgreSQL used a shared Unix socket with networking disabled on Linux. Windows used a random verified loopback-only PostgreSQL port. E5 used two configured CPU threads. Measurements use 42 development calls per method and 22 held-out calls per method. Cold means the first request after corpus publication and model setup. Warm values are medians across remaining requests. Scope includes authoritative resolution, chunk reconstruction for identity checking and generation checks.

| Platform / split | Method | N | First total ms | Warm scope ms | Warm embedding ms | Warm ranking ms | Warm source reconstruction ms | Warm total ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Linux dev | English uniform | 42 | 438.562 | 460.947 | 0.000 | 13.265 | 1.014 | 483.977 |
| Linux dev | English field | 42 | 431.547 | 438.774 | 0.000 | 9.316 | 0.986 | 451.687 |
| Linux dev | Simple uniform | 42 | 446.882 | 454.787 | 0.000 | 11.230 | 1.111 | 469.031 |
| Linux dev | Simple field | 42 | 638.406 | 484.057 | 0.000 | 10.940 | 1.161 | 496.228 |
| Linux dev | E5 cosine | 42 | 527.207 | 460.376 | 17.751 | 7.507 | 9.072 | 503.012 |
| Linux held | English uniform | 22 | 1565.235 | 1467.903 | 0.000 | 60.459 | 2.659 | 1524.760 |
| Linux held | English field | 22 | 1523.527 | 1672.281 | 0.000 | 50.514 | 2.574 | 1731.113 |
| Linux held | E5 cosine | 22 | 1996.713 | 1349.300 | 55.586 | 24.332 | 28.445 | 1437.264 |
| Windows held | English uniform | 22 | 2694.393 | 2527.545 | 0.000 | 81.554 | 2.270 | 2638.219 |
| Windows held | English field | 22 | 3832.571 | 2662.341 | 0.000 | 66.612 | 2.468 | 2731.440 |
| Windows held | E5 cosine | 22 | 6457.306 | 1924.439 | 34.595 | 19.124 | 23.484 | 2022.518 |

Standalone E5 model load was 2750.8 ms in the Linux development process, 9542.0 ms in the Linux regression process and 5335.5 ms in the Windows regression process. Local workload contention and caching affect these timings.

| Isolated corpus | Lexical GIN bytes | Lexical table with indexes bytes | Vector table with indexes bytes |
| --- | --- | --- | --- |
| Dev, four profiles and probes | 180224 | 442368 | 188416 |
| Held, two profiles | 90112 | 245760 | 180224 |

Representative plans use EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) for settlement reserve on each engine. The lexical plan chose an ordered-limit sort over nested joins, sequential scans and the ordinal B-tree. The GIN index was available. The exact semantic plan used a window aggregate over sorted candidates, with the parent limit above it. PostgreSQL chose these plans without planner overrides.

| Linux development plan | Rows | Planning ms | Execution ms | Shared hit blocks | Nodes |
| --- | --- | --- | --- | --- | --- |
| lexical | 7 | 1.026 | 2.844 | 149 | Limit, Sort, Nested Loop, Seq Scan, Materialize, Hash Join, Hash, Index Scan on uq_lexical_entry_ordinal |
| semantic | 10 | 0.843 | 0.960 | 232 | Limit, Sort, Subquery Scan, WindowAgg, Nested Loop, Hash Join, Seq Scan, Hash, Index Scan on ix_extraction_runs_history, Index Scan on uq_document_version_artifact |

## Governance and persistence

Both engines receive the same authorized candidate selections. The shared resolver applies catalog, run and review policy. The ranking SQL filters eligible generations before scoring and limits. It also checks for a successor added after the initial resolution. Historical lookup preserves the requested date and verifies the indexed date used to derive the parent identity. The explicit publication cutoff excludes unknown publication dates, while current or effective-date-only scopes preserve unknown publication metadata.

Migration `0005_lexical_retrieval` creates lexical generation and parent-entry tables with an atomic seal and GIN index. It keeps original data exclusively in the versioned evidence store. Deterministic replay compares ordered entries, fields and search vectors. Profile or chunk-set changes preserve earlier generations. Semantic search uses Task 302 vectors and exact cosine; it collapses all eligible segments before parent top-K. Reconstruction verifies digests and returns the authoritative original text or full structured table, including physical page, row or note references, and confidence and quality metadata.

The PostgreSQL tests checked the GIN access method, replay and conflict behavior, incomplete publication rollback, exact references, phrase and stop-word behavior, scope and publication rules, stale successor filtering, distinct semantic top-K, ties and structural provenance. An internally classified lexical record won when both access scopes were permitted. Restricting the scope to Public returned the lower-ranked eligible Public record at top-one. The semantic test likewise retained two eligible parents even when another generation was in an excluded scope and several segments had equal top distance. Conflicting source-field and model-input metadata produced a safe evidence mismatch.

## Release validation

| Check | Windows 11 x64 | Linux x64 |
| --- | --- | --- |
| Non-database suite | 242 passed, 59 deselected, 91.95% | 242 passed, 59 deselected, 92.09% |
| Full suite with required PostgreSQL | 301 passed, 93.41%, 148.48 s | 301 passed, 93.59%, 149.95 s |
| Genuine E5 runtime tests | 3 passed, 8.66 s | 3 passed, 8.18 s |
| Standalone ingestion benchmark | 2 passed, 17 deselected | 2 passed, 17 deselected |
| Dependency audits | Runtime, development and optional embedding pins passed | Runtime, development and optional embedding pins passed |

All 291 previously collected tests remain. The 10 new tests include five unit and five PostgreSQL integration tests. Both full runs cleared the existing 90% floor with zero required skips. The first concurrent Windows run had one failure in the existing ingestion retry timing assertion. The 100 ms ready time passed before the worker checked the queue. The isolated Windows rerun passed all 301 with that test unchanged. The ingestion benchmark on both platforms confirmed the expected eight completions, one failure and a recovered retry across nine synthetic jobs.

Native PDF reproduced 14/14 expected pages and 9/9 table cells. OCR reproduced 12/12 expected text pages, 36/36 matched regions, 6/979 character errors and 1/127 word errors. Each chunking strategy preserved 14,585/14,585 expected characters and 99/99 expected cells. The existing E5 holdout evaluation reproduced its ranking metrics. Windows evaluation ran with native Python and loopback-only disposable PostgreSQL. Linux retrieval evaluation used a read-only E5 bundle and PostgreSQL 17 with pgvector. Both containers had networking disabled and communicated through a shared Unix socket.

The full PostgreSQL suite applied migrations 0001 through 0005 and exercised downgrade and re-upgrade on disposable PostgreSQL. The development volume `bankintel_postgres_data` retained its original creation timestamp and revision `0003_durable_ingestion`. The standard application image built and passed smoke checks at revision `0005_lexical_retrieval`, including API health, worker lifecycle and network-disabled OCR. The image ran as UID and GID 10001 and was 337,688,081 bytes. Its ID was `sha256:d1b5e090d502f81e68ec457ad128491fad54d6a664bdbe7def80b140924c5e85`. E5 provisioning verified revision `ffb93f3bd4047442299a41ebb6fa998a38507c52` and manifest SHA-256 `9c77d9d0f0dcc5cb9b3bda9b270acf52368bd4a7806828f9fadbd6e0d320e040`. Dependency audits found no known vulnerabilities in the audited pins.

Local verification checked 161 Markdown link targets, rendered 12 Mermaid diagrams, verified private-path ignores and confirmed that tracked PDFs are synthetic fixtures. Git whitespace checks passed. The ignored paths include `.env`, `.venv/`, `/artifacts/` and `/models/`. Local work remains uncommitted on `Rag` at the Task 302 commit, tracking `origin/Rag`. No Task 303 hosted CI run exists.

### Reproduction commands

Run from the project virtual environment with the existing disposable database configuration. Linux passed `--database-service --cov-fail-under=90` on the full suite. Windows used the disposable local Compose database and separately applied `coverage report --fail-under=90` to the full suite data. Set `BANKINTEL_EMBEDDING_MODEL=e5` and `BANKINTEL_MODEL_ROOT` to the verified bundle before the runtime tests. In Linux offline runs the verified model was mounted at `/models`.

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-report=term-missing -rs -s
python -m coverage report --fail-under=90
python -m alembic history
python scripts/evaluate_native_pdfs.py --repeats 1 --output <scratch>/native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.benchmark_ingestion
python -m scripts.evaluate_chunks --repeats 1 --output <scratch>/chunking.json
python -m scripts.provision_embedding --model e5 --root models/task302
python -m pytest tests/embedding_runtime.py -q
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output <scratch>/e5-held.json
python -m scripts.evaluate_retrieval --split dev --model-root models/task302 --artifact-root <scratch>/dev-artifacts --output <scratch>/dev.json
python -m scripts.evaluate_retrieval --split held --selected-profile english-field --model-root models/task302 --artifact-root <scratch>/held-artifacts --output <scratch>/held.json
python scripts/audit_dependencies.py constraints-windows-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build -t bankintel-ai:task303-app .
python scripts/validate_container.py --image bankintel-ai:task303-app --skip-build
git diff --check
git status --short --branch
```

Linux ingestion added `--database-service`. The lexical and semantic splits used independent disposable databases configured with `bankintel.disposable=on` and migrated with `python -m alembic upgrade head`. The development evaluation ran on Linux. The held-out evaluation ran on both platforms with identical ranking scores.

## Files and handoff

- Added internal retrieval contracts, scope resolver, lexical terms and projections, SQL ranking, and service code under `src/bankintel/retrieval/`.
- Added [migration 0005](../migrations/versions/0005_lexical_retrieval.py), the [retrieval evaluator](../scripts/evaluate_retrieval.py), focused unit/service tests and disposable PostgreSQL integration tests.
- Updated Alembic metadata, existing migration and OCI smoke assertions, and the unit coverage profile for the new database-specific modules. The full PostgreSQL suite covers those modules under the same 90% threshold. Refactored evaluation fixture construction for reuse while preserving the frozen judgment bytes and parent identities.
- Added this report, ADR 0013 and architecture 13. Updated README, roadmap, runbook and the technical debt register.

Task 304 can consume the two separate ordered result collections by canonical parent identity, with each score, selection and evidence reference intact. The main limitations are small synthetic denominators, reconstruction cost across broad scopes, parser and exact-pattern limits, and the absence of a calibrated answerability rule. The benchmark reflects local conditions only.
