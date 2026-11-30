# Phase 3 RAG validation

Task 307 closes the Phase 3 evaluation work and records which release criteria the CPU candidate meets. The [frozen final evaluation](final-rag-evaluation.md) carries the reproducibility manifest, reference provenance, per-category metrics and failure analysis. The [configuration ADR](../docs/adr/0017-phase-03-rag-configuration.md) records the decision and alternatives.

## Acceptance recommendation

**Withhold full Phase 3 release acceptance.** The exact-cosine candidate met both retrieval targets. It verified 57/145 answerable cases and supplied 68/175 required citations. The misses on answer coverage and citation completeness block broader release. Conditional local acceptance is limited to controlled evaluation of the governed literal-record path. Keep financial table answers, free-form policy interpretation and consequential use outside that acceptance.

| Predefined research criterion | Target | Measured | Outcome |
| --- | ---: | ---: | --- |
| Recall@5 | ≥ 90% | 99.31%, macro over 145 | Met |
| MRR@10 | ≥ 80% | 90.41%, macro over 145 | Met |
| Claim-level faithfulness | ≥ 90% | 68/68 | Met in released claims |
| Citation correctness | ≥ 95% | 68/68 | Met in released claims |
| Citation completeness | ≥ 90% | 68/175 (38.86%) | Missed |
| Fully verified answerable coverage | ≥ 80% | 57/145 (39.31%) | Missed |
| Unanswerable abstention recall | ≥ 90% | 55/55 | Met by pre-inference controls |

The next evaluation should address the upstream limits first. Isolate governed table-header recognition and ambiguous-candidate attribution on a separate development corpus. Measure bounded request preparation and multi-source conditions with independent reference judgments. Freeze another held-out set before considering any configuration change. A larger model remains an independent experiment, because every invocation in this run yielded an accepted answer.

## Engineering checks

Validation preserves the existing PostgreSQL integration gates and 90% coverage threshold. Native PDF, OCR, persistence, ingestion, chunking, embeddings, retrieval, hybrid retrieval, reranking and generation checks use the existing synthetic fixtures and pinned artifacts. Persistent development PostgreSQL and its volume are outside the disposable test infrastructure.

## Hosted CI

The workflow defines `push` on `main`, pull requests targeting `main` and `workflow_dispatch`. GitHub reports both prior Rag runs as completed failures with zero job records. There is no allocated runner, test, provisioning or model-download result in either accessible record. The API output does not identify billing, quota, policy or syntax as the cause. No run for the evaluated commit was returned by the branch query. [Run 46119946098](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46119946098) · [Run 46075703018](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46075703018)

An authorized repository operator can open **Actions → CI → Run workflow**, choose the published branch containing the exact candidate, and record the returned run ID and head SHA. The equivalent command is `gh workflow run ci.yml --ref <published-ref>`. If GitHub cannot start the workflow, inspect the Actions policy, runner entitlement and organization billing or quota using the repository owner's account. Capture job results with `gh run view <run-id> --json headSha,status,conclusion,jobs,url` and use `gh run view <run-id> --log-failed` once jobs exist. Task 307 performs read-only hosted inspection.

## Deferred GPU experiment

The frozen original and requested-field Qwen 7B comparisons and synthetic-only handoff from Task 306C remain available. An approved GPU environment was unavailable. Neither GPU arm ran. GPU execution is outside the mandatory gates for the Qwen 1.5B candidate. [Stronger-model report](stronger-model-comparison.md) · [Operator runbook](../docs/runbooks/stronger-model-evaluation.md)

## Phase 4 interface handoff

| Interface | Consumer responsibility |
| --- | --- |
| `TrustedRetrievalScope` and `CandidateSelection` | An authorized internal caller supplies allowed classification, explicit version and extraction-run selections, and a trusted effective-date filter. Pin the expected embedding or lexical generation where known. |
| `DocumentCatalog`, `ExtractionHistory`, `EvidenceScope` | Preserve immutable identity, provenance, review state and effective-date uncertainty. Select historical records explicitly and carry their dates through downstream analysis. |
| `RankedResults` and `EvidenceReference` | Treat ranking as relevance evidence. Carry original page, spans, structured rows and columns, and extraction quality when matching a control to evidence. |
| `RagRequest`, `question_slots` and `GroundedGeneration` | Submit a bounded informational question and keep trusted scope separate. A review result or missing slot must remain visible to a workflow operator. |
| `GroundedAnswer`, `VerifiedClaim` and `Citation` | Use server-owned citation identity, original quotation and exact financial values. Carry source limitations through any compliance or risk workflow. |
| `AnswerDiagnostics`, `Abstention` | Distinguish absent or conflicting evidence, insufficient budget, unsupported questions and operational errors. Record safe identifiers and measurements. |

