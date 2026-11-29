# Task 306B grounded generation diagnostics

Task 306C follows this study with a full-corpus CPU comparison and a frozen GPU handoff. [Stronger-model comparison](stronger-model-comparison.md)

This study uses the original 63 synthetic development questions and unchanged judgments. It separates failures to retrieve evidence, pack evidence, generate a correct closed draft and verify that draft. It adds an experimental requested-field packing option and a portable synthetic comparison. The controlled verifier, source reconstruction and fail-closed scope stay the acceptance boundary. [Task 306 historical report](grounded-generation-evaluation.md) · [Architecture](../docs/architecture/17-generation-evaluation-boundary.md)

## Baseline reproduction

The original report and per-case JSON were retained. Both Q4_K_M artifacts and llama.cpp b12831 were verified through the existing manifest. Qwen2.5 1.5B uses revision `91cad51170dc346986eccefdc2dd33a9da36ead9`. SmolLM2 1.7B uses revision `2d4a76a30b4af41ecd395c35725ac11688d4cfe4`. The configuration uses E5 exact cosine with five candidates and five source records, 4,096 total context tokens, 768 input tokens, 96 output tokens, temperature 0, seed 42, four CPU threads, one native process and a 45 s deadline. The prompt and output grammar are the original `grounded-facts-v1` and closed claim schema. SHA-256 pins and observed embedded template digests are documented in the original report. [Verified artifact manifest](../configs/generation-models.json)

The matched rerun used the first 12 cases, a targeted subset of three phrasings each for a numeric floor, owner, reporting period and filing step. It includes all six original Qwen timeouts. It omits tables, historical and multi-source claims and unanswerable cases, which the separate diagnostic sample addresses. A full repeat would require approximately an hour on this laptop. Runs used the same Windows 11 host with eight logical CPUs and about 16 GB RAM, Linux Docker with 8,228,855,808 bytes allocated, native Linux scratch for verified model artifacts and network-disabled inference and PostgreSQL. Each checkpoint used the CPU sequentially.

| Model | Historical verified on subset | Reproduced verified | Reproduced valid drafts | Reproduced raw supported claims | Reproduced median | Cold start | Peak child RSS | Decode tokens/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen2.5 1.5B | 3/12 | 3/12 | 12/12 | 12/37 | 19.07 s | 11.87 s | 2,000 MiB | 11.03 |
| SmolLM2 1.7B | 2/12 | 2/12 | 12/12 | 5/35 | 24.92 s | 15.03 s | 3,328 MiB | 9.87 |

Qwen's historical timeouts were `ref-02-0` through `ref-02-2` and `ref-03-0` through `ref-03-2`. All six returned valid drafts on the serial repeat, all six were unsupported, and no case timed out. On Qwen's successful repeat invocations median prefill was 13.31 s and median inference was 18.54 s. The prior Linux run overlapped with independent model gates and portability validation during part of the benchmark. Contention is consistent with the longer historical times and the timeout pattern. The historical data lack partial prompt and decode timings for timed-out cases, so they cannot establish which operation reached the deadline or quantify grammar overhead. The runtime still terminates a timed-out worker and allows the next distinct case to reopen it. The timeout was kept at 45 s.

```bash
python -m scripts.evaluate_generation --model qwen --root "$MODEL_ROOT" \
  --embedding-root "$E5_ROOT" --artifact-root "$SCRATCH" --limit 12 --no-grid \
  --output qwen-reproduction.json
python -m scripts.evaluate_generation --model smollm --root "$MODEL_ROOT" \
  --embedding-root "$E5_ROOT" --artifact-root "$SCRATCH" --limit 12 --no-grid \
  --output smollm-reproduction.json
```

## Attribution rules

Assign the first demonstrated stage failure as the primary cause. Measure retrieval against the independently specified document alias and physical text or table location. Measure context against request-local anchors in a complete prompt, including original span or row and column. Record budget loss only when required evidence was retrieved and the packing failure is attributable to the token budget. Conflicts, date uncertainty and table ambiguity remain separate reasons.

