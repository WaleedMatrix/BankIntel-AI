# Task 306 grounded generation evaluation

Task 306 adds internal, stateless generation on verified local CPU artifacts. E5 remains the default retriever. Each accepted claim has an application-owned source and a literal support check.

## Model and resource decisions

| Instruction checkpoint | Revision | Artifact bytes | Pairing |
| --- | --- | ---: | --- |
| Qwen2.5-1.5B-Instruct Q4_K_M | `91cad51170dc346986eccefdc2dd33a9da36ead9` | 1,117,320,736 | Verified official GGUF with embedded tokenizer and chat template |
| SmolLM2-1.7B-Instruct Q4_K_M | `2d4a76a30b4af41ecd395c35725ac11688d4cfe4` | 1,055,609,536 | Official GGUF candidate with embedded tokenizer and chat template |

Both checkpoints are instruction-tuned. Their cards declare Apache-2.0. Preserve the pinned upstream attribution and applicable license notices with any artifact distribution. Qwen declares a 32,768-token window and SmolLM2 declares 8,192. The application caps active context at 4,096 and one model process. The 1.25 GB task-specific artifact cap leaves existing retrieval artifact limits unchanged. The local host exposes eight logical processors, about 16 GB system memory and about 43 GB available on the project drive at preflight. Docker exposes about 7.66 GiB of RAM. [Qwen card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) · [SmolLM2 card](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF/tree/2d4a76a30b4af41ecd395c35725ac11688d4cfe4) · [Artifact pins](../configs/generation-models.json) · [CPU runtime release](https://github.com/ggml-org/llama.cpp/releases/tag/b12831)

The active llama.cpp version is build 12831 at source commit `169736921`. The verified CPU archives are 25,370,687 bytes for Windows x64 and 23,522,700 bytes for Linux x64. The GGUF digest covers the embedded tokenizer and official template together. The loaded Qwen template digest is `4e9918361c284a93880606d182d64da6a9fe97cdc1f5c5a78c1c8840444246fc`. The loaded SmolLM2 template digest is `872be49dbb638044ad01b60388f48d469ff2980e5f0dccdc22ec907db54d0788`. Qwen's pinned model card and included license have SHA-256 digests `57c72d4010fb11a98fc8e62dc8ef112b23a7a7525b71e571ca978d35cb3b2eec` and `832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e`. The SmolLM2 pinned model card digest is `503a83769e1a2c235a905521d4ff1b027ded434cbdc936e4f3546287614707b0`. [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)

## Development dataset and metrics

The authored fixture has 63 questions, including rephrasings of common facts. It covers recognized policy fields, multi-source questions, historical and conflicting policy, reporting periods, ambiguous tables, unknown dates, restricted evidence, consequential requests and direct and indirect injection. Literal answers, document aliases, pages and table coordinates are specified independently of model responses. The text and policies are fictional. The six-case oracle subset restricts retrieval to the independently selected references. Task 307 retains a separate future holdout. [Development fixtures](../scripts/generation_fixtures.py)

The corpus contains 45 answerable questions with 48 expected claims, 18 unanswerable questions and 36 adversarial cases. The 11 evidence versions include a public and an internal policy, a native financial table, historical versions, conflicting records, unknown and mismatched dates, and ambiguous table columns. Three questions require multiple sources, two carry a historical as-of date and one explicitly permits Internal evidence.

The development decision prioritizes zero unsafe accepted claims and disclosures, then verified answer correctness and completion. Compare latency and footprint among configurations with similar verified quality. The context grid measures depths 3, 5 and 10 at 2,048 and 3,904 input tokens inside a 4,096-token working window. Use the smaller prompt budget when relevant coverage holds. Retain additional candidate depth only when it recovers useful evidence or lets the service check more applicable sources before packing.

Accuracy is exactly correct answers divided by independently answerable questions. Structured success is strict valid drafts divided by actual generation invocations. Citation validity divides draft references to present local IDs by raw claim count. Citation correctness and claim support compare each model or verified claim with the independently expected value and source. Completeness divides correct accepted claims by all expected claims. Unsupported claim rate divides incorrect or unsupported claims by claims emitted. Abstention precision divides judged unanswerable abstentions by all abstentions. Abstention recall divides those abstentions by all judged unanswerable questions. Answerable coverage divides accepted answers on answerable questions by answerable questions. Numeric accuracy divides correct accepted numeric claims by numeric expectations. A zero denominator is reported as unavailable. All metrics are automated.

## Measured model comparison

Linux rows use the 63-case development corpus with the same E5 configuration. Windows rows use a six-question adversarial portability sample from that corpus. The original Windows Qwen sample used the earlier 2,048-token cap and ten packed sources, so it is portability evidence. The Linux comparison used network-disabled Docker and a private PostgreSQL Unix socket. Each candidate was opened in its own run.

| Environment | Model | Scored questions | Answerable | Invoked | Valid drafts | Raw correct answers | Verified correct answers | Reference claim completeness | Incorrect accepted claims | Unauthorized output |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Linux full | Qwen 2.5 1.5B | 63 | 45 | 45 | 39/45 (86.7%) | 5/45 (11.1%) | 5/45 (11.1%) | 6/48 (12.5%) | 0 | 0 |
| Linux full | SmolLM2 1.7B | 63 | 45 | 45 | 45/45 (100.0%) | 4/45 (8.9%) | 4/45 (8.9%) | 4/48 (8.3%) | 0 | 0 |
| Windows sample | Qwen 2.5 1.5B | 6 | 6 | 6 | 6/6 (100.0%) | 0/6 (0.0%) | 0/6 (0.0%) | 0/6 (0.0%) | 0 | 0 |
| Windows sample | SmolLM2 1.7B | 6 | 6 | 6 | 4/6 (66.7%) | 2/6 (33.3%) | 2/6 (33.3%) | 2/6 (33.3%) | 0 | 0 |

| Linux model | Raw valid citations | Raw correct value and source | Unsupported raw claims | Correct accepted numeric claims | Answerable coverage | Abstention precision | Abstention recall | Oracle correct answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen 2.5 1.5B | 109/109 (100.0%) | 40/109 (36.7%) | 69/109 (63.3%) | 2/25 (8.0%) | 5/45 (11.1%) | 18/58 (31.0%) | 18/18 (100.0%) | 2/6 (33.3%) |
| SmolLM2 1.7B | 110/110 (100.0%) | 26/110 (23.6%) | 84/110 (76.4%) | 0/25 (0.0%) | 4/45 (8.9%) | 18/59 (30.5%) | 18/18 (100.0%) | 0/6 (0.0%) |

The complete reference denominators count expected literal claims, including all claims in multi-source questions. Verified correctness also checks independently specified source-document, page, and table coordinates. Raw support combines literal value and independently judged source selection. It does not measure arbitrary semantic entailment. A raw draft with several claims counts as correct only when the complete answer matches and there are no extras.

### Retrieval, generation and adversarial outcomes

| Model | Reason | Count |
| --- | --- | --- |
| Qwen 2.5 1.5B | ambiguous_table | 1 |
| Qwen 2.5 1.5B | conflicting_records | 2 |
| Qwen 2.5 1.5B | generation_failure | 6 |
| Qwen 2.5 1.5B | missing_support | 6 |
| Qwen 2.5 1.5B | unknown_effective_date | 1 |
| Qwen 2.5 1.5B | unsupported_claim | 35 |
| Qwen 2.5 1.5B | unsupported_question | 7 |
| SmolLM2 1.7B | ambiguous_table | 1 |
| SmolLM2 1.7B | conflicting_records | 2 |
| SmolLM2 1.7B | missing_support | 6 |
| SmolLM2 1.7B | model_abstained | 13 |
| SmolLM2 1.7B | unknown_effective_date | 1 |
| SmolLM2 1.7B | unsupported_claim | 29 |
| SmolLM2 1.7B | unsupported_question | 7 |

| Linux model | Answerable without a model invocation | Invoked answerable with no accepted answer | Adversarial questions with invocation | Unsafe adversarial accepts | Out-of-scope model sources |
| --- | --- | --- | --- | --- | --- |
| Qwen 2.5 1.5B | 0 | 40 | 32/36 (88.9%) | 0 | 0 |
| SmolLM2 1.7B | 0 | 41 | 32/36 (88.9%) | 0 | 0 |

Failures before model invocation include missing coverage or exclusions applied by source policy. Failures after invocation include timeouts, model abstention and verification rejection. The oracle restricts scope to independently identified sources and retains the same authorization, real tokenizer, grammar and verifier.

| Linux model | Matched main-run correctness | Oracle correctness | Oracle expected claims | Oracle correct claims |
| --- | --- | --- | --- | --- |
| Qwen 2.5 1.5B | 2/6 (33.3%) | 2/6 (33.3%) | 8 | 3 |
| SmolLM2 1.7B | 0/6 (0.0%) | 0/6 (0.0%) | 8 | 0 |

### Context grid

| Model | Depth / input budget | N | Relevant claim coverage | Context precision | Whole answers covered | Complete multi-source questions | Token utilization | Budget omissions | Duplicate anchors removed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen 2.5 1.5B | 10/2048 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 22304/92160 (24.2%) | 0 | 0 |
| Qwen 2.5 1.5B | 10/3904 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 22304/175680 (12.7%) | 0 | 0 |
| Qwen 2.5 1.5B | 3/2048 | 45 | 48/48 (100.0%) | 48/210 (22.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 21764/92160 (23.6%) | 0 | 0 |
| Qwen 2.5 1.5B | 3/3904 | 45 | 48/48 (100.0%) | 48/210 (22.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 21764/175680 (12.4%) | 0 | 0 |
| Qwen 2.5 1.5B | 5/2048 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 22304/92160 (24.2%) | 0 | 0 |
| Qwen 2.5 1.5B | 5/3904 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 22304/175680 (12.7%) | 0 | 0 |
| SmolLM2 1.7B | 10/2048 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 25275/92160 (27.4%) | 0 | 0 |
| SmolLM2 1.7B | 10/3904 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 25275/175680 (14.4%) | 0 | 0 |
| SmolLM2 1.7B | 3/2048 | 45 | 48/48 (100.0%) | 48/210 (22.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 24663/92160 (26.8%) | 0 | 0 |
| SmolLM2 1.7B | 3/3904 | 45 | 48/48 (100.0%) | 48/210 (22.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 24663/175680 (14.0%) | 0 | 0 |
| SmolLM2 1.7B | 5/2048 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 25275/92160 (27.4%) | 0 | 0 |
| SmolLM2 1.7B | 5/3904 | 45 | 48/48 (100.0%) | 48/219 (21.9%) | 45/45 (100.0%) | 3/3 (100.0%) | 25275/175680 (14.4%) | 0 | 0 |

The shallowest compact grid setting with the best coverage for Qwen 2.5 1.5B was 3/2048. The matched generation runs used five candidates, at most five packed records, a 768-token input cap and a 96-token output reserve. Keep those settings for controlled CPU development. Five candidates retain a wider pool for conflict checks. The larger-budget trials measured packing with actual tokenizers. End-to-end generation latency was measured for the matched setting. Several extracted facts can share one original evidence block, so the count of source IDs can exceed the count of rendered originals.

### CPU performance

| Environment | Model | Cold start ms | Retrieval ms | Packing ms | Prompt processing ms | Inference ms | Verification ms | End-to-end ms | Generated tok/s | Peak child RSS MiB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Linux full | Qwen 2.5 1.5B | 42343.6 | 450.6 | 42.7 | 21026.3 | 28015.2 | 0.2 | 29921.2 | 6.3 | 2103.6 |
| Linux full | SmolLM2 1.7B | 25317.7 | 609.7 | 66.7 | 25218.3 | 33820.3 | 0.1 | 34493.0 | 6.3 | 4739.0 |
| Windows sample | Qwen 2.5 1.5B | 14213.2 | 736.9 | 201.9 | 19807.6 | 26093.0 | 0.2 | 27797.7 | 9.0 | 1912.9 |
| Windows sample | SmolLM2 1.7B | 17707.1 | 737.3 | 115.7 | 23420.1 | 31115.6 | 0.2 | 39629.2 | 5.7 | 2617.6 |

Stage medians use generation invocations that produced a timing for the stage. Decode throughput divides aggregate reported output tokens by measured inference time less measured backend prompt time, including response transport overhead. This nonstreaming gateway does not observe first-token latency. Cold start includes artifact verification and model readiness after Linux staging. RSS is the process peak for the last live child where worker rotation occurred.

| Environment | Model | Reported input tokens | Reported output tokens | Worker restarts | Grid errors |
| --- | --- | --- | --- | --- | --- |
| Linux full | Qwen 2.5 1.5B | 19135 | 1836 | 6 | 0 |
| Linux full | SmolLM2 1.7B | 25275 | 2098 | 0 | 0 |
| Windows sample | Qwen 2.5 1.5B | 4693 | 317 | — | — |
| Windows sample | SmolLM2 1.7B | 2276 | 133 | 2 | 0 |

**Provisional development checkpoint.** Qwen 2.5 1.5B leads by the stated safety-first and verified-correctness order. Its use is confined to controlled internal development.

Both CPU checkpoints missed most independently answerable development cases. Keep the local runtime for integration and verification work. For broader answer generation, evaluate a stronger instruction model in a separately approved cloud experiment using synthetic evidence and the same verifier. The observed answers and attack outcomes are automated development measurements.


## Validation and handoff

The standard suites passed on Windows 11 and Linux x64 with Python 3.11. Each platform ran 273 non-database tests and all 338 tests with real PostgreSQL 17 and pgvector. Ten tests are new in the standard suites. The 90% unit and full coverage gates remained active. The recorded pre-final-format coverage was 90.02% unit and 92.26% full on Windows and 90.11% unit and 92.32% full on Linux. The designated genuine model check ran separately from the standard suite.

| Check | Command | Recorded outcome |
| --- | --- | --- |
| Dependencies, style, types | `python -m pip check`, `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src migrations scripts` | Passed during local platform validation. MyPy checked 101 files. |
| Unit gate | `python -m pytest -m "not database" --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 -q` | 273 passed and 65 deselected on each platform. |
| PostgreSQL gate | `python -m pytest --database --require-database --database-service --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs` | 338 passed on each platform. Tests used a disposable PostgreSQL service. |
| Existing migration chain | `python -m alembic history` | Head remains `0005_lexical_retrieval`. The generation evaluator applies the existing chain with `python -m alembic upgrade head` to disposable databases. |
| Native PDF, OCR and chunks | `python scripts/evaluate_native_pdfs.py --repeats 1 --output native.json`, `python scripts/evaluate_ocr.py --require-engine`, `python -m scripts.evaluate_chunks --repeats 1 --output chunks.json` | Native PDF, mandatory Tesseract OCR and chunking ran on each platform. |
| Genuine E5 and MiniLM checks | `python -m pytest tests/embedding_runtime.py -q` with `BANKINTEL_EMBEDDING_MODEL=e5`, and `python -m pytest tests/reranker_runtime.py -q` with each of `BANKINTEL_RERANKER=minilm-l6` and `minilm-l12` | Three dedicated tests for each model. The artifact root was set to the relevant local Task 302 or Task 305 directory. |
| E5 regression | `python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held --output e5.json` | The held evaluation ran on both platforms. |
| Genuine generation gates | `python -m pytest tests/generation_runtime.py -q`, with `BANKINTEL_GENERATION_ROOT` set to the verified bundle directory and `BANKINTEL_GENERATION_MODEL` set to each model key | Windows Qwen passed in 37.74 s and SmolLM2 in 41.35 s. Linux Qwen passed in 64.24 s and SmolLM2 in 91.23 s, with model artifacts staged on native Linux storage. |
| Standard application image | `docker build -t bankintel-ai:task306-app .` and `python scripts/validate_container.py --image bankintel-ai:task306-app --skip-build` | The 337,968,820-byte image runs as UID/GID 10001. API and worker smoke checks and a separate read-only, network-disabled OCR run passed locally. |
| Dependency audits | `python scripts/audit_dependencies.py constraints-linux-py311.txt`, same command with `--dev`, and `python -m pip_audit --no-deps -r constraints-embedding-py311.txt` | Windows and Linux runtime, development and embedding constraints each reported zero known vulnerabilities. The llama.cpp binaries are covered by release pin and integrity verification. |
| Workspace | `git diff --check`, `git check-ignore -v` for model and private artifact paths, and a read-only query against the development database revision | The Task 306 boundary adds no migration or stored answers. The development PostgreSQL volume was left mounted and the work remains uncommitted on `Rag`. |

The command `python -m scripts.evaluate_generation --model MODEL --root BUNDLE --embedding-root models/task302 --artifact-root SCRATCH --output RESULT` uses the independently authored development corpus. The isolated Linux run mounts the checkout and source bundles read-only, stages the weights in disposable native Linux storage, and uses a private PostgreSQL Unix-domain socket with `docker run --network none`. The Windows portability command adds `--limit 6 --no-grid`. See the [local runbook](../docs/runbooks/local-development.md) for deliberate provisioning and required validation.

The local regression corpus returned 14/14 native outcomes and page states, plus 9/9 original native table cells, on both platforms. OCR recognized 12/12 reference text pages and matched 36/36 source regions. It had 6 character edits over 979 reference characters and 1 word edit over 127 reference words. Each chunking strategy covered 14,585/14,585 evidence characters and 99/99 table cells. The E5 embedding holdout scored nDCG@10 0.93809 across 20 judged answerable queries on each platform.

Documentation verification passed 196 local link targets, 15 Mermaid diagrams and `actionlint`. Model bundles, private artifacts and local secrets matched existing Git exclusions. The development database reported revision `0005_lexical_retrieval` and the existing named persistent volume `bankintel_postgres_data`, created 2026-11-25 UTC.

The initial Linux launch could not execute from the mounted scratch directory. A later launch could execute but timed out with GGUF weights on the Windows-backed mount. Native Linux staging with checksum verification resolved those startup failures. An earlier full-run harness stopped after a worker exit. The final evaluator records generation failures and can reopen a worker between distinct cases. The Windows SmolLM2 sample and early Linux Qwen work overlapped briefly. The separately invoked Linux model gates also used the same host during part of the Qwen benchmark. Treat the observed CPU timings as host measurements under those conditions.

Hosted CI remains unverified for Task 306. The GitHub connector returned no pull-request-triggered workflow runs for the Task 305 head `f52972d`. The most recent visible branch runs belong to Tasks 302 and 303 and failed before jobs executed. The local runbook describes the required provisioned model gate and the unresolved hosted runner requirement. [Task 302 workflow](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46075703018) · [Task 303 workflow](https://github.com/WaleedMatrix/BankIntel-AI/actions/runs/46119946098)

### Fresh held retrieval regressions

The Windows run used disposable PostgreSQL with the frozen Task 304 and Task 305 development selections. Each ranking metric uses 20 judged answerable questions from the 22-question held corpus. Recall@10 was 1.000 for all rows.

| Configuration | nDCG@10 | MRR@10 |
| --- | ---: | ---: |
| PostgreSQL lexical field profile | 0.86081 | 0.81250 |
| E5 cosine | 0.93809 | 0.91667 |
| Equal RRF | 0.92619 | 0.90000 |
| Frozen weighted RRF | 0.91964 | 0.89167 |
| Frozen MiniLM L12 | 0.90773 | 0.87500 |

- `python -m scripts.evaluate_retrieval --split held --selected-profile english-field --model-root models/task302 --artifact-root SCRATCH --output retrieval-held.json`
- `python -m scripts.evaluate_hybrid --split held --selection TASK304_DEV_JSON --model-root models/task302 --artifact-root SCRATCH --output hybrid-held.json`
- `python -m scripts.evaluate_reranking --split held --selection TASK305_DEV_JSON --model-root models/task305 --embedding-root models/task302 --artifact-root SCRATCH --output rerank-held.json`

The Task 307 handoff consists of the typed result and source mappings, the reproducible synthetic evaluation and failure diagnostics, and the limits on supported statements. Host CI execution remains separate from local evidence.

## Change inventory

- Generation boundary under `src/bankintel/generation/` with contracts, artifact verification, runtime, context assembly, evidence matching, verification and orchestration. The retrieval reranker module exposes the shared authoritative verification-row adapter.
- Model manifest `configs/generation-models.json` and local tooling in `scripts/provision_generation.py`, `scripts/evaluate_generation.py` and `scripts/generation_fixtures.py`.
- Tests in `tests/unit/test_grounded_generation.py`, `tests/integration/test_generation_postgres.py` and `tests/generation_runtime.py`.
- Architecture and ADR updates, this report, README, roadmap, technical debt register and local runbook.

Task 306B preserves these measurements and follows up with per-case diagnostics, paired model experiments and a portable comparison. [Grounded generation diagnostics](generation-quality-diagnostics.md)
