# Task 304 hybrid retrieval evaluation

Task 304 adds a governed parent-level candidate service using PostgreSQL lexical rank and E5 exact cosine. Results preserve each branch's original score, rank and selected generation, and the semantic branch's winning segment and model identity. The same sealed source evidence is checked again before release. [Architecture](../docs/architecture/14-hybrid-retrieval.md) · [Decision](../docs/adr/0014-hybrid-retrieval-and-rank-fusion.md)

## Corpus and experiment

The committed Task 303 baseline was clean at `69ded3f` on `Rag`. The evaluator reuses the unchanged Task 302/303 judgment file and checks the actual rebuilt parent IDs. The SHA-256 is `1f2dab4d4e82e4ef3b5be0de448e1ea38641cf026768d4809e5ecc7871a90675`. There are 29 frozen parent candidates. Development has 40 answerable and two unanswerable queries. The regression holdout has 20 answerable and two unanswerable queries. Both splits use synthetic data. The holdout has been evaluated in earlier tasks. [Frozen judgments](../tests/fixtures/embedding/judgments-v1.json) · [Task 303 benchmark](retrieval-baseline-evaluation.md)

The grid uses 10 configurations covering smoothing 10, 30 and 60, lexical to semantic ratios 0.5:1, 1:1 and 2:1, and symmetric branch depths 5, 10 and 20. A one-factor sweep plus three interaction points controls the number of trials. Both branches use the same trusted query scope and return verified PostgreSQL ranks. The evaluator captures each ranking at depth 20 and replays deterministic prefixes for the grid. It checks live service order against that replay on six queries per latency cell. Final depth is 10 throughout. The conventional baseline uses equal weights, k=60 and depth 20 per branch.

Selection sorts by development nDCG@10, then Recall@3, MRR@10, exact-reference precision, smaller total branch depth, smaller smoothing constant and configuration ID. The held command requires the saved development report and validates the original judgments hash and frozen configuration. The exact-reference variant is an opt-in experiment determined on development and carried into the regression run through that report.

Metrics macro-average answerable queries. Recall divides distinct correctly judged hits by relevant parents, precision divides hits by the returned depth up to K, MRR uses the first relevant rank, and nDCG uses graded relevance. Candidate recall measures the branch union before final truncation. The optional exact guard measures the retained union after the guard. Each condition reports distinct returned parents and the same frozen denominator.

## Development selection

The selected ordinary configuration is `k10-w0.5-d10` with smoothing 10, lexical weight 0.5, semantic weight 1, and depth 10 for each branch. It matched E5 on every answerable development query by nDCG@10 and used the stated tie-break across the best-scoring configurations. It is a provisional candidate-generation configuration.

| Configuration | N | Recall@1 | Recall@3 | MRR@10 | nDCG@10 | Candidate recall | Probe precision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| k10-w0.5-d10 | 40 | 0.850 | 1.000 | 0.938 | 0.949 | 1.000 | 14/29 |
| k10-w1-d20 | 40 | 0.800 | 1.000 | 0.912 | 0.930 | 1.000 | 14/29 |
| k30-w0.5-d10 | 40 | 0.850 | 1.000 | 0.938 | 0.949 | 1.000 | 14/29 |
| k30-w1-d20 | 40 | 0.800 | 1.000 | 0.912 | 0.930 | 1.000 | 14/29 |
| k30-w2-d10 | 40 | 0.775 | 1.000 | 0.900 | 0.926 | 1.000 | 14/29 |
| k60-w0.5-d20 | 40 | 0.850 | 1.000 | 0.938 | 0.949 | 1.000 | 14/29 |
| k60-w1-d10 | 40 | 0.800 | 1.000 | 0.912 | 0.930 | 1.000 | 14/29 |
| k60-w1-d20 | 40 | 0.800 | 1.000 | 0.912 | 0.930 | 1.000 | 14/29 |
| k60-w1-d5 | 40 | 0.800 | 1.000 | 0.912 | 0.930 | 1.000 | 14/29 |
| k60-w2-d20 | 40 | 0.775 | 1.000 | 0.900 | 0.926 | 1.000 | 14/29 |

