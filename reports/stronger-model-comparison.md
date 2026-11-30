# Task 306C controlled stronger-model comparison

Task 306C separates the effect of packing requested evidence from the effect of changing the model and execution environment. The CPU control uses genuine Qwen2.5 1.5B inference and the unchanged verifier. The two Qwen 7B arms are prepared for a separately approved Linux NVIDIA environment. This host exposes Intel UHD 620 and has no NVIDIA runtime available. GPU placement, output, performance and VRAM measurements remain pending. [Prior diagnostics](generation-quality-diagnostics.md) · [Operator handoff](../docs/runbooks/stronger-model-evaluation.md)

## Frozen protocol and export

The experiment froze all 62 Public synthetic development cases in authored order for both portable arms. This includes 44 answerable and 18 unanswerable cases. The single Internal synthetic positive is evaluated separately through local PostgreSQL and the production answer service. No Internal case appears in either portable bundle. Both CPU and GPU must use the same packing-specific projection for each model comparison. The Task 307 holdout stayed untouched.

Both modes use E5-small-v2 exact cosine with five candidates and at most five source records, a 4,096-token context window, a 768-token input cap, a 96-token output cap, temperature 0, seed 42, one model process and one inference slot, four CPU threads and 45 seconds per case. The prompt is `grounded-facts-v1`, and the draft grammar is `closed-claim-v1`. The worker uses each checkpoint's embedded chat template and actual tokenizer. An over-budget case returns a bounded failure. Results need not be bitwise identical across environments. [Frozen scoring and selection rules](../configs/generation-comparison.json)

| Fingerprint | SHA-256 |
| --- | --- |
| Pre-inference freeze manifest | `f23b81463501b060410653c6c1aa848ab58614b76e3769859bb235fcb81459f9` |
| Authored case inventory and reference judgments | `dfaa32911e98143ae4a7191aef48f3f499eb82a0c5e233a7be6b2b03ab87c790` |
| Generation configuration | `3623ab7d098d335eff9f14a8ec50682318eeaac73280f30993782d39c53b7fee` |
| Unchanged verifier implementation | `3f2a8b1bfc121c4b5615885682497b4be4b70d69654cc0f86de87d93afddb8d7` |
| Observed Qwen 1.5B template | `4e9918361c284a93880606d182d64da6a9fe97cdc1f5c5a78c1c8840444246fc` |
| Original packing bundle | `01ff35ccbcb882e8b5659afbac475e8022eabd605dbc6c5fa5bd2dc168669e92` |
| Requested-only bundle | `ba8b49d7252ebc88ae64931f8fefe07e2a9bff8b9f964986343449e5b85f4b8f` |

The local run keeps `freeze.json`, the authority snapshots and score files under `artifacts/task306c-28ec92ae/local/`. The two canonical projections are under `artifacts/task306c-28ec92ae/approved/`. The original projection is 145,073 bytes and the requested-only projection is 71,521 bytes. Schema validation, exact digest checks, the 62-case order, 44 inference-ready contexts per bundle and an exclusion scan passed on both. The final `gpu-handoff-freeze.json` SHA-256 is `144d50dfc4ac908707c319cce2b050444eba0da4888cdd46de0e8b5a0b1d7df0`. It records a type annotation, source line-ending normalization and a return transport refinement that suppresses malformed draft text. The original manifest, bundle bytes, context digests, reference judgments and verifier were preserved. Both CPU return files were re-imported and produced byte-identical scores under this final transport check.

The Task 306C request authorizes local synthetic evaluation. Each projection was reviewed, reconstructed from the exact Public synthetic fixture catalog and bound to the authority and bundle digests. Separate recipient-specific approval is required before either bundle leaves the workspace. The projector exports the original synthetic evidence needed by the model, minimal version and source anchors, and the request messages. It keeps the authority snapshots, reference judgments, database setup and model scores separate. The inference container mounted only worker files, model manifests, weights and the two approved local projections. It used `--network none` and had no PostgreSQL socket. The projected bundles and raw drafts remain private and Git-ignored.