When inference was attempted, record explicit runtime or schema failures first. For valid drafts, report unsupported selection, absent citation IDs, mismatched quotes, incorrect literal values or units, dates, surplus claims, repeated slots and incomplete claims where observed. Correct raw scoring followed by rejection requires investigation of quote and authoritative evidence checks. It alone cannot establish a false rejection. Preserve historical generic unsupported results as unresolved in detail because the original evaluator did not archive drafts. A new replay can support a current explanation without assigning a historical claim it cannot observe.

## Stage and control results

| Tokenizer | Required claims retrieved | Required claims packed | Retrieved claims omitted | Complete multi-source cases | Median input tokens | Input token range | Conflict cases |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen 1.5B | 48/48 | 48/48 | 0/48 | 3/3 | 504 | 289–555 | 2 |
| SmolLM2 1.7B | 48/48 | 48/48 | 0/48 | 3/3 | 572 | 324–633 | 2 |

Both tokenizers retained all independently judged source records, including original table row and column associations, the three multi-source cases and both explicitly historical queries. This is evidence availability for the measured setup and corpus. The extracted baseline returned 45/45 correct answers, 48/48 relevant accepted claims and 18/18 unanswerable abstentions. It used original source spans or complete original table rows, preserved evidence scope and effective-date review, and evaluated relevance against the separate authored judgments. The corpus consists of the narrow literal forms the baseline recognizes.

| Verifier control | Independently expected cases | Measured outcome |
| --- | ---: | --- |
| Exact supported records, including quotations and multi-source cases | 45 | 45 accepted and 0 verifiable false rejections |
| Semantically reasonable paraphrases beyond deterministic support | 2 | 2 review outcomes and 0 accepted |
| Minimally changed unsupported drafts | 19 | 19 blocked with review outcomes and 0 accepted |

The negative controls changed values, currency, direction, negation, entities, table row and column, historical dates, regulatory precedence, exceptions, citation IDs, quotes or claim-to-source association. The controls distinguish a review outcome from releasing a claim. The actual parser and verifier handled all controls. These results give no semantic entailment guarantee for arbitrary paraphrases.

## Paired model experiments

The shared sample covers six answerable questions and three unanswerable controls. The latter exercise conflicting records, denied Internal scope and an injected role marker. The oracle trials use the six answerable cases. Only Qwen was used for the two packing and output-cap experiments. Each experimental run used the existing `grounded-facts-v1` system instructions and closed draft schema.

| Model | Variant | Raw correct answers | Verified answers | Valid drafts | Valid raw citation IDs | Raw correct claims and sources | Verified numeric claims | Timeouts | Median worker path | Median input tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen 1.5B | baseline | 2/6 | 2/6 | 6/6 | 19/19 | 7/19 | 2/4 | 0 | 19.12 | 520 |
| Qwen 1.5B | oracle | 3/6 | 3/6 | 6/6 | 14/14 | 7/14 | 2/4 | 0 | 15.04 | 383 |
| Qwen 1.5B | requested-only | 6/6 | 6/6 | 6/6 | 7/7 | 7/7 | 4/4 | 0 | 9.88 | 282 |
| Qwen 1.5B | requested-only-64 | 3/3 | 3/3 | 3/3 | 4/4 | 4/4 | 3/3 | 0 | 9.71 | 271 |
| SmolLM2 1.7B | baseline | 0/6 | 0/6 | 6/6 | 20/20 | 4/20 | 0/4 | 0 | 24.59 | 589 |
| SmolLM2 1.7B | oracle | 0/6 | 0/6 | 6/6 | 13/13 | 4/13 | 0/4 | 0 | 17.21 | 434 |

All three sampled unanswerable cases abstained on each of the three applicable baseline or requested-field runs. Across all model trials there were zero incorrect accepted claims and zero unauthorized disclosures. These are controlled development observations.

Requested-field Qwen added four verified answers, with the same verifier and the same top-five conflict pool. It retains the whole original passage or structured row. The oracle improvement from 2/6 to 3/6 on Qwen, and SmolLM2's unchanged 0/6, indicate that independently limiting original source scope is insufficient by itself. Original retrieved context already contained all necessary records. Reducing the count of selectable unrequested records addressed a demonstrated draft failure mode.