## Comparative ranking quality

| Split | Method | N | R@1 | R@3 | R@5 | R@10 | P@1 | P@3 | P@5 | P@10 | MRR@10 | nDCG@10 | Candidate recall | Distinct parents | Empty queries |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Development | English field lexical | 40 | 0.725 | 1.000 | 1.000 | 1.000 | 0.750 | 0.421 | 0.323 | 0.278 | 0.871 | 0.902 | 1.000 | 29/29 | 1 |
| Development | E5 exact cosine | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.195 | 0.938 | 0.949 | 1.000 | 28/29 | 1 |
| Development | Equal RRF | 40 | 0.800 | 1.000 | 1.000 | 1.000 | 0.825 | 0.417 | 0.290 | 0.195 | 0.912 | 0.930 | 1.000 | 27/29 | 1 |
| Development | Selected RRF | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.195 | 0.938 | 0.949 | 1.000 | 28/29 | 1 |
| Development | Selected RRF with guard | 40 | 0.850 | 1.000 | 1.000 | 1.000 | 0.875 | 0.417 | 0.290 | 0.195 | 0.938 | 0.949 | 1.000 | 28/29 | 1 |
| Regression holdout | English field lexical | 20 | 0.650 | 0.950 | 1.000 | 1.000 | 0.650 | 0.342 | 0.250 | 0.197 | 0.813 | 0.861 | 1.000 | 28/29 | 0 |
| Regression holdout | E5 exact cosine | 20 | 0.850 | 1.000 | 1.000 | 1.000 | 0.850 | 0.333 | 0.200 | 0.100 | 0.917 | 0.938 | 1.000 | 27/29 | 0 |
| Regression holdout | Equal RRF | 20 | 0.800 | 1.000 | 1.000 | 1.000 | 0.800 | 0.333 | 0.200 | 0.100 | 0.900 | 0.926 | 1.000 | 28/29 | 0 |
| Regression holdout | Selected RRF | 20 | 0.800 | 1.000 | 1.000 | 1.000 | 0.800 | 0.333 | 0.200 | 0.100 | 0.892 | 0.920 | 1.000 | 27/29 | 0 |
| Regression holdout | Selected RRF with guard | 20 | 0.800 | 1.000 | 1.000 | 1.000 | 0.800 | 0.333 | 0.200 | 0.100 | 0.892 | 0.920 | 1.000 | 27/29 | 0 |

Relative to E5 by per-query nDCG@10, selected RRF had 0 improved, 0 regressed and 40 tied on development and 0 improved, 1 regressed and 19 tied on the regression holdout. Windows and Linux reproduced these ranking metrics on both splits. The conventional equal-weight baseline had 0 improved, 2 regressed and 38 tied on development and 1 improved, 1 regressed and 18 tied on the holdout.

### Ranking by category

| Split | Category | N | Lexical nDCG@10 | E5 nDCG@10 | Equal RRF nDCG@10 | Selected RRF nDCG@10 | Selected Recall@1 | Candidate recall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Development | access | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | acronym | 2 | 0.815 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | aml | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | credit | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | date | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | direct | 4 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | hard_negative | 7 | 0.665 | 0.789 | 0.736 | 0.789 | 0.429 | 1.000 |
| Development | multiple | 2 | 0.960 | 0.898 | 0.898 | 0.898 | 0.500 | 1.000 |
| Development | numeric | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | paraphrase | 5 | 0.852 | 1.000 | 0.926 | 1.000 | 1.000 | 1.000 |
| Development | regulatory | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | section | 4 | 0.908 | 0.908 | 0.908 | 0.908 | 0.750 | 1.000 |
| Development | table | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Development | version | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | access | 1 | 0.431 | 1.000 | 0.631 | 0.631 | 0.000 | 1.000 |
| Regression holdout | acronym | 2 | 0.815 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | credit | 1 | 0.631 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | hard_negative | 4 | 0.631 | 0.690 | 0.723 | 0.690 | 0.250 | 1.000 |
| Regression holdout | numeric | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | paraphrase | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | regulatory | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | section | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Regression holdout | table | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