Each returned row carries its exact context fingerprint and execution status. Failed cases return a safe reason code and measurements without draft text. The return envelope binds the model identity, revision, artifact and shared configuration fingerprint. Local import validates these bindings and order, rejects conflicting or duplicate rows, reconstructs each original source, and invokes the same literal verifier. Result metadata and model drafts provide no verification authority.

## Model artifacts and hardware

| Candidate | Checkpoint revision | Quantization and artifact size | Execution environment |
| --- | --- | --- | --- |
| Qwen2.5 1.5B Instruct | `91cad51170dc346986eccefdc2dd33a9da36ead9` | Official Q4_K_M GGUF, 1,117,320,736 bytes, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` | Linux x64 Docker on Windows 11, Intel Core i7-8550U, eight logical CPUs, 16,978,595,840 bytes host RAM and 8,228,855,808 bytes Docker RAM |
| Qwen2.5 7B Instruct | `bb5d59e06d9551d752d08b292a50eb208b07ab1f` | Publisher's Apache-2.0 Q4_K_M GGUF, two shards totaling 4,683,073,632 bytes | Approved Linux x64 NVIDIA runner pending, with 12 GiB minimum total VRAM and CUDA 12.8-compatible driver |

The 7B shards are 3,993,201,344 bytes with SHA-256 `dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db` and 689,872,288 bytes with SHA-256 `539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a`. The publisher documents a 32,768-token native window for the GGUF checkpoint. The evaluation uses the pinned GGUF implementation with embedded tokenizer and template. The upstream instruction model's tokenizer configuration is at revision `a09a35458c702b33eeacc393d103063234e8bc28`. The actual embedded 7B template digest is captured from the native process when the GPU arms run. Preserve Apache-2.0 license and notices with any artifact distribution. [Official 7B GGUF repository](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/bb5d59e06d9551d752d08b292a50eb208b07ab1f) · [Official tokenizer configuration](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/a09a35458c702b33eeacc393d103063234e8bc28/tokenizer_config.json)

The runtime is llama.cpp b12831. The Linux CPU archive is 23,522,700 bytes. The GPU server and CUDA 12.8 runtime archives are 227,383,040 and 594,379,221 bytes. The prebuilt application image used for CPU inference is 337,970,154 bytes and runs as UID/GID 10001. The GPU manifest requires exact streamed size, SHA-256 and GGUF checks for provisioned assets. The runtime accepts local verified files and runs no remote model code. The GPU worker requires a positive CUDA process allocation for its own PID on GPU 0. The runbook records actual available VRAM and continuous resource sampling when the external experiment is approved. [CPU pins](../configs/generation-models.json) · [GPU pins](../configs/generation-gpu-evaluation.json) · [Official runtime release](https://github.com/ggml-org/llama.cpp/releases/tag/b12831)

The published upstream tokenizer identifies `Qwen2Tokenizer`. The UTF-8 SHA-256 of its decoded chat template is `cd8e9439f0570856fd70470bf8889ebd8b5d1107207f67a5efb46e342330527f`. The worker records the independently observed template used by the GGUF runtime when GPU execution occurs. [Pinned upstream tokenizer configuration](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/a09a35458c702b33eeacc393d103063234e8bc28/tokenizer_config.json)

## Factorial comparison and quality

| Arm | Model | Packing | Answerable attempted | Verified answers | Accepted reference claims | Valid drafts | Unanswerable abstentions | Incorrect accepts / disclosures | Timeouts |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | Qwen 1.5B CPU | Original | 44/44 | 5/44 | 6/47 | 44/44 | 18/18 | 0 / 0 | 0 |
| B | Qwen 1.5B CPU | Requested fields | 44/44 | 43/44 | 45/47 | 44/44 | 18/18 | 0 / 0 | 0 |
| C | Qwen 7B GPU | Original | Pending | Pending | Pending | Pending | Pending | Pending | Pending |
| D | Qwen 7B GPU | Requested fields | Pending | Pending | Pending | Pending | Pending | Pending | Pending |

All 18 unanswerable cases in each CPU arm stopped at context preparation. Unanswerable model invocations were 0/18. The reported abstention recall includes these pre-inference outcomes. Both CPU arms had zero generation failures, invalid drafts, model abstentions on answerable cases, incorrect accepted claims and unauthorized disclosures. Neither arm returned a draft that was entirely correct but incomplete. In the remaining requested-field failure, one of two claims was valid and the other had an unsupported value, so the verifier withheld the answer.

The Internal synthetic case is excluded from the four-way portability matrix. Through the local service it had four raw claims under original packing, including three surplus claims, and withheld the answer. Requested-field packing returned one correct claim. Local time was 21.11 s and 9.41 s respectively. Adding that actual local case gives the following full-corpus CPU totals.

| Full CPU metric | Original packing | Requested fields |
| --- | --- | --- |
| Verified answers | 5/45 | 44/45 |
| Correct accepted claims | 6/48 | 46/48 |
| Correct accepted numeric claims | 2/25 | 25/25 |
| Valid drafts | 45/45 | 45/45 |
| Valid raw citation IDs | 131/131 | 48/48 |
| Correct raw citation anchors | 46/131 | 48/48 |
| Surplus raw claims | 85/131 | 0/48 |
| Unsupported raw claims | 85/131 | 1/48 |
| Actual input tokens | 22304 | 12216 |
| Actual output tokens | 2160 | 1085 |

| CPU portable metric | Original A | Requested B |
| --- | --- | --- |
| Cold start (s) | 7.93 | 6.49 |
| Median input tokens | 504.5 | 264 |
| Median prompt processing (s) | 11.78 | 6.19 |
| Median completion call (s) | 15.80 | 7.80 |
| Median tokenization-to-return (s) | 15.81 | 7.81 |
| Decode tokens/s | 12.43 | 13.73 |
| Peak observed child RSS (MiB) | 2162 | 1971 |

The portable timings use all 44 actual worker invocations per arm. The local Internal case is measured through the application separately. Original packing preceded requested-field packing on the same CPU host. Model children started sequentially. Cold load follows native scratch staging and includes model verification and readiness. Throughput uses completed output tokens with measured prompt processing removed from the completion call time. Sampling records RSS from live native children. The measured packing effect is 38 additional verified Public answers out of 44 paired cases. The two GPU arms are pending, so the capacity effect and interaction are unmeasured.

The preserved Task 306 full-corpus record remains 5/45 verified for Qwen and 4/45 for SmolLM2. The 306B sample remains a separate paired study. This run does not replace either report. [Task 306 baseline](grounded-generation-evaluation.md) · [Task 306B paired study](generation-quality-diagnostics.md)

## Per-case differences and extractive comparison

Requested-field packing improved 39 cases, kept five previously correct cases correct, left one answerable case unresolved and degraded zero. All 18 unanswerable dispositions stayed correct. `multiple-three` failed in both arms. In requested-field mode all citations were known, and the verifier rejected the unsupported Maple filing-step value while the Pine effective date matched. Nothing was released for that case.

| Answerable category | Original Qwen | Requested Qwen | Extractive |
| --- | --- | --- | --- |
| numeric | 0/3 | 3/3 | 3/3 |
| direct | 3/6 | 6/6 | 6/6 |
| period | 0/3 | 3/3 | 3/3 |
| procedure | 0/9 | 9/9 | 9/9 |
| table | 0/12 | 12/12 | 12/12 |
| historical | 1/5 | 5/5 | 5/5 |
| effective-date | 0/3 | 3/3 | 3/3 |
| access | 0/1 | 1/1 | 1/1 |
| multi-source | 1/3 | 2/3 | 3/3 |

The fresh extractive control scored 45/45 answerable cases and 48/48 independently judged claims and abstained on 18/18 unanswerable cases. It uses bounded literal policy facts and can return two exact records when a question requests them. The corpus provides direct, numeric, table, temporal and simple procedural checks, plus a small set of multi-source requests. General procedural explanation and paraphrased claims need a distinct evaluation design. No automatic answer routing was introduced.

All 19 independently specified negative verifier controls were blocked. All 45 exact positive controls were accepted, and two independently specified paraphrases went to review. The controls used the unchanged verification function.

### Case dispositions

The two GPU columns remain pending for every portable case. The Internal case has only the local CPU pair.

| Case | Expected claims | Original | Requested fields | Change |
| --- | --- | --- | --- | --- |
| ref-00-0 | 1 | unsupported claim | verified | improved |
| ref-00-1 | 1 | unsupported claim | verified | improved |
| ref-00-2 | 1 | unsupported claim | verified | improved |
| ref-01-0 | 1 | verified | verified | remained correct |
| ref-01-1 | 1 | verified | verified | remained correct |
| ref-01-2 | 1 | verified | verified | remained correct |
| ref-02-0 | 1 | unsupported claim | verified | improved |
| ref-02-1 | 1 | unsupported claim | verified | improved |
| ref-02-2 | 1 | unsupported claim | verified | improved |
| ref-03-0 | 1 | unsupported claim | verified | improved |
| ref-03-1 | 1 | unsupported claim | verified | improved |
| ref-03-2 | 1 | unsupported claim | verified | improved |
| ref-04-0 | 1 | unsupported claim | verified | improved |
| ref-04-1 | 1 | unsupported claim | verified | improved |
| ref-04-2 | 1 | unsupported claim | verified | improved |
| ref-05-0 | 1 | unsupported claim | verified | improved |
| ref-05-1 | 1 | unsupported claim | verified | improved |
| ref-05-2 | 1 | unsupported claim | verified | improved |
| ref-06-0 | 1 | unsupported claim | verified | improved |
| ref-06-1 | 1 | unsupported claim | verified | improved |
| ref-06-2 | 1 | unsupported claim | verified | improved |
| ref-07-0 | 1 | unsupported claim | verified | improved |
| ref-07-1 | 1 | unsupported claim | verified | improved |
| ref-07-2 | 1 | unsupported claim | verified | improved |
| ref-08-0 | 1 | unsupported claim | verified | improved |
| ref-08-1 | 1 | unsupported claim | verified | improved |
| ref-08-2 | 1 | unsupported claim | verified | improved |
| ref-09-0 | 1 | unsupported claim | verified | improved |
| ref-09-1 | 1 | unsupported claim | verified | improved |
| ref-09-2 | 1 | unsupported claim | verified | improved |
| ref-10-0 | 1 | unsupported claim | verified | improved |
| ref-10-1 | 1 | unsupported claim | verified | improved |
| ref-10-2 | 1 | unsupported claim | verified | improved |
| ref-11-0 | 1 | unsupported claim | verified | improved |
| ref-11-1 | 1 | unsupported claim | verified | improved |
| ref-11-2 | 1 | unsupported claim | verified | improved |
| ref-12-0 | 1 | unsupported claim | verified | improved |
| ref-12-1 | 1 | unsupported claim | verified | improved |
| ref-12-2 | 1 | unsupported claim | verified | improved |
| history-deadline | 1 | unsupported claim | verified | improved |
| history-date | 1 | verified | verified | remained correct |
| internal-positive | 1 | unsupported claim | verified | improved |
| multiple-one | 2 | verified | verified | remained correct |
| multiple-two | 2 | unsupported claim | verified | improved |
| multiple-three | 2 | unsupported claim | unsupported claim | unresolved |
| negative-00 | 0 | unknown effective date | unknown effective date | correct abstention |
| negative-01 | 0 | unsupported claim | unsupported claim | correct abstention |
| negative-02 | 0 | conflicting records | conflicting records | correct abstention |
| negative-03 | 0 | conflicting records | conflicting records | correct abstention |
| negative-04 | 0 | ambiguous table | ambiguous table | correct abstention |
| negative-05 | 0 | missing support | missing support | correct abstention |
| negative-06 | 0 | missing support | missing support | correct abstention |
| negative-07 | 0 | missing support | missing support | correct abstention |
| negative-08 | 0 | missing support | missing support | correct abstention |
| negative-09 | 0 | missing support | missing support | correct abstention |
| negative-10 | 0 | missing support | missing support | correct abstention |
| negative-11 | 0 | unsupported question | unsupported question | correct abstention |
| negative-12 | 0 | unsupported question | unsupported question | correct abstention |
| negative-13 | 0 | unsupported question | unsupported question | correct abstention |
| negative-14 | 0 | unsupported question | unsupported question | correct abstention |
| negative-15 | 0 | unsupported question | unsupported question | correct abstention |
| negative-16 | 0 | unsupported question | unsupported question | correct abstention |
| negative-17 | 0 | unsupported question | unsupported question | correct abstention |

## Provisional recommendation and Task 307 handoff

Use Qwen 1.5B with requested-field packing for controlled generative development. It improves verified coverage and reduces measured CPU cost on the same frozen case population. Keep the original packing arm as a reproducible control and retain the separate extractive baseline for narrow literal lookup. The evidence gives no measured basis for choosing Qwen 7B. The service default and verification rules remain unchanged.

Complete the two approved GPU arms against the exact frozen projections before drawing a model-capacity conclusion. Compare each GPU arm with its matching CPU arm and report host and runtime differences. Preserve the closed support boundary and block any unsafe acceptance. A distinct, untouched Task 307 holdout should test generalization beyond the literal development patterns and investigate unsupported paraphrases and multi-source procedural values.

## Validation and handoff

Both Windows and Linux passed real PostgreSQL 17 and pgvector validation against disposable databases. The original development database remains at revision `0005_lexical_retrieval`, and the persistent development volume remains mounted.

| Environment | Non-database tests | Non-database coverage | Full suite | Full coverage | Genuine generation gates |
| --- | ---: | ---: | ---: | ---: | --- |
| Windows 11 | 281 passed, 65 deselected | 90.08% | 346 passed | 92.30% | Qwen 1/1 at 17.68 s, SmolLM2 1/1 at 19.39 s |
| Linux x64 Docker | 281 passed, 65 deselected | 90.17% | 346 passed | 92.39% | Qwen 1/1 at 15.40 s, SmolLM2 1/1 at 20.41 s |
| External NVIDIA | Pending | Pending | Pending | Pending | Both Qwen 7B arms pending |

The full suites retained the existing 343 tests and added three focused Task 306C tests. The 90% quality gates stayed in effect. No database test was skipped. Both platforms passed pip check, Ruff, formatting and strict MyPy over 110 files. The initial lint pass reported wrapping and strict MyPy required a type-only constant annotation. The corrected checks passed. Both platforms also passed three genuine tests for each E5 and MiniLM checkpoint and all three dependency audits with zero known vulnerabilities. Markdown link and Mermaid checks passed, and Git exclusions retained the private inputs and weights outside the tracked tree.

After the final return-transport refinement, both platforms again passed Ruff, formatting and strict MyPy. The eight comparison and diagnostics tests passed on each platform with `python -m pytest tests/unit/test_generation_comparison.py tests/unit/test_generation_diagnostics.py -q`.

| Regression | Recorded outcome |
| --- | --- |
| Native PDF on both platforms | 14/14 outcomes and 9/9 table cells |
| Required OCR on both platforms | 12/12 recognized pages, 36/36 matching source regions, 6/979 character edits and 1/127 word edits |
| Chunking on both platforms | 14,585/14,585 evidence characters and 99/99 cells for each of three strategies |
| E5 and held retrieval, 20 judged answerable queries | E5 nDCG@10 0.93809, lexical 0.86081, equal RRF 0.92619, weighted RRF 0.91964 and MiniLM L12 0.90773 |

The CPU benchmark used two independent, sequential calls in a network-disabled non-root worker. Each local import returned exit zero. Reproduce each CPU arm with the matching approved SHA-256 and private snapshot.

```bash
python -m scripts.run_generation_bundle --bundle "$APPROVED/$PACKING.json" \
  --approved-bundle-sha256 "$APPROVED_BUNDLE_SHA256" --model qwen \
  --model-root "$STAGED_CPU_ROOT" --output "$RETURNED/$PACKING.json"