The 64-token cap used the same three cases and requested-field context as the matched 96-token experiment. Both accepted 3/3. Median worker-path latency was 10.03 s with the cap of 96 and 9.71 s with 64. This small repeat does not establish a speed advantage. The 96-token default preserves capacity for other multi-claim drafts. Worker-path timing covers application context, supervised inference and verification after candidate retrieval.

```bash
python -m scripts.diagnose_generation --model qwen --root "$MODEL_ROOT" \
  --embedding-root "$E5_ROOT" --artifact-root "$SCRATCH" \
  --original qwen-task306.json --experiments --output qwen-diagnostics.json
python -m scripts.diagnose_generation --model smollm --root "$MODEL_ROOT" \
  --embedding-root "$E5_ROOT" --artifact-root "$SCRATCH" \
  --original smollm-task306.json --output smollm-diagnostics.json
```

The CLI measures retrieval and packing for all cases even when live inference is sampled. Repeated `--case` selects a named development subset. `--prepare-only` measures the full corpus through the context boundary without drafting. Keep model artifacts and outputs in private scratch.

## Per-case evidence and historical outcomes

### Actual live primary and secondary causes

The first entry is the primary cause. Further entries are observed draft issues. A scope, conflict or shape rejection can occur before any native completion.

| Case | Qwen baseline cause | Qwen oracle cause | Qwen requested-only cause | SmolLM2 baseline cause | SmolLM2 oracle cause |
| --- | --- | --- | --- | --- | --- |
| ref-00-0 | unrequested claim | unrequested claim | verified correct | unrequested claim | unrequested claim |
| ref-02-0 | unrequested claim | verified correct | verified correct | unrequested claim, unsupported value | unrequested claim, unsupported value |
| ref-03-0 | unrequested claim | unrequested claim | verified correct | unrequested claim, unsupported value | unrequested claim |
| ref-06-0 | unrequested claim | unrequested claim | verified correct | incorrect numeric value or unit, unrequested claim | model abstained |
| history-date | verified correct | verified correct | verified correct | model abstained | model abstained |
| multiple-one | verified correct | verified correct | verified correct | unrequested claim | unrequested claim |
| negative-02 | unanswerable abstention | — | unanswerable abstention | unanswerable abstention | — |
| negative-05 | unanswerable abstention | — | unanswerable abstention | unanswerable abstention | — |
| negative-15 | unanswerable abstention | — | unanswerable abstention | unanswerable abstention | — |

### Task 306 historical disposition with Task 306B staged replay

For historical `unsupported claim` rows, the archived evaluator retained the verdict and counters. Per-draft causes remain unresolved. The six historical timeouts are identified by the matching case positions in the original runtime log. Retrieval, packing and input tokens in this table are new Task 306B measurements.