### Representative changes

| Split | Query | Judged relevance | E5 top three | Selected top three | E5 nDCG@10 | Selected nDCG@10 |
| --- | --- | --- | --- | --- | --- | --- |
| Development | aml-1 | aml (2) | aml, cashvariance, tokeninternal | aml, cashvariance, tokeninternal | 1.000 | 1.000 |
| Development | aml-2 | aml (2) | aml, tokeninternal, staff | aml, tokeninternal, staff | 1.000 | 1.000 |
| Development | aml-3 | aml (2) | aml, dispute, failtrade | aml, dispute, failtrade | 1.000 | 1.000 |
| Regression holdout | disputes-1 | dispute (2) | dispute, tokenpublic, marketing | tokenpublic, dispute, marketing | 1.000 | 0.631 |
| Regression holdout | verification-1 | kyc (2) | kyc, vendor, allowance | kyc, allowance, marketing | 1.000 | 1.000 |
| Regression holdout | verification-2 | kyc (2) | kyc, vendor, marketing | kyc, marketing, retention | 1.000 | 1.000 |
| Regression holdout | verification-3 | kyc (2) | kyc, marketing, retention | kyc, marketing, retention | 1.000 | 1.000 |

Against field-weighted lexical, selected RRF improved six development queries, regressed one and tied 33. On the holdout it improved four, regressed one and tied 15. For `vendor-4`, selected RRF placed the judged vendor evidence first while lexical placed it third. On `allowance-4`, conventional RRF moved the relevant allowance policy from E5 rank three to rank two. For `disputes-1` both fused configurations put `tokenpublic` ahead of the judged `dispute` evidence, which E5 placed first.

### Supplemental exact references

The same 16 synthetic probes were run outside each frozen split. Fourteen have a single expected parent and two have no authorized literal match. The cases span circular suffixes, signed amounts, policy IDs, section IDs, reporting periods, numeric thresholds and current versus superseded versions. The two absent probes request a current search for the superseded `rev-1` and the nonexistent identifier `POL-RSK-11`. The 2023 historical scope separately verifies `rev-1` and the current scope verifies `rev-2`.

| Method | First expected parent | Relevant / returned including absent probes | Precision | Unauthorized results |
| --- | --- | --- | --- | --- |
| English field lexical | 14/14 | 14/14 | 1.000 | 0 |
| E5 exact cosine | 12/14 | 14/29 | 0.483 | 0 |
| Equal RRF | 14/14 | 14/29 | 0.483 | 0 |
| Selected RRF | 14/14 | 14/29 | 0.483 | 0 |
| Selected RRF with guard | 14/14 | 14/14 | 1.000 | 0 |

E5's two first-place errors were the `SEC-12.40` section and the `2.50%` threshold. RRF promoted both expected records to first place but retained the near matches. The guard removed all 15 irrelevant returns across the 16 probes. The lexical and guarded variants both returned all 14 expected records. The audited Linux outputs had zero unauthorized results, including 0/403 selected results on development and 0/249 on the holdout. The lexical counts were 0/254 and 0/159. These counts include the supplemental probes. Each platform also passed the PostgreSQL scope tests.

The reference guard uses the existing exact index and preserves semantic-only candidates when lexical generation coverage is incomplete. Exact matching can miss an identifier in prose when a sentence-final period directly touches the identifier. The development integration fixture exposed this boundary before its governed reference case was tested with a supported delimiter. The guard remains opt-in. Its supplemental precision reflects only these layouts and its accepted query forms.

### Unanswerable queries

All four frozen cases below have zero judged relevant parents. Counts and leading raw scores are shown by method. Lexical and semantic score scales and directional meanings are distinct. RRF has no calibrated answerability interpretation.

