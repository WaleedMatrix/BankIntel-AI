"""Private local storage for verified original document bytes."""

import hashlib
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from bankintel.documents.validation import DEFAULT_MAX_BYTES

_DIGEST = re.compile(r"[0-9a-f]{64}")
_SHARD = re.compile(r"[0-9a-f]{2}")


class ArtifactIssue(StrEnum):
    UNSAFE_PATH = "artifact_unsafe_path"
    NOT_FOUND = "artifact_not_found"
    SIZE_LIMIT = "artifact_size_limit"
    INTEGRITY = "artifact_integrity"
    IO = "artifact_io"


class ArtifactError(Exception):
    def __init__(self, issue: ArtifactIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


@dataclass(frozen=True)
class StoredArtifact:
    sha256: str
    size_bytes: int


def _stat(path: Path) -> os.stat_result:
    info = path.lstat()
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ArtifactError(ArtifactIssue.UNSAFE_PATH)
    return info


def _directory(path: Path) -> None:
    if not stat.S_ISDIR(_stat(path).st_mode):
        raise ArtifactError(ArtifactIssue.UNSAFE_PATH)


def _sync_directory(path: Path) -> None:
    if os.name == "posix":
        fd = os.open(
            path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        )
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class LocalArtifactStore:
    """Require a trusted, pre-created root on a filesystem with atomic hard links."""

    def __init__(self, root: Path, *, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        if not root.is_absolute() or ".." in root.parts:
            raise ArtifactError(ArtifactIssue.UNSAFE_PATH)
        if not 1 <= max_bytes <= DEFAULT_MAX_BYTES:
            raise ValueError("Invalid artifact size limit")
        self._root = root
        self._max_bytes = max_bytes

    def _check_root(self) -> None:
        for directory in (*reversed(self._root.parents), self._root):
            _directory(directory)

    def check_ready(self) -> None:
        try:
            self._check_root()
        except OSError:
            raise ArtifactError(ArtifactIssue.IO) from None

    def _object(self, digest: str, *, create_shard: bool = False) -> Path:
        if not _DIGEST.fullmatch(digest):
            raise ArtifactError(ArtifactIssue.UNSAFE_PATH)
        self._check_root()
        shard = self._root / digest[:2]
        if create_shard:
            try:
                shard.mkdir(mode=0o700)
            except FileExistsError:
                pass
        _directory(shard)
        return shard / digest

    def _verify(self, digest: str, content: bytes) -> None:
        if not 1 <= len(content) <= self._max_bytes:
            raise ArtifactError(ArtifactIssue.SIZE_LIMIT)
        if hashlib.sha256(content).hexdigest() != digest:
            raise ArtifactError(ArtifactIssue.INTEGRITY)

    def read(self, digest: str) -> bytes:
        try:
            path = self._object(digest)
            info = _stat(path)
            if not stat.S_ISREG(info.st_mode):
                raise ArtifactError(ArtifactIssue.UNSAFE_PATH)
            if info.st_size > self._max_bytes:
                raise ArtifactError(ArtifactIssue.SIZE_LIMIT)
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            with os.fdopen(os.open(path, flags), "rb") as stream:
                content = stream.read(self._max_bytes + 1)
            self._verify(digest, content)
            return content
        except FileNotFoundError:
            raise ArtifactError(ArtifactIssue.NOT_FOUND) from None
        except OSError:
            raise ArtifactError(ArtifactIssue.IO) from None

    def publish(self, digest: str, content: bytes) -> StoredArtifact:
        if not _DIGEST.fullmatch(digest):
            raise ArtifactError(ArtifactIssue.UNSAFE_PATH)
        self._verify(digest, content)
        try:
            path = self._object(digest, create_shard=True)
            temporary: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=path.parent, prefix=".incoming-", delete=False
                ) as stream:
                    temporary = Path(stream.name)
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    self.read(digest)
                _sync_directory(path.parent)
                _sync_directory(self._root)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        except OSError:
            raise ArtifactError(ArtifactIssue.IO) from None
        return StoredArtifact(digest, len(content))

    def published_keys(self) -> tuple[str, ...]:
        """Report canonical object names only. Never remove or follow filesystem entries."""
        keys = []
        try:
            self._check_root()
            for shard in self._root.iterdir():
                if not _SHARD.fullmatch(shard.name):
                    continue
                _directory(shard)
                for entry in shard.iterdir():
                    if entry.name[:2] == shard.name and _DIGEST.fullmatch(entry.name):
                        if not stat.S_ISREG(_stat(entry).st_mode):
                            raise ArtifactError(ArtifactIssue.UNSAFE_PATH)
                        keys.append(entry.name)
        except OSError:
            raise ArtifactError(ArtifactIssue.IO) from None
        return tuple(sorted(keys))