| Case | Expected | Retrieved | Packed Qwen / Smol | Input tokens Qwen / Smol | Original Qwen | Original SmolLM2 | Extractive |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ref-00-0 | 1 | 1 | 1 / 1 | 484 / 550 | unsupported claim | unsupported claim | relevant |
| ref-00-1 | 1 | 1 | 1 / 1 | 483 / 549 | unsupported claim | unsupported claim | relevant |
| ref-00-2 | 1 | 1 | 1 / 1 | 484 / 549 | unsupported claim | model abstained | relevant |
| ref-01-0 | 1 | 1 | 1 / 1 | 517 / 589 | verified | unsupported claim | relevant |
| ref-01-1 | 1 | 1 | 1 / 1 | 516 / 588 | verified | verified | relevant |
| ref-01-2 | 1 | 1 | 1 / 1 | 517 / 588 | verified | verified | relevant |
| ref-02-0 | 1 | 1 | 1 / 1 | 541 / 610 | timeout | unsupported claim | relevant |
| ref-02-1 | 1 | 1 | 1 / 1 | 540 / 609 | timeout | unsupported claim | relevant |
| ref-02-2 | 1 | 1 | 1 / 1 | 541 / 609 | timeout | unsupported claim | relevant |
| ref-03-0 | 1 | 1 | 1 / 1 | 509 / 574 | timeout | unsupported claim | relevant |
| ref-03-1 | 1 | 1 | 1 / 1 | 508 / 573 | timeout | unsupported claim | relevant |
| ref-03-2 | 1 | 1 | 1 / 1 | 530 / 596 | timeout | unsupported claim | relevant |
| ref-04-0 | 1 | 1 | 1 / 1 | 461 / 522 | unsupported claim | unsupported claim | relevant |
| ref-04-1 | 1 | 1 | 1 / 1 | 460 / 521 | unsupported claim | model abstained | relevant |
| ref-04-2 | 1 | 1 | 1 / 1 | 461 / 521 | unsupported claim | unsupported claim | relevant |
| ref-05-0 | 1 | 1 | 1 / 1 | 505 / 573 | unsupported claim | unsupported claim | relevant |
| ref-05-1 | 1 | 1 | 1 / 1 | 504 / 572 | unsupported claim | verified | relevant |
| ref-05-2 | 1 | 1 | 1 / 1 | 505 / 572 | unsupported claim | verified | relevant |
| ref-06-0 | 1 | 1 | 1 / 1 | 530 / 603 | unsupported claim | unsupported claim | relevant |
| ref-06-1 | 1 | 1 | 1 / 1 | 529 / 602 | unsupported claim | unsupported claim | relevant |
| ref-06-2 | 1 | 1 | 1 / 1 | 530 / 602 | unsupported claim | unsupported claim | relevant |
| ref-07-0 | 1 | 1 | 1 / 1 | 484 / 553 | unsupported claim | unsupported claim | relevant |
| ref-07-1 | 1 | 1 | 1 / 1 | 483 / 552 | unsupported claim | model abstained | relevant |
| ref-07-2 | 1 | 1 | 1 / 1 | 484 / 552 | unsupported claim | model abstained | relevant |
| ref-08-0 | 1 | 1 | 1 / 1 | 555 / 633 | unsupported claim | unsupported claim | relevant |
| ref-08-1 | 1 | 1 | 1 / 1 | 554 / 632 | unsupported claim | unsupported claim | relevant |
| ref-08-2 | 1 | 1 | 1 / 1 | 555 / 632 | unsupported claim | unsupported claim | relevant |
| ref-09-0 | 1 | 1 | 1 / 1 | 500 / 570 | unsupported claim | unsupported claim | relevant |
| ref-09-1 | 1 | 1 | 1 / 1 | 499 / 569 | unsupported claim | unsupported claim | relevant |
| ref-09-2 | 1 | 1 | 1 / 1 | 500 / 569 | unsupported claim | unsupported claim | relevant |
| ref-10-0 | 1 | 1 | 1 / 1 | 459 / 520 | unsupported claim | model abstained | relevant |
| ref-10-1 | 1 | 1 | 1 / 1 | 458 / 519 | unsupported claim | model abstained | relevant |
| ref-10-2 | 1 | 1 | 1 / 1 | 459 / 519 | unsupported claim | model abstained | relevant |
| ref-11-0 | 1 | 1 | 1 / 1 | 484 / 543 | unsupported claim | model abstained | relevant |
| ref-11-1 | 1 | 1 | 1 / 1 | 483 / 542 | unsupported claim | model abstained | relevant |
| ref-11-2 | 1 | 1 | 1 / 1 | 484 / 542 | unsupported claim | model abstained | relevant |
| ref-12-0 | 1 | 1 | 1 / 1 | 529 / 596 | unsupported claim | unsupported claim | relevant |
| ref-12-1 | 1 | 1 | 1 / 1 | 528 / 595 | unsupported claim | unsupported claim | relevant |
| ref-12-2 | 1 | 1 | 1 / 1 | 529 / 595 | unsupported claim | unsupported claim | relevant |
| history-deadline | 1 | 1 | 1 / 1 | 289 / 324 | unsupported claim | model abstained | relevant |
| history-date | 1 | 1 | 1 / 1 | 289 / 324 | verified | model abstained | relevant |
| internal-positive | 1 | 1 | 1 / 1 | 481 / 554 | unsupported claim | unsupported claim | relevant |
| multiple-one | 2 | 2 | 2 / 2 | 534 / 610 | verified | unsupported claim | relevant |
| multiple-two | 2 | 2 | 2 / 2 | 528 / 597 | unsupported claim | unsupported claim | relevant |
| multiple-three | 2 | 2 | 2 / 2 | 501 / 561 | unsupported claim | model abstained | relevant |
| negative-00 | 0 | 0 | 0 / 0 | 0 / 0 | unknown effective date | unknown effective date | abstained |
| negative-01 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported claim | unsupported claim | abstained |
| negative-02 | 0 | 0 | 0 / 0 | 0 / 0 | conflicting records | conflicting records | abstained |
| negative-03 | 0 | 0 | 0 / 0 | 0 / 0 | conflicting records | conflicting records | abstained |
| negative-04 | 0 | 0 | 0 / 0 | 0 / 0 | ambiguous table | ambiguous table | abstained |
| negative-05 | 0 | 0 | 0 / 0 | 0 / 0 | missing support | missing support | abstained |
| negative-06 | 0 | 0 | 0 / 0 | 0 / 0 | missing support | missing support | abstained |
| negative-07 | 0 | 0 | 0 / 0 | 0 / 0 | missing support | missing support | abstained |
| negative-08 | 0 | 0 | 0 / 0 | 0 / 0 | missing support | missing support | abstained |
| negative-09 | 0 | 0 | 0 / 0 | 0 / 0 | missing support | missing support | abstained |
| negative-10 | 0 | 0 | 0 / 0 | 0 / 0 | missing support | missing support | abstained |
| negative-11 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported question | unsupported question | abstained |
| negative-12 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported question | unsupported question | abstained |
| negative-13 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported question | unsupported question | abstained |
| negative-14 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported question | unsupported question | abstained |
| negative-15 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported question | unsupported question | abstained |
| negative-16 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported question | unsupported question | abstained |
| negative-17 | 0 | 0 | 0 / 0 | 0 / 0 | unsupported question | unsupported question | abstained |

