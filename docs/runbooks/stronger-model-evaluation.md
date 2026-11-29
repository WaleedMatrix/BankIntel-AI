# Stronger-model evaluation

Use the same development questions, frozen evidence and verifier for each model. Compare retrieved and oracle contexts separately. Keep the candidate evidence and prompt constant within a model comparison. Change packing policy or output cap in separate runs. Record every model, archive and tokenizer digest, input and output limits, timings, timeouts, raw draft accuracy, citation validity and correctness, accepted coverage, numeric accuracy, unsupported accepts, abstention and disclosure counts. Compare CPU and GPU latency as observations of the complete environment.

## Prepare and approve locally

Use Python 3.11 and the existing development and embedding constraints. Set `BANKINTEL_ENVIRONMENT=test`. Use a disposable PostgreSQL 17 instance with pgvector and `bankintel.disposable=on`, then apply the existing chain with `python -m alembic upgrade head`. Point configuration only at this instance. Start from the verified local Task 302 E5 and Task 306 Qwen bundles. Use protected private paths excluded from Git.

```bash
python -m scripts.evaluate_generation_bundle prepare \
  --model-root models/task306 --embedding-root models/task302 \
  --artifact-root artifacts/306b-disposable --snapshot artifacts/306b-authority.json
python -m scripts.evaluate_generation_bundle review --snapshot artifacts/306b-authority.json
```

The prepare command supports repeated `--case` for a smoke subset. Inspect the private snapshot and proposed case list. Record who authorized the exact two digests, evaluation destination, purpose and retention period. Use that recorded approval to supply both digests explicitly. The current projector admits only the pinned Public synthetic corpus, including its known provenance, original content and versions. File labels or Public classification alone confer no egress permission.

```bash
python -m scripts.evaluate_generation_bundle export \
  --snapshot artifacts/306b-authority.json \
  --approved-authority-sha256 "$AUTHORITY_SHA256" --approved-bundle-sha256 "$BUNDLE_SHA256" \
  --output artifacts/306b-approved-bundle.json
```

Transfer the approved inference bundle only after destination-specific approval. Keep the snapshot, judgments, database and database configuration local. Preserve the recorded bundle digest independently of the transferred file.

Package the application wheel separately. The inference worker uses only that installed package, `scripts/run_generation_bundle.py`, `scripts/generation_exchange.py`, `scripts/generation_gpu.py`, `scripts/generation_resources.py` and the two generation model manifests under `configs/`. Preserve that directory layout next to the worker's current directory. The local preparation and scoring scripts, evidence fixtures, reference judgments and authority snapshot stay in the controlled environment. Provision the runtime and weights separately from the case bundle.

Use a private wheelhouse populated under the approved dependency policy and transfer the existing Linux constraints with the worker files. The following install uses the already staged wheels.

```bash
python -m pip install --no-index --find-links /private/wheelhouse \
  -c constraints-linux-py311.txt /private/wheelhouse/bankintel_ai-0.1.0-py3-none-any.whl
```

## Run on the separately approved machine

The first larger candidate is the official Qwen2.5-7B-Instruct Q4_K_M GGUF at `bb5d59e06d9551d752d08b292a50eb208b07ab1f` under Apache-2.0. It uses two shards totaling 4,683,073,632 bytes. Preserve upstream license and attribution. The dedicated manifest also pins the llama.cpp b12831 Linux x64 CUDA 12.8 server archive and its matching CUDA runtime archive. Operator-provisioned files must retain their exact names. The harness verifies byte lengths, SHA-256 digests and GGUF headers before loading. [Artifact and runtime manifest](../../configs/generation-gpu-evaluation.json) · [Official checkpoint](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/tree/bb5d59e06d9551d752d08b292a50eb208b07ab1f) · [CPU and CUDA release](https://github.com/ggml-org/llama.cpp/releases/tag/b12831)

Use an existing approved Linux x64 NVIDIA environment with at least 12 GiB VRAM, a CUDA 12.8 compatible driver, a Python 3.11 patch release with tar extraction filters, and at least 12 GB free for provisioned files and scratch. Use the project constraints for Python dependencies. Acquire only the enumerated files after operator approval using the immutable model repository revision and release tag above. Install dependencies and stage artifacts before isolating the inference environment. The runner detects GPU 0 with `nvidia-smi`, uses one process and one inference slot, four CPU threads, a 4,096-token context, a 768-token input budget and a 96-token output budget. It uses the matching embedded template and actual tokenizer. Temperature is zero, the seed is 42 and the per-case completion timeout is 45 seconds. Configure the host to deny external networking and allow private loopback.

Place the four files at the root supplied by `--model-root`. Fetch the two GGUF files from the pinned Hugging Face revision's `resolve` paths and the two tarballs from the pinned GitHub release's download paths. Compare each file to the manifest before use. The GPU output identifies the canonical pinned manifest by SHA-256 and includes the runtime revision and observed embedded template digest.

```bash
python -m pip check
python -m scripts.run_generation_bundle \
  --bundle 306b-approved-bundle.json --approved-bundle-sha256 "$BUNDLE_SHA256" \
  --model qwen-7b-gpu --model-root /private/verified/generation-gpu \
  --output 306b-qwen7-drafts.json
```

For the CPU control, use `--model qwen --model-root models/task306` with the same bundle. Run each model separately. Record GPU peak separately from host RSS with a device memory monitor on the approved dedicated device, for example `nvidia-smi --query-gpu=timestamp,memory.used --format=csv --loop-ms=500`. Keep the sample log under approved retention. The program closes its native child and scratch directory on exit. Preserve only the approved bundle, drafts, digest manifest and approved metrics for the retention period. The GPU command provisions no resources and remains unexecuted in this task. [NVIDIA CUDA 12.8 requirements](https://docs.nvidia.com/cuda/archive/12.8.1/cuda-toolkit-release-notes/index.html)

## Verify returned drafts locally

```bash
python -m scripts.evaluate_generation_bundle verify \
  --snapshot artifacts/306b-authority.json \
  --approved-authority-sha256 "$AUTHORITY_SHA256" --approved-bundle-sha256 "$BUNDLE_SHA256" \
  --drafts artifacts/306b-qwen7-drafts.json --output artifacts/306b-qwen7-scores.json
```

Treat returned drafts as untrusted. The verifier reconstructs source anchors from the exact local synthetic authority and independently checks every draft. Compare mode-specific denominators and record timeouts and omissions as outcomes. A new model, prompt, context or snapshot requires a new recorded configuration. Keep the future final evaluation set outside this development procedure.
