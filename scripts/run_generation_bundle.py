"""Run approved fixed-context inference without a catalog, authority file or judgments."""

import argparse
import platform
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import monotonic, perf_counter

from bankintel.generation.artifacts import Registry
from bankintel.generation.contracts import GenerationConfig, GenerationError, GenerationIssue
from bankintel.generation.runtime import LlamaLocal, open_local
from bankintel.generation.verification import parse
from scripts.generation_exchange import (
    FACTORIAL,
    BoundCase,
    BoundDraftExport,
    Bundle,
    DraftExport,
    ReturnedCase,
    digest,
    load,
    write,
)
from scripts.generation_gpu import check_gpu, gpu_process_memory_mib, open_gpu
from scripts.generation_resources import _peak

CPU_MANIFEST = Path(__file__).resolve().parents[1] / "configs/generation-models.json"


@contextmanager
def worker(model: str, root: Path) -> Iterator[LlamaLocal]:
    if model == "qwen-7b-gpu":
        with open_gpu(root) as gpu:
            yield gpu
    else:
        pins = Registry.model_validate_json(CPU_MANIFEST.read_bytes())
        with open_local(pins.model(model), pins.runtime(), root) as cpu:
            yield cpu


def run(bundle: Bundle, model: str, root: Path, expected_digest: str) -> DraftExport:
    if digest(bundle) != expected_digest:
        raise ValueError("Inference requires the approved bundle digest")
    if bundle.configuration != GenerationConfig(input_tokens=768):
        raise ValueError("Unsupported portable comparison resource bounds")
    if bundle.format == FACTORIAL and model not in {"qwen", "qwen-7b-gpu"}:
        raise ValueError("Model is outside the frozen comparison")
    device: dict[str, str | int] = (
        check_gpu()
        if model == "qwen-7b-gpu"
        else {"device": platform.processor() or platform.machine()}
    )
    records: list[ReturnedCase] = []
    with ExitStack() as active:
        started = perf_counter()
        local = active.enter_context(worker(model, root))
        cold_ms = (perf_counter() - started) * 1000
        peaks: list[int] = []
        if model == "qwen-7b-gpu":
            device["cuda_runtime"] = "12.8"
            device["placement"] = "gpu-0-observed"
            device["peak_sampled_child_vram_mib"] = gpu_process_memory_mib(local.pid)
        for case in bundle.cases:
            if case.messages is None:
                records.append(ReturnedCase(id=case.id, mode=case.mode, skipped=True))
                continue
            if not local.alive:
                active.close()
                local = active.enter_context(worker(model, root))
                if model == "qwen-7b-gpu":
                    gpu_process_memory_mib(local.pid)
            count = 0
            completion = None
            raw = None
            failure = None
            started = perf_counter()
            try:
                deadline = monotonic() + bundle.configuration.timeout_seconds
                prompt = local.prepare(case.messages, 5)
                count = len(prompt.tokens)
                remaining = deadline - monotonic()
                if remaining < 0.05:
                    raise GenerationError(GenerationIssue.TIMEOUT)
                config = bundle.configuration.model_copy(update={"timeout_seconds": remaining})
                completion = local.complete(prompt, config)
                if completion.truncated:
                    raise GenerationError(GenerationIssue.OUTPUT_LIMIT)
                raw = completion.raw
                parse(raw)
            except GenerationError as error:
                failure = error.issue
                if bundle.format == FACTORIAL:
                    raw = None
            if local.alive and (peak := _peak(local.pid)) is not None:
                peaks.append(peak)
            if local.alive and model == "qwen-7b-gpu":
                device["peak_sampled_child_vram_mib"] = max(
                    int(device["peak_sampled_child_vram_mib"]), gpu_process_memory_mib(local.pid)
                )
            records.append(
                ReturnedCase(
                    id=case.id,
                    mode=case.mode,
                    raw=raw,
                    failure=failure,
                    input_tokens=count,
                    output_tokens=completion.output_tokens if completion else 0,
                    prompt_ms=completion.prompt_ms if completion else 0,
                    inference_ms=completion.inference_ms if completion else 0,
                    elapsed_ms=(perf_counter() - started) * 1000,
                )
            )
            print(f"{case.id} {failure or 'drafted'}", flush=True)
        legacy = DraftExport(
            bundle_sha256=expected_digest,
            model=local.model.key,
            model_revision=local.model.revision,
            artifact_sha256=local.model.artifact_sha256,
            runtime="b12831",
            template_sha256=local.template_sha256,
            cold_ms=cold_ms,
            peak_child_rss=max(peaks, default=None),
            device=device,
            rows=tuple(records),
        )
        if bundle.format != FACTORIAL:
            return legacy
        return BoundDraftExport(
            **legacy.model_dump(exclude={"format", "rows"}),
            configuration_sha256=digest(bundle.configuration),
            rows=tuple(
                BoundCase(
                    **row.model_dump(),
                    context_sha256=digest(case),
                    status="skipped" if row.skipped else "failed" if row.failure else "drafted",
                )
                for case, row in zip(bundle.cases, records, strict=True)
            ),
        )


def main() -> None:
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("--bundle", type=Path, required=True)
    command.add_argument("--approved-bundle-sha256", required=True)
    command.add_argument("--model", choices=("qwen", "smollm", "qwen-7b-gpu"), required=True)
    command.add_argument("--model-root", type=Path, required=True)
    command.add_argument("--output", type=Path, required=True)
    args = command.parse_args()
    bundle = load(args.bundle, Bundle)
    write(args.output, run(bundle, args.model, args.model_root, args.approved_bundle_sha256))


if __name__ == "__main__":
    main()