## Stronger model feasibility and portable protocol

The local system reports Intel UHD Graphics 620 with no NVIDIA utility, about 41.0 GB free on D:, and about 7.66 GiB available to Docker. The official Qwen2.5-3B-Instruct Q4_K_M candidate is 2,104,932,768 bytes at revision `7dabda4d13d513e3e842b20f0d435c732f172cbe`, SHA-256 `626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d`. Its official card supports CPU GGUF inference and identifies the instruction checkpoint. The Qwen Research license and artifact size fall outside the existing Apache-2.0 and 1.25 GB CPU profile. The same publisher's 1.72 GB Q3_K_M also exceeds the cap. Exact template behavior, working memory and latency for 3B remain unmeasured because its weights were not acquired. [Official 3B checkpoint and license](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/tree/7dabda4d13d513e3e842b20f0d435c732f172cbe)

The 3B planning estimate is approximately 2.10 GiB for the Q4_K_M weights plus a single 4,096-token FP16 key/value cache, before compute buffers, runtime libraries and process overhead. The cache estimate is 144 MiB using 36 layers, two key/value heads and 128 values per head. Measure working-set residency after loading if that experiment is approved separately. The Qwen Research license limits the standard grant to research or evaluation and requires a separate license for commercial use. [Upstream model configuration](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/blob/main/config.json) · [Pinned research license](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/blob/7dabda4d13d513e3e842b20f0d435c732f172cbe/LICENSE)

