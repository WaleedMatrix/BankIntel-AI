"""Mock HTTP transport only, preserving approval, size, digest and store checks."""

import hashlib
from datetime import UTC, date, datetime, timedelta
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

import pytest
from pydantic import HttpUrl, ValidationError

from bankintel.banking import public_acquisition as acquisition
from bankintel.banking.public_inventory import Format, Inventory, Relationship
from bankintel.documents.identity import DocumentVersionIdentity
from bankintel.documents.manifest import RightsReview, RightsStatus, SourceEntry, SourceKind
from tests.unit.test_public_banking_tables import authorized, workbook


def test_registry_relationship_and_unknown_effective_date() -> None:
    label, _ = authorized()
    old = label.model_copy(
        update={
            "version": DocumentVersionIdentity(
                document=label.version.document,
                version_key="legacy",
            )
        }
    )
    source = SourceEntry(
        source_id="publisher",
        kind=SourceKind.PUBLIC,
        institution="Fictional",
        public_origin=HttpUrl("https://issuer.example"),
    )
    reference = HttpUrl("https://issuer.example/amendment")
    review = Relationship(
        source=label.version,
        target=old.version,
        kind="amends_provision",
        evidence_url=reference,
        reference="Original source section",
    )
    data = {
        "sources": (source,),
        "candidates": (label, old),
        "relationships": (review,),
        "reviewed_on": date(2026, 11, 30),
    }
    inventory = Inventory.model_validate(data)
    assert Inventory.model_validate_json(inventory.model_dump_json()) == inventory
    assert label.effective.value is None
    with pytest.raises(ValidationError, match="invalid_regulatory_relationship"):
        Relationship(
            source=label.version, target=old.version, kind="supersedes_document", reference="none"
        )
    for changes, error in (
        ({"candidates": (label, label)}, "duplicate_inventory_identity"),
        ({"sources": ()}, "invalid_inventory_source"),
        ({"candidates": (label,)}, "unknown_relationship_endpoint"),
        (
            {
                "candidates": (
                    label.model_copy(update={"artifact_url": HttpUrl("https://else.example")}),
                    old,
                )
            },
            "artifact_origin_mismatch",
        ),
    ):
        with pytest.raises(ValidationError, match=error):
            Inventory.model_validate({**data, **changes})


def test_unapproved_url_and_expiry_fail_before_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate, approval = authorized()

    def unexpected(*args: object) -> None:
        pytest.fail("Acquisition before approval")

    monkeypatch.setattr(acquisition, "_fetch", unexpected)
    for changes in (
        {"local_use": RightsReview(status=RightsStatus.UNREVIEWED)},
        {"artifact_url": HttpUrl("https://issuer.example/unrelated.csv")},
        {"retain_until": date(2000, 1, 1)},
    ):
        with pytest.raises(ValueError, match="acquisition_not_approved"):
            acquisition.acquire(candidate, approval.model_copy(update=changes), tmp_path)


def test_redirect_bound_to_origin() -> None:
    handler = acquisition.SameOriginRedirect(HttpUrl("https://issuer.example"))
    original = Request("https://issuer.example/before")
    for url, code in (
        ("https://other.example/after", "redirect_origin_rejected"),
        ("http://issuer.example/after", "invalid_official_url"),
        ("https://name@issuer.example/after", "invalid_official_url"),
        ("https://issuer.example:444/after", "invalid_official_url"),
    ):
        with pytest.raises(ValueError, match=code):
            handler.redirect_request(original, BytesIO(), 302, "", HTTPMessage(), url)
    target = handler.redirect_request(
        original, BytesIO(), 302, "", HTTPMessage(), "https://issuer.example/after"
    )
    assert target is not None and target.full_url == "https://issuer.example/after"
    assert handler.max_redirections == 3


class Response(BytesIO):
    def __init__(self, data: bytes, headers: dict[str, str], status: int = 200) -> None:
        super().__init__(data)
        self.headers = HTTPMessage()
        for name, value in headers.items():
            self.headers[name] = value
        self.status = status

    def geturl(self) -> str:
        return "https://issuer.example/after.csv"


class Opener:
    def __init__(self, response: Response | None) -> None:
        self.response = response

    def open(self, _: Request, timeout: int) -> Response:
        assert timeout == 10
        if self.response is None:
            raise URLError("network")
        return self.response


def test_fetch_preserves_bytes_and_response_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = b"item,amount\nalpha,0\n"
    url = HttpUrl("https://issuer.example/data.csv")
    monkeypatch.setattr(
        acquisition,
        "build_opener",
        lambda _: Opener(
            Response(
                raw,
                {
                    "Content-Type": "text/csv",
                    "Content-Length": str(len(raw)),
                },
            )
        ),
    )
    assert acquisition._fetch(url, Format.CSV) == (
        raw,
        HttpUrl("https://issuer.example/after.csv"),
        "text/csv",
    )