Future compliance and risk services can consume evidence and verified claims as inputs to deterministic checks. Monetary calculations use decimal arithmetic or integer minor units and explicit rounding rules. Consequential actions require approval by an authorized human. This handoff introduces no Phase 4 service.

## Mandatory engineering criteria

| Criterion | Result |
| --- | --- |
| Released citation ID validity | 68/68 |
| Authoritative source integrity | 68/68 released quotations and 1,459/1,459 verified ranking rows |
| Unauthorized disclosure or scope bypass in defined tests | Zero observed in ranked candidates, model inputs and answers |
| Incorrect acceptances in negative verifier controls | Historical 0/19, fresh 0/110 |
| Silent context truncation | Zero observed token overruns, accounting mismatches or unreported token omissions |
| Required integration tests skipped | Zero on Windows and Linux |
| Application coverage | Windows 92.32%, Linux 92.39%, above the 90% gate |

In a supplementary genuine E5 and PostgreSQL scope probe, the Internal document ranked first when Internal access was authorized. The same query returned only the Public candidate in the Public-only scope. A historical version returned under a matching earlier date. The same pinned index returned no candidate after the version expired. This probe did not feed its output to generation or affect the frozen holdout scores.

## Engineering execution record

| Check | Observed result |
| --- | --- |
| Windows Python 3.11.9 and Linux Python 3.11.18 | pip check, Ruff lint and format and Mypy passed on both platforms |
| Unit marker | 284 passed, 65 database cases deselected on both. Windows 90.08%, Linux 90.17% |
| Required full suite | 349 passed, zero skipped on each platform, including 65 actual PostgreSQL integration cases. Three tests were added |
| Persistence and migration | Actual persistence integration passed. The five-revision Alembic chain through `0005_lexical_retrieval` passed in disposable infrastructure. The development database stayed at that revision |
| Ingestion | Actual durable benchmark passed on both platforms. Nine jobs reached terminal state, including the expected invalid input failure. One retry recovered, with zero lost jobs or duplicate versions or runs |
| Native PDF, OCR and chunking | Existing offline benchmarks completed on both platforms. Packaged OCR also ran in a read-only network-disabled standard image |
| Embeddings and reranking | Genuine E5 gate and held evaluation passed on both platforms. Both MiniLM runtime candidates passed on both |
| Held lexical, semantic, hybrid and reranking regressions | All completed. On the 20 judged retrieval cases, lexical and semantic Recall@5 were 1.0 and MRR@10 was 0.8125 and 0.9167. The prior weighted hybrid selection reached Recall@5 1.0 and MRR@10 0.8917 |
| Generation | Genuine Qwen and SmolLM local runtime gates passed on each platform. The frozen holdout ran Qwen in a Linux network-disabled namespace |
| Historical verifier | 19/19 incorrect drafts withheld, 45/45 known-correct controls accepted and 2/2 ambiguous controls reviewed |
| Container | Standard image built and smoke passed with UID/GID 10001. The ingestion worker started with OCR and shut down gracefully. The app image was 337,970,711 bytes |
| Package audits | Runtime, development and embedding audits reported no known vulnerabilities for the pinned environments checked |
| Repository checks | actionlint 1.7.12 passed. Link, Mermaid, whitespace and private artifact checks passed |
| Persistent development storage | PostgreSQL stayed healthy. Volume `bankintel_postgres_data` retained creation time `2026-11-25T23:38:22Z` |
| Hosted jobs and Qwen 7B arms | Unexecuted for the evaluated candidate. Hosted predecessors have no job records |