| Split | Query | Lexical candidates / leading score | E5 candidates / leading distance | Equal RRF candidates / leading score | Selected RRF candidates / leading score |
| --- | --- | --- | --- | --- | --- |
| Development | no-safe-date | 0 / — | 0 / — | 0 / — | 0 / — |
| Development | no-internal-export | 4 / 0.733 | 11 / 0.198 | 11 / 0.032 | 10 / 0.129 |
| Regression holdout | no-such-metric | 2 / 0.688 | 20 / 0.204 | 20 / 0.033 | 11 / 0.133 |
| Regression holdout | no-values | 6 / 0.615 | 20 / 0.224 | 20 / 0.032 | 11 / 0.129 |

## Latency and execution modes

Values are milliseconds and describe six warmed regression-holdout queries per depth and mode on the same local host. The evaluator alternates mode order. The standalone Windows process used loopback PostgreSQL. Its Linux equivalent used a read-only E5 mount and a PostgreSQL Unix socket with networking disabled on both containers. The modes used the same frozen candidate choices. The build, benchmarking and regression work on the host could overlap, so timing reflects those local conditions. Stage medians are computed independently.

| Platform | Depth and mode | N | Lexical branch | Semantic branch | Lexical SQL | E5 encoding | Semantic SQL | Fusion | Source reconstruction | Final recheck | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| linux | d5-concurrent | 6 | 3296.727 | 3457.116 | 63.601 | 75.188 | 34.514 | 1.041 | 20.411 | 360.763 | 3844.803 |
| linux | d5-sequential | 6 | 1740.818 | 1521.012 | 47.909 | 52.497 | 25.488 | 0.962 | 23.114 | 386.731 | 3615.083 |
| linux | d10-concurrent | 6 | 3712.830 | 3882.151 | 79.488 | 126.746 | 33.766 | 2.047 | 45.048 | 638.190 | 4656.782 |
| linux | d10-sequential | 6 | 1800.000 | 1729.295 | 43.302 | 49.734 | 26.212 | 1.658 | 31.305 | 559.476 | 4192.920 |
| linux | d20-concurrent | 6 | 2647.132 | 2728.420 | 47.060 | 56.741 | 23.897 | 2.146 | 79.547 | 473.949 | 3256.889 |
| linux | d20-sequential | 6 | 1482.879 | 1637.497 | 41.685 | 45.410 | 20.671 | 2.442 | 58.587 | 523.763 | 3716.815 |
| windows | d5-concurrent | 6 | 1998.722 | 1998.058 | 52.367 | 32.997 | 22.660 | 0.616 | 13.656 | 405.377 | 2412.247 |
| windows | d5-sequential | 6 | 1581.810 | 1609.890 | 48.545 | 25.128 | 13.600 | 0.750 | 10.104 | 367.233 | 3653.821 |
| windows | d10-concurrent | 6 | 1829.358 | 1842.394 | 57.615 | 30.911 | 18.928 | 1.164 | 21.016 | 543.589 | 2388.901 |
| windows | d10-sequential | 6 | 1574.454 | 1627.827 | 46.715 | 25.467 | 15.037 | 1.400 | 19.140 | 540.124 | 3705.345 |
| windows | d20-concurrent | 6 | 2272.098 | 2344.132 | 51.271 | 31.903 | 16.183 | 1.828 | 40.819 | 641.603 | 2991.374 |
| windows | d20-sequential | 6 | 1726.437 | 1788.536 | 44.384 | 27.028 | 16.332 | 1.405 | 41.007 | 611.762 | 4096.410 |

At depth 10, concurrent and sequential medians were 4656.8 and 4192.9 ms on Linux, and 2388.9 and 3705.3 ms on Windows. The held-run evaluator process peak resident memory was 522.5 MiB on Linux and 506.1 MiB on Windows. This includes publication, model loading and warm evaluation. Sequential stays the default to cap database fan-out. Concurrency is available as an explicit option for measured pool capacity. These timings are descriptive for the small corpus.

