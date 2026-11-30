"""Stream verification for task-specific GGUF and CPU runtime pins."""

import hashlib
import platform
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from bankintel.documents.identity import Contract, Sha256

from .contracts import GenerationError, GenerationIssue, ModelIdentity


class ModelPin(ModelIdentity):
    filename: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]+\.gguf$")]

    @property
    def identity(self) -> ModelIdentity:
        return ModelIdentity.model_validate(self.model_dump(exclude={"filename"}))

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repository}/resolve/{self.revision}/{self.filename}"

    def path(self, root: Path) -> Path:
        return root / self.key / self.revision / self.filename


class RuntimePin(Contract):
    platform: Literal["win32", "linux"]
    revision: Annotated[str, StringConstraints(pattern=r"^b\d{4,6}$")]
    filename: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9.-]+(?:\.zip|\.tar\.gz)$")]
    sha256: Sha256
    size: Annotated[int, Field(gt=0, le=50_000_000)]

    @property
    def url(self) -> str:
        return f"https://github.com/ggml-org/llama.cpp/releases/download/{self.revision}/{self.filename}"


class Registry(Contract):
    models: tuple[ModelPin, ...]
    runtimes: tuple[RuntimePin, ...]

    def model(self, key: str) -> ModelPin:
        choices = [entry for entry in self.models if entry.key == key]
        if len(choices) != 1:
            raise GenerationError(GenerationIssue.INVALID_CONFIGURATION)
        return choices[0]

    def runtime(self) -> RuntimePin:
        choices = [entry for entry in self.runtimes if entry.platform == sys.platform]
        if len(choices) != 1 or platform.machine().lower() not in {"x86_64", "amd64"}:
            raise GenerationError(GenerationIssue.INVALID_CONFIGURATION)
        return choices[0]


def verify_file(root: Path, path: Path, size: int, sha256: str) -> Path:
    try:
        if not path.is_file():
            raise GenerationError(GenerationIssue.ARTIFACT_MISSING)
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
        with path.open("rb") as source:
            if (
                path.stat().st_size != size
                or hashlib.file_digest(source, "sha256").hexdigest() != sha256
            ):
                raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
    except OSError:
        raise GenerationError(GenerationIssue.ARTIFACT_MISSING) from None
    return path.resolve()


def model_path(root: Path, pin: ModelPin) -> Path:
    path = verify_file(root, pin.path(root), pin.artifact_bytes, pin.artifact_sha256)
    with path.open("rb") as data:
        if data.read(4) != b"GGUF":
            raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
    return path


def unpack_runtime(root: Path, pin: RuntimePin, target: Path) -> Path:
    bundle = verify_file(root, root / pin.filename, pin.size, pin.sha256)
    try:
        if pin.platform == "win32":
            with zipfile.ZipFile(bundle) as archive:
                if any(
                    not (target / entry.filename).resolve().is_relative_to(target.resolve())
                    for entry in archive.infolist()
                ):
                    raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
                archive.extractall(target)
            name = "llama-server.exe"
        else:
            with tarfile.open(bundle, "r:gz") as archive_tar:
                archive_tar.extractall(target, filter="data")
            name = "llama-server"
        matches = tuple(target.rglob(name))
        if len(matches) != 1 or not matches[0].is_file() or matches[0].is_symlink():
            raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
        return matches[0].resolve()
    except (OSError, tarfile.TarError, zipfile.BadZipFile):
        raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY) from None
