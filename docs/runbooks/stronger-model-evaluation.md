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

## Task 306C paired comparison

The Task 306C experiment has two frozen retrieved-context bundles. Both contain the same 62 eligible Public synthetic cases in the same order. The baseline bundle preserves original packing. The requested-only bundle retains the same request scope and keeps records for requested fields. The Internal synthetic positive case remains local. The experiment manifest records exact case and context digests, configuration, reference, contract and verifier fingerprints before model inference. The manifest and local snapshots stay with the verifier. [Protocol](../../configs/generation-comparison.json) · [Comparison report](../../reports/stronger-model-comparison.md)

Use the existing frozen artifacts and verify their digests against the private `gpu-handoff-freeze.json` referenced in the comparison report. To reproduce the preparation in a new disposable environment, use the same model and embedding roots as above. Review the precise authority and bundle digests separately for each packing mode.

```bash
for PACKING in baseline requested-only; do
  python -m scripts.evaluate_generation_bundle prepare \
    --packing "$PACKING" --retrieved-only --model qwen \
    --model-root models/task306 --embedding-root models/task302 \
    --artifact-root "$SCRATCH" --snapshot "$PRIVATE/$PACKING-authority.json"
  python -m scripts.evaluate_generation_bundle review \
    --snapshot "$PRIVATE/$PACKING-authority.json"
done
```

For each packing mode, supply the two exact digests from that mode's local approval. The export command above writes the canonical bundle. After both local projections are approved, freeze the pair before inference.

```bash
python -m scripts.freeze_generation_comparison \
  --baseline "$PRIVATE/approved/baseline.json" \
  --requested-only "$PRIVATE/approved/requested-only.json" \
  --output "$PRIVATE/local/freeze.json"
```

External transfer requires an explicit approval tied to both bundle digests and the specific recipient environment. Local evaluation approval covers the local CPU only. Copy only the two approved bundles, the worker files and package listed above, the two generation model manifests and independent copies of the approved digests. Keep the CPU and GPU results in separate files. Use an isolated approved Linux x64 worker with host PID visibility for the native child and GPU process telemetry. The required NVIDIA tool lives at `/usr/bin/nvidia-smi`. The worker checks a positive process-specific allocation on GPU 0. It records the largest observed child allocation sampled at startup and after completions. Continuous monitoring is needed to capture a transient VRAM peak.

```bash
uname -m
nvidia-smi -i 0 --query-gpu=name,memory.total,memory.free,driver_version --format=csv
python -m pip check
for PACKING in baseline requested-only; do
  if [ "$PACKING" = baseline ]; then
    BUNDLE_SHA256="$APPROVED_BASELINE_SHA256"
  else
    BUNDLE_SHA256="$APPROVED_REQUESTED_SHA256"
  fi
  python -m scripts.run_generation_bundle \
    --bundle "$APPROVED/$PACKING.json" --approved-bundle-sha256 "$BUNDLE_SHA256" \
    --model qwen-7b-gpu --model-root "$PINNED_GPU_ROOT" \
    --output "$RETURNED/$PACKING-qwen7.json"
done
```

Return only the two draft envelopes and any separately approved resource observations. For each arm, import on the local verifier with the exact matching snapshot and both approval digests. The Task 306C importer checks packing-specific bundle identity, generation configuration fingerprint, full case order, individual context identity and the explicit model arm. It verifies every accepted claim locally.

```bash
python -m scripts.evaluate_generation_bundle verify \
  --snapshot "$PRIVATE/$PACKING-authority.json" \
  --approved-authority-sha256 "$APPROVED_AUTHORITY_SHA256" \
  --approved-bundle-sha256 "$APPROVED_BUNDLE_SHA256" \
  --expected-model qwen-7b-gpu \
  --drafts "$RETURNED/$PACKING-qwen7.json" \
  --output "$PRIVATE/$PACKING-qwen7-scores.json"
```

Join the verified case rows by case ID across A, B, C and D. Compare B with A and D with C for packing effects. Compare C with A and D with B for the measured capacity-and-environment effect. Inspect gains, regressions and cases that improve only under D. Apply the frozen safety and coverage rule before a model recommendation.