## Scope and failure validation

The real PostgreSQL tests exercise both engines on published generations before fusion. A higher-ranking Internal candidate was excluded in a Public-only scope. The suite checks distinct parents for identical text in different documents and scopes, authorized one-branch coverage, historical dates, a successor created before final release, exact table reconstruction with an empty cell and footnote, failed and unreviewed evidence, a foreign run and uncertain table structure. The tested mismatch and stale outcomes return a safe issue and no evidence. Explicit model-unavailable degradation retains only authorized lexical output and reports the failed semantic branch. Selected generation missing, incompatible chunk set, authorization failure, timeout and database failure stay fail-closed.

## Infrastructure investigation

The Windows ingestion retry test originally compared against a live 100 ms readiness window. Elapsed wall-clock time could cross that boundary between database reads. The test now checks exactly one microsecond before readiness and equality using a controlled SQL readiness instant. It still verifies the actual persisted 100 ms backoff, recovery and exhaustion against PostgreSQL. Production lease clocks and retry scheduling keep their original behavior.

Hosted runs 46075703018 and 46119946098 are failed with zero jobs. GitHub CLI labels them likely workflow-file failures. `actionlint` reproduced a concrete invalid job-level use of `runner.temp` in the embedding job, and GitHub's context table confirms the restriction. The corrected workflow writes the derived path from the runner step to `GITHUB_ENV`, retaining mandatory inference, dependency, database and coverage gates. This is a locally verified configuration fix. The older hosted runs provide no application test results. Repository Actions are enabled. Their job metadata provides no evidence of a billing or quota failure. No workflow run has executed the corrected file. [Task 302 run](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46075703018) · [Task 303 run](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46119946098) · [Context availability](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#context-availability) · [GitHub environment file](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#setting-an-environment-variable)

## Release validation

| Check | Windows 11 x64 | Linux x64 |
| --- | --- | --- |
| Non-database suite | 257 passed, 63 deselected, 92.07% | 257 passed, 63 deselected, 92.19% |
| Full suite with required PostgreSQL | 320 passed, 93.82% | 320 passed, 93.93% |
| Required E5 runtime suite | 3 passed, 7.85 s | 3 passed, 13.52 s |
| Runtime, development and optional CPU audit | All three passed | All three passed |
| Native PDF, OCR, chunking and E5 regressions | Passed | Passed |
| Task 303 retrieval regression | Holdout reproduced | Development and holdout reproduced |

The original 301 test identifiers are preserved. Fifteen unit cases and four PostgreSQL tests were added. Both full runs passed the unchanged 90% floor with zero required skips. Pip checks, Ruff lint and formatting, and strict mypy passed on both platforms. The initial Windows full run exposed the sentence-final token boundary in the new exact-reference fixture. After testing the supported delimiter, the final full suite passed. An earlier Linux validation began before the formatting pass and stopped on Ruff. The final run used the formatted checkout. Initial Unix socket setup retries used scratch services and the final offline run used PostgreSQL's initialized socket directory.

Both platforms matched the Phase 2 and Phase 3 totals. Native PDF matched 14/14 page states and 9/9 table cells. OCR recognized 12/12 expected text pages and matched 36/36 regions, with six character edits over 979 characters and one word edit over 127 words. All three chunking methods preserved 14,585/14,585 expected characters and 99/99 table cells. The E5 embedding holdout reproduced Recall@1 of 0.850 and nDCG@10 of 0.938. The Task 303 commands reproduced English field and E5 nDCG@10 of 0.902 and 0.949 on development and 0.861 and 0.938 on the holdout. All six dependency audits reported no known vulnerabilities.