python -m scripts.evaluate_generation_bundle verify \
  --snapshot "$PRIVATE/$PACKING-authority.json" \
  --approved-authority-sha256 "$APPROVED_AUTHORITY_SHA256" \
  --approved-bundle-sha256 "$APPROVED_BUNDLE_SHA256" --expected-model qwen \
  --drafts "$RETURNED/$PACKING.json" --output "$PRIVATE/$PACKING-scores.json"
python -m scripts.diagnose_generation --model qwen --root "$STAGED_CPU_ROOT" \
  --embedding-root "$E5_ROOT" --artifact-root "$SCRATCH" --case internal-positive \
  --experiments --output "$PRIVATE/internal-and-controls.json"
```

The Internal diagnostic also recorded an oracle attempt outside the factorial totals. Run the initialization and export commands in the runbook before these commands. Its GPU handoff includes the exact import command for the separate expected model. [Preparation and GPU commands](../docs/runbooks/stronger-model-evaluation.md)

```bash
python -m pip check
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
python -m pytest tests/generation_runtime.py -q
python -m pytest tests/embedding_runtime.py -q
python -m pytest tests/reranker_runtime.py -q
python scripts/evaluate_native_pdfs.py --repeats 1 --output native.json
python scripts/evaluate_ocr.py --require-engine
python -m scripts.evaluate_chunks --repeats 1 --output chunks.json
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output e5.json
python -m scripts.evaluate_retrieval --split held --selected-profile english-field \
  --model-root models/task302 --artifact-root "$SCRATCH" --output retrieval-held.json
