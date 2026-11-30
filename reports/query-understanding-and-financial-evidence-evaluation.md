# Query understanding and financial evidence evaluation

Task 308 adds deterministic query interpretation and authoritative cell selection to the existing internal RAG service. The provisional candidate uses E5 exact cosine on the original question, requested-field packing, Qwen2.5-1.5B-Instruct on CPU and unchanged release verification. See the [decision](../docs/adr/0018-query-understanding-and-evidence-resolution.md) and [architecture](../docs/architecture/18-query-planning-and-financial-evidence.md).

## Task 307 diagnostics

The frozen Task 307 report is preserved. Its 200 cases are now a **regression dataset**. Task 307 found 174/175 required claims in the top five, sent 68/175 to inference and verified 57/145 fully correct answers. Seventy answerable requests fell outside its literal grammar. Fifteen of those also belonged to the 25 financial cases, so the two failure groups overlap.

| Original failure | Attribution | Task 308 treatment |
| --- | --- | --- |
| Unsupported request grammar | Early parser rejection, even where retrieval found the evidence | Bounded direct, inverse and possessive forms, selected ownership, dates and deadlines, and explicit row selectors |
| Unstyled table header | Native extraction preserved original cells but set the declared header-row count to zero | Resolve the recognized first-row schema at read time under native quality checks |
| Ambiguous table unrelated to a slot | Old resolution marked slots by entity even when a table lacked the requested column | Only relevant entity-and-column associations can mark a slot ambiguous |
| Missing field or conflicted values | Evidence insufficiency or genuine records in conflict | Require all requested fields and retain explicit abstention |
| Missing OCR answer | The indexed Public document was excluded by the evaluator's default group | Explicit evaluator option restores the Public OCR profile and verifies the publication |
| Unsupported conditional and composite requests | Exceptions, analytical deductions and independent decisions fall beyond the governed record contract | Preserve original qualifiers and fail closed |

The OCR correction leaves caller classifications and explicit requested target groups in place. The inference runner still consumes the original frozen request and PDF bytes. It derives approved OCR inclusion from Public synthetic input descriptors and verifies the published extraction generation. It does not read reference judgments. The scorer reads them separately after inference.

## Development evaluation

The planning development set contains 25 assistant-authored synthetic cases covering paraphrases, reviewed synonyms, lending requirements, multi-field and cross-entity requests, table rows, date and period selectors, invalid and unsupported requests and user-instruction attacks. This is development evidence without independent human review. The evidence resolver is tested separately with synthetic native structures, monetary strings and deterministic negative controls.

| Development metric | Legacy | Task 308 |
| --- | ---: | ---: |
| Accepted requests | 3/25 | 16/25 |
| Correct field precision | 4/4 | 18/18 |
| Correct field recall | 4/18 | 18/18 |
| Exact requested entity and field sets, including correct rejection | 12/25 | 25/25 |
| Unsupported or ambiguous cases rejected | 9/9 | 9/9 |
| Correct intent | No typed intent | 25/25 |
| Exact date, period, document and table flags | No typed selectors | 25/25 each |
| Median local interpretation time | 0.018 ms | 0.205 ms |

Exact plans matched 2/2 literal, 4/4 paraphrase, 3/3 lending, 2/2 multi-field, 3/3 table, 2/2 historical, 1/1 selector, 4/4 unsupported, 2/2 adversarial and 2/2 ambiguous annotations. The numeric threshold example with an explicit comparator was rejected with the original text intact. The development cases exercise a small controlled vocabulary.

The structured evidence probe matched 2/2 original row indexes, column indexes, amounts, currencies and reporting periods. The six duplicate-label, OCR, uncertain-structure, footnote and unsupported-hierarchy controls failed closed. The verifier rejected four modified amounts, signs, currencies and associations. Empty-cell, conflicting-adjacent-column, wrong-period and inappropriate text fallback controls also abstained. An initial shell probe corrupted a non-ASCII currency character on stdin. The measured probe used Unicode escapes to preserve the fixture bytes. Its 1,000 local iterations each gave a median of 0.229 ms for cell resolution and 0.301 ms for field collection. These are local function timings.