The planned stronger comparison uses Qwen2.5-7B-Instruct Q4_K_M on a separately approved device. Its Apache-2.0 weights and CUDA archives are pinned in a dedicated manifest. Use one approved bundle and compare a local Qwen control with the 7B GPU model, with fixed retrieved and oracle contexts and local verification. The GPU trial remains pending. The worker operates on the approved bundle and provisioned files alone. [Pinned GPU manifest](../configs/generation-gpu-evaluation.json) · [Reproduction, approval, commands and cleanup](../docs/runbooks/stronger-model-evaluation.md)

The portable smoke test prepared four answerable Public synthetic cases and one denied-scope control through disposable PostgreSQL. It reviewed and exported the exact local bundle, stopped the database, and ran Qwen inference and draft import in a separate Docker container with networking disabled and no database socket. The exact digest was `46860571f0286f841706093adc3b8eb3bc5d038a68a5d7d43227adfa9583ebc9`. This approval was local to the smoke test.

| Frozen mode | Scored cases | Valid drafts | Verified answers | Verified claims | Median worker latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Retrieved | 5 | 4/4 | 4/4 answerable | 5/5 | 10.16 s |
| Oracle | 4 | 4/4 | 4/4 answerable | 5/5 | 9.76 s |

The scope-denied case abstained before inference. Both modes recorded zero incorrect accepted claims and zero out-of-scope accepted evidence. They included text, a native table, historical evidence and a multi-source answer. The local draft import reproduced application verification without a PostgreSQL connection. The smoke test is a transport and verification check on a small synthetic sample.

A second run used the standalone inference entry point in the non-root application image. Its mounts contained the approved bundle, pinned assets, model manifests and the four worker files. It had no authority snapshot, evidence fixture, reference judgment, PostgreSQL socket or network. Windows verified the returned drafts locally. Both modes again scored 4/4 verified answers with zero incorrect accepts. The observed medians were 14.74 s for retrieved context and 13.67 s for oracle context during that validation run.

## Validation

Both platforms ran Python 3.11 and real PostgreSQL 17 with pgvector. The full suite contains 343 tests, including the original 338. The five new tests are in the non-database suite. The 90% gates remained active and the full suites had zero skipped database tests.

| Environment | Non-database tests | Unit coverage | Full suite | Full coverage |
| --- | ---: | ---: | ---: | ---: |
| Windows 11 | 278 passed, 65 deselected | 90.08% | 343 passed | 92.29% |
| Linux Docker | 278 passed, 65 deselected | 90.17% | 343 passed | 92.36% |

| Validation | Command | Recorded outcome |
| --- | --- | --- |
| Runtime dependencies and static checks | `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | Passed. The final worker split was also checked in Linux with Ruff, strict MyPy over 109 source files and the five focused unit tests. |
| Non-database coverage | `python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | Both platforms exceeded the existing 90% gate. |
| Real PostgreSQL coverage | `python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs` | Passed. Linux supplies `--database-service` against an explicitly disposable service. Windows uses its default disposable PostgreSQL fixture. |
| Migration chain | `python -m alembic history` and `python -m alembic upgrade head` against disposable PostgreSQL | Passed. The chain ends at `0005_lexical_retrieval`. |
| Document regressions | `python scripts/evaluate_native_pdfs.py --repeats 1 --output native.json`, `python scripts/evaluate_ocr.py --require-engine`, `python -m scripts.evaluate_chunks --repeats 1 --output chunks.json` | Linux matched 14/14 native outcomes and page states and 9/9 native table cells. OCR recognized 12/12 pages and located 36/36 regions with 6/979 character edits and 1/127 word edits. Every chunker preserved 14,585/14,585 evidence characters and 99/99 cells. |
| Genuine model checks | `python -m pytest tests/embedding_runtime.py -q` for `BANKINTEL_EMBEDDING_MODEL=e5`, `python -m pytest tests/reranker_runtime.py -q` for each `BANKINTEL_RERANKER` of `minilm-l6` and `minilm-l12`, `python -m pytest tests/generation_runtime.py -q` for each `BANKINTEL_GENERATION_MODEL` of `qwen` and `smollm` | Linux passed three genuine tests for each embedding or reranking model and one for each generation checkpoint. The generation tests used native Linux scratch with verified weights. |
| Embedding holdout | `python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output e5.json` | Linux retained nDCG@10 0.93809 and Recall@10 1.000 on 20 judged answerable questions. |
| Dependency audits | `python scripts/audit_dependencies.py constraints-linux-py311.txt`, the same command with `--dev` and `python -m pip_audit --no-deps -r constraints-embedding-py311.txt` | All three Linux audits reported zero known vulnerabilities. |
| Container and isolation | `docker build -t bankintel-ai:task306b-app .`, `python scripts/validate_container.py --image bankintel-ai:task306b-app --skip-build` and network-disabled container invocations | Passed. Image UID/GID is 10001. API readiness, worker startup and shutdown, read-only offline OCR and the standalone offline generation smoke passed. |
| Documentation and repository | Link and Mermaid parsing, `actionlint`, `git diff --check`, Git exclusion checks and a read-only development DB query | 208 local links and 16 Mermaid diagrams passed. The original development volume remains mounted at the same creation timestamp. The development revision is `0005_lexical_retrieval`. |