The standard container built and passed API health, worker startup and shutdown, head migration and network-disabled OCR. Image ID `sha256:dcf3d6074aa10699f98cb1dfb22eaba14e1502228eb8488af352764cc9fb1cc4`, size 337,743,931 bytes, UID and GID 10001. Migration checks exercised the existing chain through `0005_lexical_retrieval` on disposable PostgreSQL. The development database kept revision `0005_lexical_retrieval` and the existing `bankintel_postgres_data` volume retained its creation timestamp. E5 provisioning verified revision `ffb93f3bd4047442299a41ebb6fa998a38507c52` and manifest SHA-256 `9c77d9d0f0dcc5cb9b3bda9b270acf52368bd4a7806828f9fadbd6e0d320e040` before inference. Local validation checked 174 link targets, parsed 13 Mermaid diagrams and verified common credential pattern exclusions and ignored model, artifact and environment paths.

### Commands

Use the project environment on Windows and the Linux test container with the pinned OS and embedding constraints. Use a fresh, explicitly marked disposable database for migration and benchmark commands. The Linux PostgreSQL tests add `--database-service`. Set `BANKINTEL_MODEL_ROOT` and `BANKINTEL_EMBEDDING_MODEL=e5` for the required model tests.

```text
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m alembic history
python -m alembic upgrade head
python scripts/evaluate_native_pdfs.py --repeats 1 --output <scratch>/native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output <scratch>/chunks.json
python -m scripts.provision_embedding --model e5 --root models/task302
python -m pytest tests/embedding_runtime.py -q
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output <scratch>/e5.json
python -m scripts.evaluate_retrieval --split dev --model-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/retrieval-dev.json
python -m scripts.evaluate_retrieval --split held --selected-profile english-field --model-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/retrieval-held.json
python -m scripts.evaluate_hybrid --split dev --model-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/hybrid-dev.json
python -m scripts.evaluate_hybrid --split held --selection <scratch>/hybrid-dev.json --model-root models/task302 --artifact-root <scratch>/artifacts --output <scratch>/hybrid-held.json
python scripts/audit_dependencies.py constraints-windows-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build -t bankintel-ai:task304-app .
python scripts/validate_container.py --image bankintel-ai:task304-app --skip-build
actionlint -color
git diff --check
git status --short --branch
```

The Linux offline evaluators mounted the model at `/models`, used a socket in `/var/run/postgresql` and ran with `docker run --network none`. The Windows evaluator used a random loopback-only PostgreSQL port. Task 303 development reran on Linux and the holdout reran on both platforms. The repo remains uncommitted on `Rag` tracking `origin/Rag` at `69ded3f`.

## Files and handoff

- Added `src/bankintel/retrieval/fusion.py` and `hybrid.py`. Extended `search_contracts.py`, `service.py`, `search_sql.py` and `lexical_terms.py` to verify both branches and reuse exact-reference parsing.
- Added `scripts/evaluate_hybrid.py`, `tests/unit/test_hybrid.py` and four real PostgreSQL integration scenarios in `tests/integration/test_retrieval.py`. Updated `tests/integration/test_ingestion.py` for deterministic retries and `.github/workflows/ci.yml` for the hosted configuration error.
- Added ADR 0014, architecture 14 and this report. Updated README, roadmap, local runbook and debt register.
- Reused the published Task 301–303 storage, constraints and E5 runtime. Alembic remains at `0005_lexical_retrieval`.

Task 305 can consume `HybridResults.results` at an explicit candidate budget with exact source evidence and both component ranks. Confidence in source eligibility comes from the existing policy and final verification. RRF magnitude has no calibrated interpretation for answerability.

## Task 307 corpus specification

Reserve a separately versioned pool of synthetic and approved redistributable records. Freeze each record hash, version/run, parent identity, access scope and date state. Include numeric and table lookups, near identifiers, conflicting policy versions, unknown dates, ambiguous requests, scope-denied relevant documents and answerable multi-evidence requests. Independent reviewers should annotate graded parent relevance and absence of an authorized answer using explicit rubrics and a second adjudicator. Freeze deduplicated question groups and relevance grades with a signed manifest before final measurement. Keep test queries and judgments inaccessible during tuning, record corpus denominators and access failures, and release method comparisons only after configuration freeze.