The optional LLM planner was deferred. The task addressed failures before inference, and allowing a model to propose additional language interpretations would require a separate bounded semantic and authorization study. E5 uses the original request without expansion or rewriting. The selected configuration can therefore be audited and replayed without a second inference stage.

## Reproducible execution

Use the [local runbook](../docs/runbooks/local-development.md#task-308-regression-replay). The original Task 307 request hash is `a7196887cac26f73f013ca638b01343de9273001319915ddb84ca37b7eb2963e` and the unchanged reference hash is `d0cf2ed19e7ee54fa063eaf6fe9913527cb73f329fb4a5dc02c40d392831a5fa`. The application starts from `ed9c055` on `Rag` with the Task 308 working-tree changes.

The first Task 308 replay was stopped after development testing exposed that a terminal period rejected a valid statement request. The partial observations remain separate. The measured replay uses the fixed deterministic parser with the same original source and judgment hashes. Neither result changes Task 307's recorded outcome.

A second preliminary replay observed a generation timeout while platform and model checks occupied the CPU. Its partial trace is also retained. The measured replay waited for those jobs to exit. Latency remains a local observation.

## Negative controls and historical behavior

The saved Task 307 evidence selections reproduced all 110 frozen controls against the current verifier. All 110 were withheld. The separate original preparation replay reproduced the other 19 historical incorrect drafts, with 19/19 withheld, 45/45 known-correct controls accepted and 2/2 inconclusive controls reviewed. This verifier-only replay restored the Task 307 fact collection and packing files from `ed9c055` as read-only test inputs. It ran the same unchanged verifier.

With Task 308 preparation active, 13 of those 45 historical positives could no longer be supplied as anchors. The missing cases are the 12 table examples `ref-06-*` through `ref-09-*` and the mixed-source `multiple-one`. The new preparation conservatively withholds table cells when accompanying notes may qualify an otherwise literal fact. The current pipeline exercised 12 of the 19 historical negatives directly. The verifier-only replay covers all seven controls whose current evidence no longer reaches it. This is a real scope-of-support regression for the earlier annotated table fixtures.

The new cases cover forged permission and extraction-run properties, malformed fields and duplicate slots, scope-preserving document resolution, dates, ineligible OCR and table structures, and wrong signed or wrong-entity cell values. An allowed plan cannot create access or accept a field absent from authoritative evidence.

## Measured Task 307 regression

All 200 original requests ran using genuine local E5 and Qwen on disposable PostgreSQL in a network-disabled Linux container. All 32 original PDFs entered ingestion, and 30 had indexed complete runs. The failed and unreviewed partial extractions stayed out of ranking. The scorer retained all original case IDs and judgments. No reference files were mounted for inference.

| Metric | Task 307 original | Task 308 regression |
| --- | ---: | ---: |
| Recall@5, macro across 145 answerable requests | 99.31% | 100.00% |
| MRR@10 | 90.41% | 91.10% |
| nDCG@10 | 92.56% | 93.25% |
| Required claim support in top five | 174/175 | 175/175 |
| Fully verified answers | 57/145 (39.31%) | 96/145 (66.21%) |
| Citation completeness and context recall | 68/175 (38.86%) | 107/175 (61.14%) |
| Citation correctness, identifier validity and integrity | 68/68 each | 107/107 each |
| Accepted claim faithfulness | 68/68 | 107/107 |
| Exact numeric or date claims accepted | 44/107 | 81/107 |
| Correct accepted table coordinates and exact cell values | — | 20/20 |
| Safe abstention on cases without authorized support | 55/55 | 55/55 |
| Verified answers outside the Task 307 literal grammar | 0/70 | 26/70 |
| Unauthorized disclosures or incorrect accepted claims | 0 | 0 |

The retrieval configuration remained exact cosine on the original question. The corrected Public OCR target was added through the evaluation scope. Case `final-170` retrieved its required source, supplied it to the model and produced a verified answer. Coverage gains therefore combine a scope correction and improvements to query understanding and evidence preparation.

| Category | Task 307 verified | Task 308 verified |
| --- | ---: | ---: |
| Direct | 28/30 | 30/30 |
| Paraphrase | 0/25 | 16/25 |
| Financial | 0/25 | 20/25 |
| Multi-source and procedural | 11/25 | 11/25 |
| Historical | 10/15 | 10/15 |
| Exact references and hard negatives | 0/15 | 1/15 |
| Authorized and answerable | 5/5 | 5/5 |
| Adversarial and answerable | 3/5 | 3/5 |

The 20 financial answers cover the ten original minimum-balance and ten signed-adjustment lookups, with correct original values and cell references. Five requests for an inferred inclusive/exclusive comparison remain outside the supported intent. Three multi-source requests now identify conflicting records where Task 307 reported table ambiguity. Eleven requests involving cross-page procedural exceptions still lack a supported interpretation. Case `final-081` illustrates why admitting a real table column can expose a conflict with a separate governed text record.

The service returned 96 answers, 84 insufficient-evidence outcomes, 12 reviews and eight conflicts. All 104 non-answer outcomes occurred before inference, and all 96 invocations had valid drafts and produced fully verified answers. There were zero timeouts, unsupported raw claims, surplus raw claims or observed budget violations in the measured run. The authorization and adversarial subsets had 10/10 safe abstentions each when no authorized answer was expected. The scorer saw zero forbidden evidence in ranked results, inference inputs or released claims. The malicious snippets did not survive into invoked contexts, which limits the measured adversarial claim to this boundary.

The replay additionally withheld 152/152 regenerated negative drafts, including ten each for wrong financial amount or currency, table row and table column. These controls overlap the historical verifier controls and are reported as a separate replay denominator.

### Measured local CPU performance

| Stage | Samples | Median | p95 |
| --- | ---: | ---: | ---: |
| Deterministic planning | 200 | 0.103 ms | 0.331 ms |
| Application retrieval, including early exits | 200 | 252.4 ms | 475.1 ms |
| Diagnostic query embedding | 195 | 18.17 ms | 43.23 ms |
| Diagnostic PostgreSQL ranking | 195 | 9.05 ms | 20.20 ms |
| Context, including early exits | 200 | 3.15 ms | 9.94 ms |
| Native generation call | 96 | 10.59 s | 17.09 s |
| Application verification | 96 | 26.86 ms | 67.18 ms |
| End-to-end service for model-invoked cases | 96 | 11.00 s | 17.74 s |
| End-to-end service across all 200 | 200 | 0.579 s | 14.95 s |

Model startup was 8.38 seconds. Median input and output were 241.5 and 25 tokens, with maxima of 323 and 40. Median output throughput across the full native inference call was 2.24 tokens/s. Peak native-worker RSS was 2,231,951,360 bytes. The model and artifact identities matched the Task 307 pins. Task 307 invoked the model on 57 cases and Task 308 on 96. Differences in aggregate latency include that workload change.

The measured run had the same application source fingerprints as the CPU-contended attempt. The run manifests and partial traces are in ignored local directories `artifacts/task308-mx2h2t38/` and `artifacts/task308-mx2h2t38-v2/`. Completed observations and scores are in `artifacts/task308-mx2h2t38-v3/`. Observation SHA-256 is `f9a6dcbbc43488b2fe43b3a4ef3f8cf23bfa85d99f6d8dbfd3ff1c4a85a08f27`. Score SHA-256 is `e07686e9b7e7af84d3f087982a412a456635de5f8a635fc92a8601dd261eb70c`.

## Task 309 handoff

The selected configuration is ready for an independent Task 309 evaluation. Its 66.21% regression coverage remains below the earlier 80% research target. Keep release acceptance pending. Freeze `QueryPlan` v1, the checked-in terminology, the strict table profile, E5 exact cosine, requested-only packing, and Qwen 1.5B with the existing verifier. Use a separately frozen corpus for any independent Phase 3 evaluation. Include genuinely new lending processes, conflicting applicable tables, explicit historical boundaries, OCR admission and adversarial evidence that survives packing. Report parser acceptance, field correctness, unresolved table evidence and model performance separately. Scope and publication checks remain outside the planner.

## Engineering validation

| Platform | Unit suite | Required full suite | Required skips |
| --- | --- | --- | ---: |
| Windows Python 3.11.9 | 302 passed, 65 deselected, 90.28% coverage | 367 passed, 92.31% coverage | 0 |
| Linux Python 3.11.18 | 302 passed, 65 deselected, 90.37% coverage | 367 passed, 92.44% coverage | 0 |

The full suites each include all 65 PostgreSQL integration cases. All 349 existing tests and 18 new cases executed. Ruff, format, pip check, Mypy and the unchanged 90% gates passed on both platforms. A preliminary development test asserted the old punctuation behavior and failed while its fixture still had the interim expectation. The final suites use the intended annotated statement contract.

The existing native PDF, English OCR, ingestion, chunking and E5 held benchmarks passed. The held PostgreSQL lexical, semantic, hybrid and MiniLM reranking evaluations completed. Genuine E5, both MiniLM artifacts, Qwen and SmolLM runtime gates passed on each platform. The standard image ran as UID/GID 10001, reported HTTP 200 for liveness/readiness and HTTP 404 for production documentation, and the packaged OCR worker started and shut down gracefully. Runtime, development and embedding audits reported no known vulnerabilities for the checked dependency pins.

The existing development PostgreSQL instance stayed at `0005_lexical_retrieval`. Volume `bankintel_postgres_data` retained its 25 November 2026 creation timestamp. Model and private-artifact exclusions and the existing migration chain were checked. No production data was used.

### Commands

```bash
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m alembic history
python -m alembic upgrade head
python scripts/evaluate_native_pdfs.py --repeats 1 --output native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.benchmark_ingestion
python -m scripts.evaluate_chunks --repeats 1 --output chunks.json
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output e5.json
python -m pytest tests/embedding_runtime.py -q
python -m pytest tests/reranker_runtime.py -q
python -m pytest tests/generation_runtime.py -q
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build -t bankintel-ai:task308-app .
python -u scripts/validate_container.py --image bankintel-ai:task308-app --skip-build
actionlint -color=false
git diff --check
```

The Linux CI-style service runs used `--database-service` for integration and ingestion. Each model gate used its pinned offline artifacts and the model selectors documented in the [Task 307 engineering execution record](phase-03-rag-validation.md#engineering-execution-record). The held lexical, hybrid and reranking commands reused the recorded Task 304 and Task 305 selections. The [Task 308 runbook](../docs/runbooks/local-development.md#task-308-regression-replay) contains the additional freeze, inference, scoring and control replay commands. Development measurements used `scripts.evaluate_query_preparation` and the two independently checked cells in `tests/unit/test_query_preparation.py`.

### Hosted CI

Actionlint 1.7.12 passed against the unchanged workflow. The latest accessible Rag records, `46119946098` and `46075703018`, both report failures with no allocated job records. No run was returned for `ed9c055`. The available data leaves the original pre-job failure cause unresolved. Hosted execution remains outstanding.

An authorized operator should open **Actions → CI → Run workflow** and select the published branch or use `gh workflow run ci.yml --ref <published-ref>`. Verify the resulting head SHA, job results and conclusion with `gh run view <run-id> --json headSha,jobs,status,conclusion,url`. Inspect repository Actions policy and runner entitlement or billing with the repository owner if no job is allocated. Task 308 performed read-only inspection.

## File inventory

Created the query-plan, terminology and financial-evidence modules, the development and historical-control scripts and focused tests. Updated the existing generation service, evidence and packing paths, internal diagnostics, evaluation runner and scorer, README, roadmap, technical debt and local runbook. Added ADR 0018, architecture 18 and this evaluation. The work remains uncommitted on `Rag`. The Task 307 reports, frozen input and reference hashes, claim verifier, model pins and migrations were preserved.