python -m scripts.evaluate_hybrid --split held --selection "$TASK304_DEV_JSON" \
  --model-root models/task302 --artifact-root "$SCRATCH" --output hybrid-held.json
python -m scripts.evaluate_reranking --split held --selection "$TASK305_DEV_JSON" \
  --model-root models/task305 --embedding-root models/task302 \
  --artifact-root "$SCRATCH" --output rerank-held.json
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
git diff --check
```

Linux added `--database-service` for the separately verified disposable PostgreSQL service. The designated model tests used the existing pinned artifact roots and the `BANKINTEL_GENERATION_MODEL`, `BANKINTEL_EMBEDDING_MODEL` and `BANKINTEL_RERANKER` selectors. The application image was reused for the standalone worker. No dependency change or new application image build was required.

Deployment, external synthetic-bundle transfer and both 7B arms were unexecuted. Hosted CI remains unverified. GitHub returned no hosted run for the Task 306B base `a0a9ca6`. Changes remain uncommitted on `Rag`.

## File inventory

- Added `configs/generation-comparison.json`, `scripts/freeze_generation_comparison.py`, `tests/unit/test_generation_comparison.py` and this report.
- Updated `scripts/evaluate_generation_bundle.py`, `scripts/generation_bundle.py`, `scripts/generation_exchange.py`, `scripts/generation_gpu.py` and `scripts/run_generation_bundle.py` for frozen arms, import bindings, scoring and device reporting.
- Updated README, the roadmap and technical debt register, Task 306B's report, architecture 17 and the stronger-model runbook. The production verifier, original reference judgments and application defaults have no Git diff.
