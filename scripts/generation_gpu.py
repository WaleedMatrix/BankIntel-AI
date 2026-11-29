"""Approved GPU evaluation runtime. Asset provisioning is a separate operator action."""

import hashlib
import os
import platform
import secrets
import socket
import subprocess
import sys
import tarfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from bankintel.documents.identity import Contract, Sha256
from bankintel.embeddings.contracts import Repo, Revision
from bankintel.generation.artifacts import RuntimePin, unpack_runtime, verify_file
from bankintel.generation.contracts import (
    MAX_CONTEXT,
    GenerationError,
    GenerationIssue,
    ModelIdentity,
)
from bankintel.generation.runtime import LlamaLocal
from bankintel.retrieval.contracts import canonical_json

PIN = Path(__file__).resolve().parents[1] / "configs/generation-gpu-evaluation.json"
MIN_VRAM_MIB = 12_288


class Asset(Contract):
    filename: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]+$")]
    size: Annotated[int, Field(gt=0, le=4_000_000_000)]
    sha256: Sha256


class GpuPlan(Contract):
    format: Literal["task306b-qwen-gpu-v1"]
    repository: Repo
    revision: Revision
    license: Literal["Apache-2.0"]
    runtime_revision: Literal["b12831"]
    weights: tuple[Asset, Asset]
    server: Asset
    cuda: Asset


class EvaluationModelIdentity(ModelIdentity):
    artifact_bytes: Annotated[int, Field(gt=0, le=5_000_000_000)]


class EvaluationRuntimePin(RuntimePin):
    size: Annotated[int, Field(gt=0, le=300_000_000)]


def plan() -> GpuPlan:
    return GpuPlan.model_validate_json(PIN.read_bytes())


def check_gpu() -> dict[str, str | int]:
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise RuntimeError("GPU evaluation requires Linux x86_64")
    try:
        device = subprocess.run(
            [
                "/usr/bin/nvidia-smi",
                "-i",
                "0",
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader,nounits",
            ],
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            capture_output=False,
            stdout=subprocess.PIPE,
            text=True,
            timeout=10,
            check=True,
        )
        name, memory, driver = [value.strip() for value in device.stdout.strip().split(",")]
        memory_mib = int(memory)
        if memory_mib < MIN_VRAM_MIB:
            raise ValueError
    except (OSError, ValueError, subprocess.SubprocessError):
        raise RuntimeError("An approved NVIDIA device with at least 12 GiB is required") from None
    return {"device": name, "memory_mib": memory_mib, "driver": driver}


def gpu_process_memory_mib(pid: int) -> int:
    """Observe the native child's allocation on device 0 in the host PID namespace."""
    try:
        observed = subprocess.run(
            [
                "/usr/bin/nvidia-smi",
                "-i",
                "0",
                "--query-compute-apps=pid,used_gpu_memory",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        for line in observed.stdout.splitlines():
            process, memory = (part.strip() for part in line.split(","))
            if int(process) == pid and int(memory) > 0:
                return int(memory)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    raise RuntimeError("GPU placement could not be verified for the native child")


@contextmanager
def open_gpu(root: Path) -> Iterator[LlamaLocal]:
    check_gpu()
    pinned = plan()
    if sum(entry.size for entry in pinned.weights) > 5_000_000_000:
        raise GenerationError(GenerationIssue.INVALID_CONFIGURATION)
    weight_paths = []
    for asset in pinned.weights:
        path = verify_file(root, root / asset.filename, asset.size, asset.sha256)
        with path.open("rb") as data:
            if data.read(4) != b"GGUF":
                raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
        weight_paths.append(path)
    libraries = verify_file(root, root / pinned.cuda.filename, pinned.cuda.size, pinned.cuda.sha256)
    server = EvaluationRuntimePin(
        platform="linux", revision=pinned.runtime_revision, **pinned.server.model_dump()
    )
    identity = EvaluationModelIdentity(
        key="qwen-7b-gpu",
        repository=pinned.repository,
        revision=pinned.revision,
        artifact_bytes=sum(asset.size for asset in pinned.weights),
        artifact_sha256=hashlib.sha256(canonical_json(pinned)).hexdigest(),
        upstream_context=32_768,
    )
    with TemporaryDirectory(prefix="bankintel-evaluation-cuda-") as scratch:
        private = Path(scratch)
        exe = unpack_runtime(root, server, private / "server")
        try:
            with tarfile.open(libraries, "r:gz") as archive:
                archive.extractall(private / "cuda", filter="data")
        except (OSError, tarfile.TarError):
            raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY) from None
        library_dirs = sorted({str(path.parent) for path in (private / "cuda").rglob("*.so*")})
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        key = secrets.token_urlsafe(24)
        auth = private / "key"
        auth.write_text(key + "\n", encoding="ascii")
        env = {
            "HOME": scratch,
            "LC_ALL": "C.UTF-8",
            "CUDA_VISIBLE_DEVICES": "0",
            "LD_LIBRARY_PATH": os.pathsep.join((str(exe.parent), *library_dirs)),
        }
        try:
            proc = subprocess.Popen(
                [
                    str(exe),
                    "--model",
                    str(weight_paths[0]),
                    "--offline",
                    "--no-webui",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--api-key-file",
                    str(auth),
                    "--no-context-shift",
                    "--no-warmup",
                    "--ctx-size",
                    str(MAX_CONTEXT),
                    "--parallel",
                    "1",
                    "--threads",
                    "4",
                    "--threads-batch",
                    "4",
                    "--n-gpu-layers",
                    "29",
                ],
                env=env,
                cwd=exe.parent,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            raise GenerationError(GenerationIssue.RUNTIME_START) from None
        worker = LlamaLocal(identity, proc, port, key)
        try:
            worker.await_ready()
            yield worker
        finally:
            worker.close()