@pytest.mark.parametrize(
    ("headers", "status", "expected"),
    [
        ({"Content-Encoding": "gzip"}, 200, "unexpected_artifact_encoding"),
        ({"Content-Length": "0"}, 200, "artifact_size_limit"),
        ({"Content-Length": "100"}, 200, "artifact_length_mismatch"),
        ({"Content-Type": "text/html"}, 200, "unexpected_artifact_media_type"),
        ({}, 206, "unexpected_artifact_response"),
        ({}, 0, "artifact_transport_failure"),
    ],
)
def test_fetch_rejects_incompatible_http(
    headers: dict[str, str], status: int, expected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = Response(b"a,b", headers, status) if status else None
    monkeypatch.setattr(acquisition, "build_opener", lambda _: Opener(response))
    with pytest.raises(ValueError, match=expected):
        acquisition._fetch(HttpUrl("https://issuer.example/data.csv"), Format.CSV)


@pytest.mark.parametrize(
    ("raw", "fmt", "mime"),
    [
        (b"<html>x", Format.CSV, "text/csv"),
        (b"\xff", Format.CSV, "text/csv"),
        (b"PK\x03\x04invalid", Format.XLSX, "application/octet-stream"),
        (b"%PDF-no-trailer", Format.PDF, "application/pdf"),
    ],
)
def test_reject_mislabeled_bytes(raw: bytes, fmt: Format, mime: str) -> None:
    with pytest.raises(ValueError, match="invalid_artifact_format"):
        acquisition.verify_format(raw, fmt, mime)


def test_source_formats_and_fingerprint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    acquisition.verify_format(b"%PDF-1.7\n%%EOF", Format.PDF, "application/pdf")
    acquisition.verify_format(workbook(""), Format.XLSX, "application/octet-stream")
    candidate, approval = authorized()
    monkeypatch.setattr(acquisition, "_fetch", lambda url, fmt: (b"a,b", url, "text/csv"))
    with pytest.raises(ValueError, match="artifact_fingerprint_mismatch"):
        acquisition.acquire(
            candidate, approval.model_copy(update={"expected_sha256": "0" * 64}), tmp_path
        )


@pytest.mark.parametrize("status", [401, 403, 404])
def test_fetch_reports_http_status_without_retry(
    status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Denied:
        def open(self, request: Request, timeout: int) -> Response:
            raise HTTPError(request.full_url, status, "not available", HTTPMessage(), None)

    monkeypatch.setattr(acquisition, "build_opener", lambda _: Denied())
    with pytest.raises(ValueError, match=f"^artifact_http_{status}$"):
        acquisition._fetch(HttpUrl("https://issuer.example/source.csv"), Format.CSV)


def test_import_local_checks_official_receipt_and_replays(tmp_path: Path) -> None:
    candidate, approval = authorized()
    data = b"series,value\nexample,100\n"
    source = tmp_path / "source.csv"
    source.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    pinned = approval.model_copy(update={"expected_sha256": digest})
    receipt = acquisition.Receipt(
        version=candidate.version,
        request_url=approval.artifact_url,
        final_url=approval.artifact_url,
        content_sha256=digest,
        size_bytes=len(data),
        retrieved_at=datetime.now(UTC),
        media_type="text/csv",
        approval_ref="synthetic-test-use",
    )
    assert acquisition.import_local(candidate, pinned, tmp_path, source, receipt) == receipt
    assert acquisition.import_local(candidate, pinned, tmp_path, source, receipt) == receipt
    assert acquisition.replay(candidate, pinned, tmp_path, datetime.now(UTC).date()) == receipt

    for changed, error in (
        (
            receipt.model_copy(update={"final_url": HttpUrl("https://outside.example/download")}),
            "conflicting_capture_identity",
        ),
        (
            receipt.model_copy(update={"retrieved_at": datetime.now(UTC) + timedelta(days=1)}),
            "invalid_capture_timestamp",
        ),
        (receipt.model_copy(update={"size_bytes": len(data) + 1}), "artifact_length_mismatch"),
    ):
        with pytest.raises(ValueError, match=error):
            acquisition.import_local(candidate, pinned, tmp_path, source, changed)
    with pytest.raises(ValueError, match="local_import_requires_pinned_digest"):
        acquisition.import_local(candidate, approval, tmp_path, source, receipt)
    source.write_bytes(data.replace(b"100", b"101"))
    with pytest.raises(ValueError, match="artifact_fingerprint_mismatch"):
        acquisition.import_local(candidate, pinned, tmp_path, source, receipt)
