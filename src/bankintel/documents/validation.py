import codecs
import hashlib
import json
import stat
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path, PureWindowsPath
from typing import Literal

from bankintel.documents.identity import Contract, DocumentVersionIdentity
from bankintel.documents.manifest import IngestionManifest, MediaType, SourceEntry

DEFAULT_MAX_BYTES = 20 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024
CHUNK_BYTES = 64 * 1024


class Issue(StrEnum):
    INVALID_MANIFEST = "invalid_manifest"
    UNKNOWN_SOURCE = "unknown_source"
    SOURCE_MISMATCH = "source_mismatch"
    UNSAFE_PATH = "unsafe_path"
    MISSING_FILE = "missing_file"
    UNREADABLE_FILE = "unreadable_file"
    UNSUPPORTED_MEDIA = "unsupported_media"
    MEDIA_MISMATCH = "media_mismatch"
    FILE_TOO_LARGE = "file_too_large"
    FINGERPRINT_MISMATCH = "fingerprint_mismatch"
    VERSION_CONFLICT = "version_conflict"
    INVALID_SUPERSESSION = "invalid_supersession"


class AcceptedInput(Contract):
    outcome: Literal["accepted", "duplicate"]
    manifest: IngestionManifest


class FailedInput(Contract):
    outcome: Literal["rejected", "quarantined"]
    issue: Issue


IngestionEvaluation = AcceptedInput | FailedInput

_QUARANTINE = {Issue.UNSUPPORTED_MEDIA, Issue.MEDIA_MISMATCH, Issue.FILE_TOO_LARGE}


def _fail(issue: Issue) -> FailedInput:
    return FailedInput(
        outcome="quarantined" if issue in _QUARANTINE else "rejected",
        issue=issue,
    )


def _unique_keys(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Repeated JSON field")
    return result


def _file_issue(manifest: IngestionManifest, root: Path, max_bytes: int) -> Issue | None:
    parts = manifest.relative_path.split("/")
    if any(
        not part
        or part.endswith((".", " "))
        or PureWindowsPath(part).is_reserved()
        or any(ord(char) < 32 or char in '\\:<>|"?*' for char in part)
        for part in parts
    ):
        return Issue.UNSAFE_PATH

    try:
        path = root.resolve(strict=True)
        for part in parts:
            path /= part
            info = path.lstat()
            if (
                stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                return Issue.UNSAFE_PATH
        if not stat.S_ISREG(info.st_mode):
            return Issue.UNREADABLE_FILE
        if info.st_size > max_bytes:
            return Issue.FILE_TOO_LARGE

        digest = hashlib.sha256()
        decoder = codecs.getincrementaldecoder("utf-8")()
        count = 0
        valid_media = True
        with path.open("rb") as stream:
            while chunk := stream.read(min(CHUNK_BYTES, max_bytes - count + 1)):
                count += len(chunk)
                if count > max_bytes:
                    return Issue.FILE_TOO_LARGE
                if manifest.media_type == MediaType.PDF and count == len(chunk):
                    valid_media = chunk.startswith(b"%PDF-")
                elif manifest.media_type == MediaType.TEXT:
                    if b"\x00" in chunk:
                        return Issue.MEDIA_MISMATCH
                    decoder.decode(chunk)
                digest.update(chunk)
        if manifest.media_type == MediaType.TEXT:
            decoder.decode(b"", final=True)
        if not count or not valid_media:
            return Issue.MEDIA_MISMATCH
        if digest.hexdigest() != manifest.content_sha256:
            return Issue.FINGERPRINT_MISMATCH
    except FileNotFoundError:
        return Issue.MISSING_FILE
    except UnicodeError:
        return Issue.MEDIA_MISMATCH
    except (OSError, RuntimeError, ValueError):
        return Issue.UNREADABLE_FILE
    return None


def _version_metadata(manifest: IngestionManifest) -> dict[str, object]:
    fields = manifest.model_dump(exclude={"relative_path", "provenance"})
    fields["provenance"] = manifest.provenance.model_dump(exclude={"retrieved_at"})
    return fields


def same_version_metadata(first: IngestionManifest, second: IngestionManifest) -> bool:
    return _version_metadata(first) == _version_metadata(second)


def evaluate_manifest(
    raw: bytes,
    corpus_root: Path,
    sources: Mapping[str, SourceEntry],
    accepted_versions: Mapping[DocumentVersionIdentity, IngestionManifest],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> IngestionEvaluation:
    """Evaluate local intake against trusted catalog and version snapshots."""
    if max_bytes < 1:
        raise ValueError("Document size limit must be positive")
    if len(raw) > MAX_MANIFEST_BYTES:
        return _fail(Issue.INVALID_MANIFEST)
    try:
        # Reject repeated keys before schema parsing so the JSON has one interpretation.
        json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
        manifest = IngestionManifest.model_validate_json(raw)
    except (ValueError, RecursionError):
        return _fail(Issue.INVALID_MANIFEST)

    source = sources.get(manifest.version.document.source_id)
    if source is None:
        return _fail(Issue.UNKNOWN_SOURCE)
    if not manifest.matches_source(source):
        return _fail(Issue.SOURCE_MISMATCH)
    if manifest.media_type not in {MediaType.PDF, MediaType.TEXT}:
        return _fail(Issue.UNSUPPORTED_MEDIA)

    issue = _file_issue(manifest, corpus_root, max_bytes)
    if issue is not None:
        return _fail(issue)

    existing = accepted_versions.get(manifest.version)
    if existing is not None:
        if not same_version_metadata(existing, manifest):
            return _fail(Issue.VERSION_CONFLICT)
        return AcceptedInput(outcome="duplicate", manifest=existing)

    document = manifest.version.document
    if manifest.supersedes is None:
        if any(version.document == document for version in accepted_versions):
            return _fail(Issue.INVALID_SUPERSESSION)
    else:
        predecessor = DocumentVersionIdentity(document=document, version_key=manifest.supersedes)
        if predecessor not in accepted_versions:
            return _fail(Issue.INVALID_SUPERSESSION)

    return AcceptedInput(outcome="accepted", manifest=manifest)
