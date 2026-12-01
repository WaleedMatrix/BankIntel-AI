"""Serial, operator-approved HTTPS intake into the existing private byte store."""

import hashlib
import os
from datetime import UTC, date, datetime
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic
from typing import IO
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import is_zipfile

from pydantic import AwareDatetime, HttpUrl, PositiveInt

from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.identity import Contract, DocumentVersionIdentity, Sha256
from bankintel.documents.manifest import Label
from bankintel.documents.validation import DEFAULT_MAX_BYTES

from .public_inventory import AcquisitionApproval, Candidate, Format, origin

_MIME = {
    Format.PDF: {"application/pdf", "application/octet-stream"},
    Format.CSV: {"text/csv", "application/csv", "application/octet-stream"},
    Format.XLSX: {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",
    },
}


class Receipt(Contract):
    version: DocumentVersionIdentity
    request_url: HttpUrl
    final_url: HttpUrl
    content_sha256: Sha256
    size_bytes: PositiveInt
    retrieved_at: AwareDatetime
    media_type: Label
    approval_ref: Label

    @property
    def storage_ref(self) -> str:
        return f"{self.content_sha256[:2]}/{self.content_sha256}"


class SameOriginRedirect(HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 1

    def __init__(self, approved: HttpUrl) -> None:
        super().__init__()
        self.approved_origin = origin(approved)

    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> Request | None:
        if origin(HttpUrl(newurl)) != self.approved_origin:
            raise ValueError("redirect_origin_rejected")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def verify_format(data: bytes, fmt: Format, media_type: str) -> None:
    if media_type not in _MIME.get(fmt, ()):
        raise ValueError("unexpected_artifact_media_type")
    valid = False
    if fmt is Format.PDF:
        valid = data.startswith(b"%PDF-") and b"%%EOF" in data[-4096:]
    elif fmt is Format.XLSX:
        valid = data.startswith(b"PK\x03\x04") and is_zipfile(BytesIO(data))
    elif fmt is Format.CSV:
        try:
            body = data.decode("utf-8-sig")
        except UnicodeError:
            raise ValueError("invalid_artifact_format") from None
        valid = bool(body.strip()) and "," in body and "\x00" not in body
        valid = valid and not body.lstrip().startswith("<")
    if not valid:
        raise ValueError("invalid_artifact_format")


def _fetch(url: HttpUrl, fmt: Format) -> tuple[bytes, HttpUrl, str]:
    opener = build_opener(SameOriginRedirect(url))
    before = monotonic()
    request = Request(
        str(url), headers={"Accept-Encoding": "identity", "User-Agent": "BankIntel/401B"}
    )
    try:
        with opener.open(request, timeout=10) as response:
            final = HttpUrl(response.geturl())
            if origin(final) != origin(url) or response.status != 200:
                raise ValueError("unexpected_artifact_response")
            if response.headers.get("Content-Encoding", "identity") != "identity":
                raise ValueError("unexpected_artifact_encoding")
            length = response.headers.get("Content-Length")
            if length is not None and not 1 <= int(length) <= DEFAULT_MAX_BYTES:
                raise ValueError("artifact_size_limit")
            chunks = bytearray()
            while True:
                if monotonic() - before > 40:
                    raise ValueError("artifact_time_limit")
                chunk = response.read1(min(65536, DEFAULT_MAX_BYTES + 1 - len(chunks)))
                if not chunk:
                    break
                chunks.extend(chunk)
                if len(chunks) > DEFAULT_MAX_BYTES:
                    raise ValueError("artifact_size_limit")
            if length is not None and len(chunks) != int(length):
                raise ValueError("artifact_length_mismatch")
            media_type = response.headers.get_content_type()
    except HTTPError as error:
        raise ValueError(f"artifact_http_{error.code}") from None
    except (OSError, URLError):
        raise ValueError("artifact_transport_failure") from None
    data = bytes(chunks)
    verify_format(data, fmt, media_type)
    return data, final, media_type


def acquire(candidate: Candidate, approval: AcquisitionApproval, root: Path) -> Receipt:
    now = datetime.now(UTC)
    approval.verify(candidate, now.date())
    store = LocalArtifactStore(root)
    store.check_ready()
    path = root / f"receipt-{candidate.version.version_id}.json"
    if path.exists():
        return replay(candidate, approval, root, now.date())
    data, final, media_type = _fetch(approval.artifact_url, candidate.format)
    digest = hashlib.sha256(data).hexdigest()
    if approval.expected_sha256 is not None and approval.expected_sha256 != digest:
        raise ValueError("artifact_fingerprint_mismatch")
    assert approval.local_use.decision_ref is not None
    receipt = Receipt(
        version=candidate.version,
        request_url=approval.artifact_url,
        final_url=final,
        content_sha256=digest,
        size_bytes=len(data),
        retrieved_at=now,
        media_type=media_type,
        approval_ref=approval.local_use.decision_ref,
    )
    return _publish(candidate, approval, root, store, receipt, data, now.date())


def _publish(
    candidate: Candidate,
    approval: AcquisitionApproval,
    root: Path,
    store: LocalArtifactStore,
    receipt: Receipt,
    data: bytes,
    today: date,
) -> Receipt:
    path = root / f"receipt-{candidate.version.version_id}.json"
    digest = receipt.content_sha256
    if path.exists():
        prior = replay(candidate, approval, root, today)
        if prior.content_sha256 != digest:
            raise ValueError("conflicting_capture_identity")
        return prior
    store.publish(digest, data)
    with NamedTemporaryFile(dir=root, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(receipt.model_dump_json().encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
            file.close()
            try:
                os.link(temporary, path)
            except FileExistsError:
                prior = replay(candidate, approval, root, today)
                if prior.content_sha256 != digest:
                    raise ValueError("conflicting_capture_identity") from None
                return prior
        finally:
            temporary.unlink(missing_ok=True)
    return receipt


def replay(candidate: Candidate, approval: AcquisitionApproval, root: Path, today: date) -> Receipt:
    approval.verify(candidate, today)
    store = LocalArtifactStore(root)
    store.check_ready()
    path = root / f"receipt-{candidate.version.version_id}.json"
    with path.open("rb") as stream:
        receipt = Receipt.model_validate_json(stream.read(16_385))
    _verify_receipt(candidate, approval, receipt)
    data = store.read(receipt.content_sha256)
    if len(data) != receipt.size_bytes:
        raise ValueError("artifact_length_mismatch")
    verify_format(data, candidate.format, receipt.media_type)
    return receipt


def _verify_receipt(candidate: Candidate, approval: AcquisitionApproval, receipt: Receipt) -> None:
    if (
        receipt.version != candidate.version
        or receipt.request_url != approval.artifact_url
        or receipt.approval_ref != approval.local_use.decision_ref
        or origin(receipt.final_url) != origin(approval.artifact_url)
        or approval.expected_sha256 not in (None, receipt.content_sha256)
    ):
        raise ValueError("conflicting_capture_identity")


def import_local(
    candidate: Candidate,
    approval: AcquisitionApproval,
    root: Path,
    original: Path,
    receipt: Receipt,
) -> Receipt:
    """Admit a trusted operator's official download using its independently pinned digest."""
    now = datetime.now(UTC)
    approval.verify(candidate, now.date())
    if approval.expected_sha256 is None:
        raise ValueError("local_import_requires_pinned_digest")
    _verify_receipt(candidate, approval, receipt)
    if receipt.retrieved_at > now:
        raise ValueError("invalid_capture_timestamp")
    if not original.is_file() or original.is_symlink():
        raise ValueError("invalid_local_original")
    with original.open("rb") as file:
        data = file.read(DEFAULT_MAX_BYTES + 1)
    if not 1 <= len(data) <= DEFAULT_MAX_BYTES:
        raise ValueError("artifact_size_limit")
    if len(data) != receipt.size_bytes:
        raise ValueError("artifact_length_mismatch")
    if hashlib.sha256(data).hexdigest() != receipt.content_sha256:
        raise ValueError("artifact_fingerprint_mismatch")
    verify_format(data, candidate.format, receipt.media_type)
    store = LocalArtifactStore(root)
    return _publish(candidate, approval, root, store, receipt, data, now.date())
