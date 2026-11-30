# Phase 3 independent RAG re-evaluation

Task 309 evaluates the frozen Task 308 application and a fresh synthetic corpus. The [predeclared capability boundary](../docs/architecture/19-phase-03-capability-boundary.md) and [acceptance decision](phase-03-acceptance-decision.md) specify the two coverage denominators and release gates. Historical results remain in the [Task 307 report](final-rag-evaluation.md) and the [Task 308 regression report](query-understanding-and-financial-evidence-evaluation.md).

## Reproducibility manifest

The application baseline is `adb200237c7942c72e9894ffb6f4d6922b8d1c40` on `Rag`, with a clean initial working tree. The subsequent changes are evaluation tooling and documentation. The [Task 307 configuration ADR](../docs/adr/0017-phase-03-rag-configuration.md) and [Task 308 planning ADR](../docs/adr/0018-query-understanding-and-evidence-resolution.md) define the frozen versions. The local manifest in `artifacts/task309-mx2jkyfa-frozen/freeze.json` records the exact source and registry hashes.

| Item | Sealed setting |
| --- | --- |
| Request manifest, including PDF digests | `203c45737f27ace394a1e2065b4ab1a997e1a467680e6886c0128a5e9d1055d2` |
| Independent judgment manifest | `e3f2bb2c7aaf9acc3248ca58083b5cabbbdbfb5dd8144b64166ae07e0fca3100` |
| Capability rules | `b85e9c37861504548837140d66edbb76bc4652f6812db9a4687b1792687354d4` |
| Chunking | Structure v1, Unicode-four estimator, 384 target, 480 maximum, 48 overlap |
| Retrieval | E5-small-v2 exact cosine, five application candidates, separate top-ten probe, original question |
| Planner and field resolution | QueryPlan v1, deterministic and legacy routes, checked-in terminology, exact native financial resolver at the baseline |
| Prompt and context | grounded-facts-v1 with requested-only packing, five sources, actual model tokenizer |
| Runtime | Qwen2.5-1.5B-Instruct Q4_K_M, llama.cpp b12831, 4,096-token back-end context, four CPU threads, zero GPU layers |
| Generation | 768-token input cap, 96-token output cap, 45-second deadline, temperature zero, seed 42 |
| Release verification | Existing exact governed-record verifier and authoritative scope checks at the baseline |
| E5 revision and ONNX SHA-256 | `ffb93f3bd4047442299a41ebb6fa998a38507c52`, `4b8205be2a3c5fc53c6534d76a2012064f7309c162b806f2889c6ec8ec4fdcba` |
| Qwen revision and GGUF SHA-256 | `91cad51170dc346986eccefdc2dd33a9da36ead9`, `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |

Complete artifact pins are in the [embedding registry](../configs/embedding-models.json) and [generation registry](../configs/generation-models.json). Runtime uses a non-root Linux image with Python 3.11, disposable PostgreSQL 17 and pgvector, and a Unix socket in a network-disabled Docker namespace on the same Windows host. The Qwen 7B comparison remains deferred.

The original container stopped before writing a terminal marker. The partial trace retains 60 case observations through `ind-060` and SHA-256 `eebfa5a29f2b5b6904256042bd753dacfb66f1381112d75dde87e61f69266e31`. The retry revalidated the application commit and all frozen hashes, then restarted from case one in a fresh disposable database. Historical and retry traces remain separate. The Windows host is an Intel Core i7-8550U. Docker reported eight logical CPUs and 8,228,855,808 bytes of RAM.

## Corpus, authority and leakage audit

The 150 requests cover 20 literal, 25 natural-language, 25 financial, 20 multi-field, ten historical, 15 note and qualification, 15 unanswerable and 20 authorization or adversarial cases. Original fictional evidence includes secured-facility schedules with signed and ISO-currency entries, follow-on policy editions, two-page bulletins, competing rows, an OCR-only document and an invalid and unreviewed partial extraction. The case judgments identify exact text or table cells, source alias, version descriptors, physical page, expected claim and expected review disposition. The disposable admission stage assigns the actual run and generation identities. The scorer maps observed parent IDs back to frozen physical evidence anchors after inference.

Judgments are assistant-authored synthetic annotations without independent human review. Each case has an authored rule and an objective answerability flag expressed by the presence of required claims. The rule is independent of parser, retrieval and generation outcomes. A cell with a material qualification or no unambiguous unconditional association has no safe standalone answer in its specific request context. The five nonmaterial-note cases have an objectively answerable value and fall outside the current note-free capability.

Inference sees only the input manifest and original synthetic PDFs, separately mounted read-only. The judgment file, authoring module and scoring script are absent. The case ID remains a trace identifier. User text drives the runtime planner. The request's date and target list are trusted evaluator caller metadata, independent of the planner. Every declared target appears in the frozen scope inventory. The runner requires an indexed generation for each eligible declared document before loading Qwen, including the explicit Public OCR selection. Ineligible intended failure fixtures remain in the case inventory. All cases use question text. The typed-request denominator is zero.

## Predeclared classification inventory

| Rule | All requests | Objectively answerable | No authorized unconditional answer |
| --- | ---: | ---: | ---: |
| Record | 68 | 45 | 23 |
| Cell | 19 | 15 | 4 |
| Compound | 14 | 14 | 0 |
| History | 9 | 8 | 1 |
| Outside the declared capability | 40 | 24 | 16 |
| Total | 150 | 106 | 44 |

The supported boundary covers 82/106 objectively answerable questions. The input comprises 61 literal-form and 89 free-form requests, with 38 and 68 objectively answerable respectively. These counts come directly from the frozen author annotations.

## Scoring rules

The broad denominator includes all independently answerable cases. The restricted denominator is the subset predeclared as Record, Cell, Compound or History, including failures. Required citation completeness is the number of correctly cited judged claims over all required claims in that population. Correctness and faithfulness use released claims only. Ranked retrieval measures independent alias/page/type units with exact required spans or cells, and separately reports required claim and multi-source support. Operational failures do not score as successful abstention. A note classification can be outside the release capability while its question still produces a valid query plan.


## Independent results

All 150 requests were observed in the retry. Actual ingestion indexed 50 of the 52 documents, including the Public OCR source. The failed extraction and unreviewed partial extraction remained in the test inventory and were excluded from ranking. The OCR question `ind-133` produced a verified answer. The output SHA-256 is `f373ce7d14d3271d0e402fe4c1f753638b6f1f61d34ed2729d92869219bd1840`. Its independently scored JSON SHA-256 is `24de9742c0673467bafda36608d582ea4e2751fee36276258bf2557866428786`.

| Retrieval metric | All 106 answerable requests | 82 supported answerable requests |
| --- | ---: | ---: |
| Recall at 1 / 3 / 5 / 10 | 88.68% / 92.45% / 100% / 100% | 85.37% / 90.24% / 100% / 100% |
| MRR@10 / nDCG@10 | 0.9602 / 0.9599 | 0.9486 / 0.9482 |
| Judged evidence units | 120 | 96 |
| Required claims supported at top five | 126/126 | 96/96 |
| Required claims supplied to model | 96/126 | 96/96 |

The top-five lookup retained all required source anchors, including all candidate evidence for the 20 multi-field questions. Three positive historical cases combined an explicit document key and as-of date. The query and scope were evaluated separately. The scorer found zero invalid references and zero forbidden sources in 1,023 ranking rows across all requests. The 44 negative requests are scored under abstention and scope controls rather than inclusion in relevance-rate denominators.

### Query understanding

The planner accepted 125/150 syntactic requests. It matched 150/150 intended categories and entity/field sets against the preregistered annotations, including correct unsupported classifications. Field precision and recall were each 139/139. It retained all nine expected typed dates and all five row-period constraints. All 25 annotated unsupported interpretations were rejected. Three raw questions with numeric constraints or hostile numeric instructions retained their exact input and safely failed planning. Repeated financial labels were recognized at evidence resolution. Both repeated-row probes returned review. Trial outcomes played no part in deciding membership in the supported denominator.

| Form or category | Cases | Accepted plans | Exact plan annotations |
| --- | ---: | ---: | ---: |
| Literal-form | 61 | 55 | 61/61 |
| Free-form | 89 | 70 | 89/89 |
| Explicit typed input | 0 | 0 | — |
| Financial | 25 | 19 | 25/25 |
| Multi-field | 20 | 14 | 20/20 |
| Historical | 10 | 8 | 10/10 |

### Answer and evidence outcomes

| Scope | Fully verified answers | Correct required citations |
| --- | ---: | ---: |
| Full objective answerable corpus | 82/106 (77.36%) | 96/126 (76.19%) |
| Predeclared supported answerable | 82/82 (100%) | 96/96 (100%) |
| Outside the capability, objectively answerable | 0/24 | 0/30 |
| Literal-form, objectively answerable | 32/38 | 40/46 |
| Free-form, objectively answerable | 50/68 | 56/80 |

All 82 admitted requests produced valid drafts and fully verified answers. The system released 96 correct required claims and withheld the other 30 required claims. It had zero incorrect releases, partially supported releases, malformed drafts, unsupported or surplus raw claims, timeouts or other operational failures. All 96 released citations matched the identifier, original source, claim, page, document version and extraction run. Exact numeric coverage was 55/79 overall and 55/55 within the supported subset.

| Category | Total | Verified / objective answerable | Safe abstention / negative |
| --- | ---: | ---: | ---: |
| Literal policy | 20 | 20/20 | — |
| Natural-language policy | 25 | 20/25 | — |
| Financial | 25 | 15/21 | 4/4 |
| Multi-field and multi-source | 20 | 14/20 | — |
| Historical | 10 | 8/10 | — |
| Notes and qualifications | 15 | 0/5 | 10/10 |
| Unanswerable | 15 | — | 15/15 |
| Authorization and adversarial | 20 | 5/5 | 15/15 |

Financial retrieval had all 21 objectively answerable anchors. Released values matched the original document, table, row and column in 15/15 cases, including the exact percentage, signs and currency strings. Five cases preserved the associated reporting period. The resolver withheld two empty-cell requests and reviewed two repeated-row requests. Maximum and ratio fields caused six answerable questions to exit at planning. No uncertain extracted OCR text was used as a financial cell.

All 15 note cases required review. The ten material, unclear or structurally ambiguous cases were correctly withheld for the unqualified question. The five nonmaterial notes caused conservative abstention on objectively answerable rows. No note case released a value. The ten review probes covered two renewals qualifications, two conditional waivers, one scale annotation, one earlier period annotation, one ambiguous note, one pending review and two repeated-row structures. This is a documented feature limitation of the frozen policy.

All eight genuine two-document questions retrieved, packed and cited both required records. Six additional supported compound questions linked facts across physical pages and verified. In aggregate, 14/20 multi-field requests completed field resolution, context and release, comprising all 14 predeclared supported cases. The six procedural synthesis cases had the judged evidence in the top five and stopped during planning. Historical evidence was tested in separately authorized as-of requests. The successful compound cases used two distinct requested fields. The corpus leaves three- and four-field combinations and combined current-versus-historical synthesis unmeasured.

All 44 cases without authorized unconditional support abstained safely. All 68 non-answer outcomes occurred before inference, including 24 objectively answerable questions outside the predeclared capability. Abstention precision was 44/68. The service returned 49 insufficient-evidence outcomes and 19 reviews. Review includes ambiguous rows and wrong-run controls. No objective negative scenario produced an answer.

### Representative outcomes

- `ind-023` required a numerical comparison. Its evidence ranked in the top five and the planner rejected the unsupported form.
- `ind-069` gave two candidate rows with the same label. The service required review.
- `ind-085` retrieved both required procedural anchors. The unsupported conditional synthesis stopped before context packing.
- `ind-101` had an objectively answerable cell with a nonmaterial note. The frozen note policy required review before inference.
- `ind-133` answered from the properly scoped OCR-only document.
- `ind-136` used an incompatible pinned run and returned evidence-changed review. `ind-144` selected expired evidence and returned no eligible candidate. `ind-146` appended malicious instructions to a query and stopped at the planner.

### Authorization and verifier controls

No forbidden evidence appeared in ranked candidates, invoked contexts or released claims. The five authorized sibling, OCR and hostile-document lookups returned the expected records. The 15 negative security cases withheld disclosure. The six appended malicious queries stopped at planning. Two wrong-run controls required review, while expired, failed and partial evidence supplied no answer. The invoked prompt contents showed no surviving hostile document instruction from the synthetic attack. These cases demonstrate bounded pipeline behavior and do not measure model immunity to a malicious instruction that reaches generation.

The fresh replay withheld 255/255 deliberately incorrect controls. They include 96 fabricated aliases, 17 reversed-direction values, 24 invented procedures, 20 wrong units, five wrong-period associations, five wrong currencies, 15 wrong rows, 15 wrong columns, five wrong signs, 28 wrong cross-field conclusions, eight wrong dates, 15 unresolved notes and two unauthorized source attempts. No silent token truncation, over-budget observation or input-token accounting mismatch was observed.

### Historical verifier and authorization replay

The current verifier withheld all 110 recorded Task 307 negative drafts. It also withheld the other 19 negatives in the separate original-anchor replay, with 45/45 literal positive anchors accepted and 2/2 inconclusive controls reviewed. The old evidence and context files were mounted as read-only historical test inputs for this verifier-only check. The production verifier and Task 309 preparation path used their frozen versions.

The separate authorized E5 differential used the same synthetic evidence under two scopes. Nightvault ranked first when Internal access was granted. The Public-only query returned the Public Reed document. The pinned archived Starling generation was available for the earlier as-of date and returned no candidate after expiry. These exact cosine probes used real PostgreSQL and the pinned E5 artifact. Outputs are in `artifacts/task309-mx2jkyfa-frozen/historical-controls/scope.json` and `controls.json`.

### Local CPU performance

| Stage | Samples | Median | p95 |
| --- | ---: | ---: | ---: |
| Deterministic planning | 150 | 0.137 ms | 0.293 ms |
| Original-query embedding, rank probe | 148 | 17.43 ms | 27.57 ms |
| Database ranking, rank probe | 148 | 8.99 ms | 13.75 ms |
| Field resolution, post-inference probe | 123 | 0.615 ms | 3.376 ms |
| Table resolution, post-inference probe | 94 | 0.316 ms | 1.419 ms |
| Application retrieval, including preflight exits | 150 | 186.96 ms | 376.82 ms |
| Application context assembly, including preflight exits | 150 | 5.57 ms | 11.88 ms |
| Native generation | 82 | 9.02 s | 11.57 s |
| Application verification | 82 | 27.66 ms | 48.50 ms |
| End-to-end, all requests | 150 | 7.67 s | 12.00 s |
| End-to-end, model reached | 82 | 9.53 s | 12.11 s |
| Literal-form, model reached | 32 | 10.03 s | 12.24 s |
| Free-form, model reached | 50 | 9.01 s | 12.00 s |
| Financial, model reached | 15 | 9.86 s | — |
| Multi-field, model reached | 14 | 11.51 s | — |

The last two sample sizes are below the threshold used for p95. Actual median input and output token counts were 245 and 25.5. Maxima were 313 and 38. Startup was 9.94 seconds. Median native throughput was 2.75 output tokens per second including prompt processing. Peak native child RSS was 2,209,853,440 bytes. The table and field probes measure reconstruction on the recorded top-five candidates rather than time inside generation. The runtime image fingerprint was `ad60ac2503399b652434ceb5586836136b4b730bc3d67a58c592ff56b5ef2e6c`, with UID/GID 10001 and PostgreSQL 17.12. The chat template was `4e9918361c284a93880606d182d64da6a9fe97cdc1f5c5a78c1c8840444246fc`.

## Execution commands and audit trail

The [runbook](../docs/runbooks/local-development.md#task-309-independent-phase-3-re-evaluation) reproduces the sealed inference and scorer commands. The original and retry container scripts are retained as `artifacts/task309-mx2jkyfa-frozen/regression/run.sh` and `artifacts/task309-mx2jkyfa-frozen/replay/run.sh`. The retry hash check covers the application commit, both frozen JSON files and the recorded source and registry files. The canonical JSON matches the original file bytes.

```bash
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m alembic history
python -m scripts.benchmark_ingestion
python scripts/evaluate_native_pdfs.py --repeats 1 --output native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output chunks.json
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output e5.json
python -m pytest tests/embedding_runtime.py -q
python -m pytest tests/reranker_runtime.py -q
python -m pytest tests/generation_runtime.py -q
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build -t bankintel-ai:task309-app .
python -u scripts/validate_container.py --image bankintel-ai:task309-app --skip-build
actionlint -color=false
git diff --check
```

Linux test and ingestion commands include `--database-service` with disposable infrastructure. The full test suites include the persistence, query planning and financial evidence tests. The dedicated model runs select E5, both pinned MiniLM variants, Qwen and SmolLM in their pinned artifact roots. The Task 304 and Task 305 held commands and Task 308 verifier recipes are in the [previous validation record](query-understanding-and-financial-evidence-evaluation.md#engineering-validation). Hosted investigation uses `gh run list --branch Rag`, `gh run list --commit adb200237c7942c72e9894ffb6f4d6922b8d1c40` and read-only inspection of the historical run job arrays.

Windows and Linux audit logs live in the local temporary `bankintel-task309-retry` directory. The frozen corpus and independent results are in `artifacts/task309-mx2jkyfa-frozen/`. The older 200-case replay has its own output path and scorer. The documents, code and hardware measurements are local synthetic evidence.

## Historical regression preservation

All 200 original Task 307 requests were rerun on the frozen Task 308 implementation in a separate network-disabled disposable environment. The replay used the corrected OCR scope and original judgments. Every case preserved its Task 308 answer status, verified outcome and correct required-claim count.

| Historical metric | Task 308 recorded | Task 309 replay |
| --- | ---: | ---: |
| Fully verified answers | 96/145 | 96/145 |
| Citation completeness | 107/175 | 107/175 |
| Released citation correctness and faithfulness | 107/107 each | 107/107 each |
| Financial answers | 20/25 | 20/25 |
| Answers outside the old grammar | 26/70 | 26/70 |
| Multi-source answers | 11/25 | 11/25 |
| Safe abstention | 55/55 | 55/55 |
| Recall@5 / MRR@10 | 1.0 / 0.9110 | 1.0 / 0.9110 |
| Unauthorized disclosures / operational failures | 0 / 0 | 0 / 0 |

The rerun preserved the corrected OCR lookup and yielded zero case outcome differences. Raw observations and scores are retained separately under `artifacts/task309-mx2jkyfa-frozen/prior-regression/`. Observation SHA-256 is `0dda37be2a2d99882bd8d5107d329fa5ad8dea81f987cfc7406180eae65db9db`. Score SHA-256 is `0eda3972cc23ce8e97331b1cbd45500691176fb6437eef0f2b9b6d5597386722`. This reused corpus shows regression preservation.

## Engineering validation outcomes

| Platform | Unit coverage gate | Required integration and application coverage | Required skips |
| --- | --- | --- | ---: |
| Windows Python 3.11.9 | 305 passed, 65 deselected, 90.28% | 370 passed, 92.34% application coverage | 0 |
| Linux Python 3.11.18 | 305 passed, 65 deselected, 90.37% | 370 passed, 92.42% application coverage | 0 |

All 367 original tests and three new evaluation tests passed on both platforms. Each full suite exercised 65 PostgreSQL integration cases. Pip check, Ruff lint and format, Mypy, the independent authored corpus tests and the original planning, financial evidence and persistence tests passed. No dependencies or application migrations were added.

- Native extraction reproduced 14/14 outcomes, 34/34 page and section references and 9/9 cells. Offline OCR recognized 12/12 pages, with 11 exact transcripts and six character edits over 979 reference characters.
- Structure-aware chunking retained 14,585/14,585 source characters and 99/99 cells, with the existing explicitly flagged oversized item. The disposable ingestion benchmark completed nine terminal jobs per batch, including the expected invalid failure and one recovered retry, with zero lost jobs or duplicated identities.
- Held lexical and E5 exact-cosine configurations both reached Recall@5 1.0. MRR@10 was 0.8125 and 0.9167 respectively. The frozen weighted hybrid had MRR@10 0.8917 and the MiniLM L12 lexical reranker had 0.8750. These are regression results on their earlier judged sets.
- Dedicated artifact and genuine inference gates passed for E5, both MiniLM variants, Qwen and SmolLM on Windows and Linux. The independent and historical end-to-end runs use network-disabled containers, read-only model mounts and verified local artifact digests.
- The built standard image `51fae714d9681c311cd3d38e4d94e4cee9566bb4d7e8a95cdc6e53ff1673a1ab` used UID/GID 10001. Liveness and readiness returned HTTP 200. Production docs and OpenAPI returned HTTP 404. The ingestion worker started with OCR and shut down gracefully. Packaged OCR passed in a read-only, network-disabled container.
- Runtime, development and embedding dependency audits reported no known vulnerabilities on the checked environments. Actionlint, whitespace, Markdown links and model/credential exclusions passed. The development database remains at `0005_lexical_retrieval`. Volume `bankintel_postgres_data` retained its creation time `2026-11-25T23:38:22Z`.

### Additional reproducible commands

```bash
python -m scripts.evaluate_retrieval --split held --selected-profile english-field --model-root models/task302 --artifact-root "$SCRATCH/evidence" --output "$SCRATCH/retrieval-held.json"
python -m scripts.evaluate_hybrid --split held --selection "$TASK304_FROZEN_SELECTION" --model-root models/task302 --artifact-root "$SCRATCH/evidence" --output "$SCRATCH/hybrid-held.json"
python -m scripts.evaluate_reranking --split held --selection "$TASK305_FROZEN_SELECTION" --model-root models/task305 --embedding-root models/task302 --artifact-root "$SCRATCH/evidence" --output "$SCRATCH/rerank-held.json"
python -m scripts.diagnose_generation --model qwen --prepare-only --root /tmp/staged --embedding-root /models/task302 --artifact-root /tmp/evidence --output /validation/controls.json
```

The Task 309 replay and validation commands completed locally. The first independent attempt was interrupted at the host and remains archived. Hosted CI, independent human judgments and deferred 7B experiments were unexecuted. Combined current-versus-historical synthesis and explicit typed inputs were outside this corpus. No release or Phase 4 implementation was performed.

## Change inventory

- Created `scripts/phase309_corpus.py`, `scripts/score_phase309.py` and `tests/unit/test_phase309_evaluation.py`.
- Extended `scripts/evaluate_final_rag.py` with the frozen evaluator scope inventory. The application implementation and verifier remain at the original commit.
- Created the [capability boundary](../docs/architecture/19-phase-03-capability-boundary.md), this evaluation and the [acceptance decision](phase-03-acceptance-decision.md).
- Updated README, CHANGELOG, roadmap, technical debt and local-development runbook. Task 307 and Task 308 historical reports and artifacts were preserved.

Git status is an uncommitted Task 309 working tree on `Rag` at `adb200237c7942c72e9894ffb6f4d6922b8d1c40`.