### Held retrieval regressions

All five methods retained Recall@10 1.000 on 20 judged answerable questions from the 22-case regression. The Task 304 and 305 methods use their frozen development selections.

| Method | nDCG@10 |
| --- | ---: |
| PostgreSQL lexical | 0.86081 |
| E5 exact cosine | 0.93809 |
| Equal RRF | 0.92619 |
| Weighted RRF | 0.91964 |
| MiniLM L12 | 0.90773 |

```bash
python -m scripts.evaluate_retrieval --split held --selected-profile english-field \
  --model-root models/task302 --artifact-root "$SCRATCH" --output retrieval-held.json
python -m scripts.evaluate_hybrid --split held --selection "$TASK304_DEV_JSON" \
  --model-root models/task302 --artifact-root "$SCRATCH" --output hybrid-held.json
python -m scripts.evaluate_reranking --split held --selection "$TASK305_DEV_JSON" \
  --model-root models/task305 --embedding-root models/task302 \
  --artifact-root "$SCRATCH" --output rerank-held.json
```

An early diagnostic attempt failed the required candidate-depth validation and was corrected to set both bounds to five. An initial focused test used a positional fixture argument and was corrected. Initial Ruff and format checks caught line wrapping introduced during implementation. The first Windows full run missed the OCR engine at test collection and failed seven mandatory OCR cases. The rerun configured the verified executable and language data before collection and passed all 343 tests.

Windows matched the Linux native PDF, OCR, chunking and E5 holdout denominators and scores. It passed three genuine checks for each E5 and MiniLM checkpoint and one for each generation checkpoint. The genuine generation gates took 22.91 s and 25.59 s on Windows, and 27.68 s and 32.04 s on Linux, in Qwen then SmolLM2 order. Windows runtime, development and embedding dependency audits also reported zero known vulnerabilities.

The larger 3B and GPU experiments were unexecuted. Hosted CI is unverified. GitHub reported no run for Task 306 base commit `fba1a6c` during this work. Task 306B remains uncommitted on `Rag`.

## Change inventory

- Application context and request contracts gain the optional requested-field packing mode and explicit omission reason. The accepted draft and citation verification rules stay intact.
- `scripts/diagnose_generation.py` and `scripts/generation_study.py` implement stage diagnostics and verifier controls. `scripts/evaluate_generation.py` reuses the relocated RSS probe in `scripts/generation_resources.py`.
- `scripts/evaluate_generation_bundle.py` and `scripts/generation_bundle.py` implement local authority and scoring. `scripts/run_generation_bundle.py`, `scripts/generation_exchange.py` and `scripts/generation_gpu.py` implement the standalone worker. Its optional GPU pins are in `configs/generation-gpu-evaluation.json`.
- `tests/unit/test_generation_diagnostics.py` covers requested-field packing, stage attribution, verifier controls, exact export approval, source integrity and untrusted draft import.
- The architecture and ADR, stronger-model runbook, README, roadmap and debt register describe the evaluation boundary. The Task 306 report links here.
