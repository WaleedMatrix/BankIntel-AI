"""Provision pinned artifacts explicitly and verify local bytes before any runtime load."""

import hashlib
import os
import tempfile
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, Protocol
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bankintel.documents.identity import Contract
from bankintel.embeddings.contracts import Artifact, EmbeddingError, EmbeddingIssue, ModelSpec


class ArtifactBundle(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def repository(self) -> str: ...

    @property
    def revision(self) -> str: ...

    @property
    def artifacts(self) -> tuple[Artifact, ...]: ...


class ModelRegistry(Contract):
    models: tuple[ModelSpec, ...]

    def resolve(self, key: str) -> ModelSpec:
        matches = [model for model in self.models if model.key == key]
        if len(matches) != 1:
            raise EmbeddingError(EmbeddingIssue.MODEL_NOT_REGISTERED)
        return matches[0]


def bundle_directory(root: Path, model: ArtifactBundle) -> Path:
    return root / model.key / model.revision


def _verified(data: bytes, artifact: Artifact) -> bytes:
    if len(data) != artifact.size or hashlib.sha256(data).hexdigest() != artifact.sha256:
        raise EmbeddingError(EmbeddingIssue.ARTIFACT_INTEGRITY)
    return data


def read_artifact(root: Path, model: ArtifactBundle, artifact: Artifact) -> bytes:
    directory = bundle_directory(root, model)
    path = directory / artifact.path
    try:
        # Match before reading, then verify exactly the bytes passed into the runtime.
        if not path.is_file():
            raise EmbeddingError(EmbeddingIssue.ARTIFACT_MISSING)
        if (
            not directory.resolve().is_relative_to(root.resolve())
            or not path.resolve().is_relative_to(directory.resolve())
            or path.is_symlink()
        ):
            raise EmbeddingError(EmbeddingIssue.ARTIFACT_INTEGRITY)
        with path.open("rb") as source:
            return _verified(source.read(artifact.size + 1), artifact)
    except OSError:
        raise EmbeddingError(EmbeddingIssue.ARTIFACT_MISSING) from None


def _download_url(url: str) -> bool:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return (
        parsed.scheme == "https"
        and parsed.username is None
        and parsed.password is None
        and (host == "huggingface.co" or host.endswith((".huggingface.co", ".hf.co")))
    )


class _OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(
        self,
        request: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        if not _download_url(newurl):
            raise EmbeddingError(EmbeddingIssue.ARTIFACT_INTEGRITY)
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def provision(root: Path, model: ArtifactBundle) -> None:
    """Download only configured, byte-bounded artifacts. Called by the operator CLI."""
    opener = build_opener(_OfficialRedirects())
    directory = bundle_directory(root, model)
    for artifact in model.artifacts:
        path = directory / artifact.path
        if path.exists():
            read_artifact(root, model, artifact)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.parent.resolve().is_relative_to(root.resolve()):
            raise EmbeddingError(EmbeddingIssue.ARTIFACT_INTEGRITY)
        url = (
            f"https://huggingface.co/{model.repository}/resolve/"
            f"{model.revision}/{artifact.path}?download=true"
        )
        with opener.open(
            Request(url, headers={"User-Agent": "BankIntel-model-provision"}), timeout=90
        ) as response:
            data = _verified(response.read(artifact.size + 1), artifact)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as staged:
            staged.write(data)
            pending = Path(staged.name)
        try:
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)