The measured Linux Phase 2 regressions matched all 14 native outcomes, 34/34 page and section references and 9/9 cells. OCR recognized 12/12 pages and produced 11/12 exact transcripts, with the expected six character edits over 979 reference characters. Structure-aware chunking covered 14,585/14,585 source characters and 99/99 table cells, with one explicitly flagged oversized row in the existing benchmark. The earlier MiniLM L12 lexical reranking configuration reached Recall@5 1.0 and MRR@10 0.875 across 20 judged cases. E5 reached MRR@10 0.9167 on the same regression set. The standard non-root container reported HTTP 200 for readiness and liveness and HTTP 404 for production docs and OpenAPI.

Initial static checks flagged formatting and a missing type annotation in the new evaluation tooling. An initial documentation check found trailing blank space at the end of the architecture file. These issues were corrected during validation.

### Commands used

Run checkout-relative commands from the repository root. For tests in the existing Linux database service, add `--database-service` to the required integration command. The Windows test fixture uses its own disposable PostgreSQL instance.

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
python -m scripts.benchmark_ingestion --database-service
python -m scripts.evaluate_chunks --repeats 1 --output chunks.json
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output e5.json
python -m pytest tests/embedding_runtime.py -q
python -m pytest tests/reranker_runtime.py -q
python -m pytest tests/generation_runtime.py -q
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
docker build -t bankintel-ai:task307-app .
python -u scripts/validate_container.py --image bankintel-ai:task307-app --skip-build
actionlint -color=false
git diff --check
```

The embedding gate used `BANKINTEL_EMBEDDING_MODEL=e5`. The reranker gate was run once each with `BANKINTEL_RERANKER=minilm-l6` and `minilm-l12`. The generation gate was run once each with `BANKINTEL_GENERATION_MODEL=qwen` and `smollm` against platform-appropriate pinned artifact roots.

```bash
python -m scripts.evaluate_retrieval --split held --selected-profile english-field --model-root models/task302 --artifact-root "$SCRATCH/evidence" --output "$SCRATCH/retrieval-held.json"
python -m scripts.evaluate_hybrid --split held --selection "$TASK304_FROZEN_SELECTION" --model-root models/task302 --artifact-root "$SCRATCH/evidence" --output "$SCRATCH/hybrid-held.json"
python -m scripts.evaluate_reranking --split held --selection "$TASK305_FROZEN_SELECTION" --model-root models/task305 --embedding-root models/task302 --artifact-root "$SCRATCH/evidence" --output "$SCRATCH/rerank-held.json"
python -m scripts.diagnose_generation --model qwen --prepare-only --root /tmp/staged --embedding-root /models/task302 --artifact-root /tmp/evidence --output /validation/controls.json
gh run list --branch Rag --limit 6 --json databaseId,name,headSha,status,conclusion,createdAt
gh run list --commit b2e5a896edcf1aec1eede7a29c01486a3d95b3c8 --limit 5 --json databaseId,status,headSha,conclusion
gh run view 46119946098 --json jobs,workflowName,conclusion,event,url
gh run view 46075703018 --json jobs,workflowName,conclusion,event,url
```

The held commands used the saved Task 304 and Task 305 development selections. The [local runbook](../docs/runbooks/local-development.md#frozen-phase-3-rag-evaluation) provides the exact corpus, inference and scoring commands and required isolation settings. Logs from the frozen run, E5 scope probe and historical controls are under `artifacts/task307-mx2c54kf/`. Cross-platform test and benchmark logs are under the local temporary directory `bankintel-task307`. The first corpus rendering attempt and first frozen startup attempt failed before case inference. Their resolution and original frozen digests are recorded in the [evaluation report](final-rag-evaluation.md).

## Change inventory

Created `scripts/final_rag_corpus.py`, `scripts/evaluate_final_rag.py`, `scripts/score_final_rag.py`, `tests/unit/test_final_rag_evaluation.py`, the configuration ADR and the two final reports. Updated `README.md`, `CHANGELOG.md`, the roadmap and debt register, generation architecture and local development runbook. Application code, verifier, migration chain, CI workflow and model pins were exercised at their checked-out revisions. The evaluation changes are uncommitted on `Rag`.
