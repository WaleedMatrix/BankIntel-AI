import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from bankintel.documents.identity import DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import IngestionManifest, RedistributionApproval, SourceEntry
from bankintel.documents.validation import AcceptedInput, FailedInput, Issue, evaluate_manifest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "documents"
SOURCE = "synthetic-bankintel-lab"


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    return shutil.copytree(FIXTURES, tmp_path / "corpus")


@pytest.fixture
def sources() -> dict[str, SourceEntry]:
    registry = TypeAdapter(list[SourceEntry]).validate_json(
        (FIXTURES / "sources.json").read_bytes()
    )
    return {source.source_id: source for source in registry}


def raw(name: str) -> bytes:
    return (FIXTURES / "manifests" / f"{name}.json").read_bytes()


def manifest_data(name: str = "policy") -> dict[str, Any]:
    data: dict[str, Any] = json.loads(raw(name))
    return data


def encode(data: dict[str, Any]) -> bytes:
    return json.dumps(data).encode("utf-8")


def failed(issue: Issue, *, quarantine: bool = False) -> FailedInput:
    return FailedInput(outcome="quarantined" if quarantine else "rejected", issue=issue)


@pytest.mark.parametrize("name", ["public-metadata", "circular", "policy", "procedure"])
def test_synthetic_fixture_intake(
    name: str, corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    result = evaluate_manifest(raw(name), corpus, sources, {})
    assert isinstance(result, AcceptedInput)
    assert result.outcome == "accepted"
    assert result.manifest.title.startswith("SYNTHETIC")
    assert result.manifest.provenance.kind == "synthetic"
    assert not result.manifest.allows_redistribution(None)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("schema_version", True),
        ("schema_version", 1.0),
        ("title", "  "),
        ("institution", ""),
        ("access", "confidential"),
        ("access", "restricted"),
        ("access", "invalid"),
        ("lifecycle", "parsed"),
        ("content_sha256", "ABC"),
        ("media_type", "not-a-media-type"),
        ("provenance", {"kind": "unknown"}),
        ("rights", {"status": "approved"}),
        ("rights", {"status": "unreviewed", "decision_ref": "SYNTHETIC decision"}),
        ("unknown_field", "SYNTHETIC unexpected"),
    ],
)
def test_invalid_manifest(
    field: str, value: object, corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    data = manifest_data()
    data[field] = value
    assert evaluate_manifest(encode(data), corpus, sources, {}) == failed(Issue.INVALID_MANIFEST)


@pytest.mark.parametrize("field", ["institution", "provenance", "access", "rights", "dates"])
def test_required_governance_fields(
    field: str, corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    data = manifest_data()
    del data[field]
    assert evaluate_manifest(encode(data), corpus, sources, {}) == failed(Issue.INVALID_MANIFEST)


@pytest.mark.parametrize(
    "payload",
    [b"{", b"\xff", b" " * 65537, b'{"a": 1, "a": 2}', b'{"a": ' + b"[" * 3000],
)
def test_invalid_json_has_safe_outcome(
    payload: bytes, corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    assert evaluate_manifest(payload, corpus, sources, {}) == failed(Issue.INVALID_MANIFEST)


def test_fixture_failures(corpus: Path, sources: Mapping[str, SourceEntry]) -> None:
    assert evaluate_manifest(raw("malformed"), corpus, sources, {}) == failed(
        Issue.INVALID_MANIFEST
    )
    assert evaluate_manifest(raw("unsupported"), corpus, sources, {}) == failed(
        Issue.UNSUPPORTED_MEDIA, quarantine=True
    )


def test_source_registry_checks(corpus: Path, sources: Mapping[str, SourceEntry]) -> None:
    assert evaluate_manifest(raw("policy"), corpus, {}, {}) == failed(Issue.UNKNOWN_SOURCE)
    data = manifest_data()
    data["institution"] = "SYNTHETIC unregistered institution"
    assert evaluate_manifest(encode(data), corpus, sources, {}) == failed(Issue.SOURCE_MISMATCH)


def public_example() -> tuple[dict[str, Any], SourceEntry]:
    data = manifest_data()
    data["institution"] = "SYNTHETIC Public Publisher"
    data["version"]["document"]["source_id"] = "synthetic-public-publisher"
    data["provenance"] = {
        "kind": "public",
        "source_url": "https://regulator.example/Circular?Edition=1",
        "retrieved_at": "2026-11-27T00:00:00Z",
    }
    data["access"] = "public"
    data["rights"] = {"status": "unreviewed"}
    source = SourceEntry.model_validate_json(
        '{"source_id":"synthetic-public-publisher","kind":"public",'
        '"institution":"SYNTHETIC Public Publisher","public_origin":"https://regulator.example"}'
    )
    return data, source


def test_public_provenance_is_preserved_and_never_looked_up(
    corpus: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_resolution(*args: object, **kwargs: object) -> None:
        pytest.fail("Provenance verification attempted DNS resolution")

    monkeypatch.setattr("socket.getaddrinfo", refuse_resolution)
    data, source = public_example()
    result = evaluate_manifest(encode(data), corpus, {source.source_id: source}, {})
    assert isinstance(result, AcceptedInput)
    assert result.manifest.model_dump(mode="json")["provenance"] == data["provenance"]
    data["provenance"]["retrieved_at"] = "2026-11-28T00:00:00Z"
    assert evaluate_manifest(
        encode(data), corpus, {source.source_id: source}, {result.manifest.version: result.manifest}
    ) == AcceptedInput(outcome="duplicate", manifest=result.manifest)
    data["provenance"]["source_url"] = "https://other.example/Circular"
    assert evaluate_manifest(encode(data), corpus, {source.source_id: source}, {}) == failed(
        Issue.SOURCE_MISMATCH
    )


@pytest.mark.parametrize(
    "metadata",
    [
        {"source_url": "http://regulator.example/Circular"},
        {"source_url": "https://synthetic-user@regulator.example/Circular"},
        {"retrieved_at": "2026-11-27T00:00:00"},
    ],
)
def test_invalid_public_provenance(metadata: dict[str, str], corpus: Path) -> None:
    data, source = public_example()
    data["provenance"].update(metadata)
    assert evaluate_manifest(encode(data), corpus, {source.source_id: source}, {}) == failed(
        Issue.INVALID_MANIFEST
    )


@pytest.mark.parametrize(
    "source",
    [
        '{"source_id":"synthetic","kind":"public","institution":"SYNTHETIC"}',
        '{"source_id":"synthetic","kind":"synthetic","institution":"SYNTHETIC",'
        '"public_origin":"https://regulator.example"}',
    ],
)
def test_registry_metadata_inconsistent(source: str) -> None:
    with pytest.raises(ValidationError):
        SourceEntry.model_validate_json(source)


def test_redistribution_requires_version_bound_trusted_approval() -> None:
    data, _ = public_example()
    unreviewed = IngestionManifest.model_validate_json(encode(data))
    approval = RedistributionApproval(
        version=unreviewed.version,
        content_sha256=unreviewed.content_sha256,
        decision_ref="SYNTHETIC rights decision",
    )
    assert not unreviewed.allows_redistribution(approval)
    data["rights"] = {"status": "approved", "decision_ref": approval.decision_ref}
    reviewed = IngestionManifest.model_validate_json(encode(data))
    assert not reviewed.allows_redistribution(None)
    assert reviewed.allows_redistribution(approval)
    assert not reviewed.allows_redistribution(
        approval.model_copy(update={"content_sha256": "0" * 64})
    )
    assert not reviewed.allows_redistribution(
        approval.model_copy(update={"decision_ref": "SYNTHETIC other decision"})
    )
    data["access"] = "internal"
    assert not IngestionManifest.model_validate_json(encode(data)).allows_redistribution(approval)
    data["rights"] = {"status": "denied", "decision_ref": approval.decision_ref}
    assert not IngestionManifest.model_validate_json(encode(data)).allows_redistribution(approval)
    data["rights"] = {"status": "not_applicable"}
    with pytest.raises(ValidationError):
        IngestionManifest.model_validate_json(encode(data))


def test_idempotence_filename_collision_and_version_conflict(
    corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    result = evaluate_manifest(raw("policy"), corpus, sources, {})
    assert isinstance(result, AcceptedInput)
    original = result.manifest
    stored = {original.version: original}
    assert evaluate_manifest(raw("policy"), corpus, sources, stored) == AcceptedInput(
        outcome="duplicate", manifest=original
    )

    data = manifest_data()
    renamed = "elsewhere/policy.txt"
    (corpus / renamed).parent.mkdir()
    shutil.copyfile(corpus / original.relative_path, corpus / renamed)
    data["relative_path"] = renamed
    assert evaluate_manifest(encode(data), corpus, sources, stored) == AcceptedInput(
        outcome="duplicate", manifest=original
    )
    data["title"] = "SYNTHETIC changed metadata"
    assert evaluate_manifest(encode(data), corpus, sources, stored) == failed(
        Issue.VERSION_CONFLICT
    )

    data["version"]["document"]["document_key"] = "separate-policy"
    other = evaluate_manifest(encode(data), corpus, sources, stored)
    assert isinstance(other, AcceptedInput)
    assert other.outcome == "accepted"
    assert other.manifest.content_sha256 == original.content_sha256
    assert other.manifest.version.document.document_id != original.version.document.document_id


def test_changed_bytes_with_updated_hash_conflict_with_accepted_version(
    corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    original = IngestionManifest.model_validate_json(raw("policy"))
    payload = b"SYNTHETIC modified policy"
    (corpus / original.relative_path).write_bytes(payload)
    data = manifest_data()
    data["content_sha256"] = hashlib.sha256(payload).hexdigest()
    assert evaluate_manifest(encode(data), corpus, sources, {original.version: original}) == failed(
        Issue.VERSION_CONFLICT
    )


def test_same_bytes_at_different_sources(corpus: Path, sources: dict[str, SourceEntry]) -> None:
    original = IngestionManifest.model_validate_json(raw("policy"))
    alternate = sources[SOURCE].model_copy(update={"source_id": "synthetic-second-source"})
    sources[alternate.source_id] = alternate
    data = manifest_data()
    data["version"]["document"]["source_id"] = alternate.source_id
    result = evaluate_manifest(encode(data), corpus, sources, {original.version: original})
    assert isinstance(result, AcceptedInput)
    assert result.outcome == "accepted"
    assert result.manifest.content_sha256 == original.content_sha256
    assert result.manifest.version.version_id != original.version.version_id


def test_supersession_requires_predecessor_in_same_document(
    corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    original = IngestionManifest.model_validate_json(raw("policy"))
    stored = {original.version: original}
    assert evaluate_manifest(raw("policy-revision"), corpus, sources, {}) == failed(
        Issue.INVALID_SUPERSESSION
    )
    revision = evaluate_manifest(raw("policy-revision"), corpus, sources, stored)
    assert isinstance(revision, AcceptedInput)
    assert revision.manifest.version.document == original.version.document
    assert revision.manifest.version.version_id != original.version.version_id
    assert revision.manifest.supersedes == original.version.version_key
    data = manifest_data("policy-revision")
    data["supersedes"] = "rev-2"
    assert evaluate_manifest(encode(data), corpus, sources, stored) == failed(
        Issue.INVALID_MANIFEST
    )
    del data["supersedes"]
    assert evaluate_manifest(encode(data), corpus, sources, stored) == failed(
        Issue.INVALID_SUPERSESSION
    )


@pytest.mark.parametrize(
    "path",
    [
        "../secret.txt",
        "/inputs/policy.txt",
        "C:/input.txt",
        "inputs\\policy.txt",
        "inputs/policy.txt:alternate",
        "inputs//policy.txt",
        "inputs/./policy.txt",
        "inputs/CON.txt",
    ],
)
def test_paths_are_portable_and_root_relative(
    path: str, corpus: Path, sources: Mapping[str, SourceEntry]
) -> None:
    data = manifest_data()
    data["relative_path"] = path
    result = evaluate_manifest(encode(data), corpus, sources, {})
    assert result == failed(Issue.UNSAFE_PATH)
    assert path not in result.model_dump_json()


def test_link_escape(corpus: Path, sources: Mapping[str, SourceEntry]) -> None:
    outside = corpus.parent / "outside"
    outside.mkdir()
    shutil.copyfile(corpus / "inputs/policy.txt", outside / "policy.txt")
    link = corpus / "link"
    if os.name == "nt":
        command = (
            "New-Item -ItemType Junction -Path $env:TEST_CORPUS_LINK "
            "-Target $env:TEST_CORPUS_TARGET -ErrorAction Stop | Out-Null"
        )
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            env={**os.environ, "TEST_CORPUS_LINK": str(link), "TEST_CORPUS_TARGET": str(outside)},
            check=True,
            capture_output=True,
            timeout=15,
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    data = manifest_data()
    data["relative_path"] = "link/policy.txt"
    assert evaluate_manifest(encode(data), corpus, sources, {}) == failed(Issue.UNSAFE_PATH)


def test_missing_and_non_regular_inputs(corpus: Path, sources: Mapping[str, SourceEntry]) -> None:
    data = manifest_data()
    data["relative_path"] = "inputs/missing.txt"
    assert evaluate_manifest(encode(data), corpus, sources, {}) == failed(Issue.MISSING_FILE)
    data["relative_path"] = "inputs"
    assert evaluate_manifest(encode(data), corpus, sources, {}) == failed(Issue.UNREADABLE_FILE)


def test_size_limit_and_sha256_mismatch(corpus: Path, sources: Mapping[str, SourceEntry]) -> None:
    file = corpus / "inputs/policy.txt"
    size = file.stat().st_size
    assert isinstance(
        evaluate_manifest(raw("policy"), corpus, sources, {}, max_bytes=size), AcceptedInput
    )
    assert evaluate_manifest(raw("policy"), corpus, sources, {}, max_bytes=size - 1) == failed(
        Issue.FILE_TOO_LARGE, quarantine=True
    )
    file.write_bytes(b"SYNTHETIC changed bytes")
    assert evaluate_manifest(raw("policy"), corpus, sources, {}) == failed(
        Issue.FINGERPRINT_MISMATCH
    )
    with pytest.raises(ValueError, match="positive"):
        evaluate_manifest(raw("policy"), corpus, sources, {}, max_bytes=0)


@pytest.mark.parametrize(
    ("media", "payload", "outcome"),
    [
        ("application/pdf", b"%PDF-1.7\nSYNTHETIC header-only test marker", None),
        ("application/pdf", b"SYNTHETIC missing PDF header", Issue.MEDIA_MISMATCH),
        ("text/plain", b"SYNTHETIC invalid UTF-8 \xff", Issue.MEDIA_MISMATCH),
        ("text/plain", b"SYNTHETIC null \x00", Issue.MEDIA_MISMATCH),
        ("text/plain", b"", Issue.MEDIA_MISMATCH),
    ],
)
def test_media_sanity_check(
    media: str,
    payload: bytes,
    outcome: Issue | None,
    corpus: Path,
    sources: Mapping[str, SourceEntry],
) -> None:
    data = manifest_data()
    data["media_type"] = media
    data["content_sha256"] = hashlib.sha256(payload).hexdigest()
    (corpus / data["relative_path"]).write_bytes(payload)
    result = evaluate_manifest(encode(data), corpus, sources, {})
    if outcome is None:
        assert isinstance(result, AcceptedInput)
    else:
        assert result == failed(outcome, quarantine=True)


@pytest.mark.parametrize(
    ("field", "fact"),
    [
        ("published", {"state": "known"}),
        ("published", {"state": "unknown", "value": "2025-01-01"}),
        ("published", {"state": "not_applicable", "value": "2025-01-01"}),
        ("published", {"state": "known", "value": "2025-02-29"}),
        ("effective_until", {"state": "known", "value": "2025-01-01"}),
        ("effective_until", {"state": "known", "value": "2024-12-31"}),
        ("effective_from", {"state": "not_applicable"}),
    ],
)
def test_dates_and_effective_ranges(field: str, fact: dict[str, str]) -> None:
    data = manifest_data()
    data["dates"][field] = fact
    with pytest.raises(ValidationError):
        IngestionManifest.model_validate_json(encode(data))


def test_backdated_effective_date_is_preserved() -> None:
    data = manifest_data()
    data["dates"]["published"]["value"] = "2025-02-01"
    manifest = IngestionManifest.model_validate_json(encode(data))
    assert manifest.dates.effective_from.value is not None
    assert manifest.dates.effective_from.value.isoformat() == "2025-01-01"


def test_keys_and_schema_round_trip() -> None:
    manifest = IngestionManifest.model_validate_json(raw("policy"))
    assert IngestionManifest.model_validate_json(manifest.model_dump_json()) == manifest
    assert (
        DocumentVersionIdentity.model_validate_json(manifest.version.model_dump_json())
        == manifest.version
    )
    assert manifest.version.document == DocumentIdentity(source_id=SOURCE, document_key="policy")
    document_digest = hashlib.sha256(
        b"bankintel:document:v1:synthetic-bankintel-lab:policy"
    ).hexdigest()
    assert manifest.version.document.document_id == document_digest
    assert (
        manifest.version.version_id
        == hashlib.sha256(f"bankintel:version:v1:{document_digest}:rev-1".encode()).hexdigest()
    )
    schema = IngestionManifest.model_json_schema()
    assert schema["properties"]["schema_version"]["const"] == 1
    assert {"version", "provenance", "access", "rights", "content_sha256"} <= set(
        schema["required"]
    )
    assert schema["additionalProperties"] is False
