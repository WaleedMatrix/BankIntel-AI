import hashlib
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from bankintel.documents.artifact_store import ArtifactError, ArtifactIssue, LocalArtifactStore


@pytest.mark.parametrize("key", ["../secret", "A" * 64, "a" * 65, "dead/beef", ""])
def test_keys_cannot_control_local_paths(tmp_path: Path, key: str) -> None:
    store = LocalArtifactStore(tmp_path)
    with pytest.raises(ArtifactError, match=ArtifactIssue.UNSAFE_PATH.value):
        store.read(key)
    with pytest.raises(ArtifactError, match=ArtifactIssue.UNSAFE_PATH.value):
        store.publish(key, b"SYNTHETIC")


def test_root_and_size_policy(tmp_path: Path) -> None:
    with pytest.raises(ArtifactError, match=ArtifactIssue.UNSAFE_PATH.value):
        LocalArtifactStore(Path("private"))
    with pytest.raises(ValueError, match="size"):
        LocalArtifactStore(tmp_path, max_bytes=0)
    store = LocalArtifactStore(tmp_path, max_bytes=9)
    for data in (b"", b"SYNTHETIC too large"):
        with pytest.raises(ArtifactError, match=ArtifactIssue.SIZE_LIMIT.value):
            store.publish(hashlib.sha256(data).hexdigest(), data)
    with pytest.raises(ArtifactError, match=ArtifactIssue.INTEGRITY.value):
        store.publish("0" * 64, b"SYNTHETIC")
    assert store.published_keys() == ()


def test_concurrent_artifact_publication_and_verification(tmp_path: Path) -> None:
    content = b"SYNTHETIC identical artifact"
    digest = hashlib.sha256(content).hexdigest()
    with TemporaryDirectory(dir=tmp_path) as private:
        root = Path(private)
        store = LocalArtifactStore(root)
        with pytest.raises(ArtifactError, match=ArtifactIssue.NOT_FOUND.value):
            store.read(digest)

        with ThreadPoolExecutor(max_workers=4) as executor:
            jobs = [executor.submit(store.publish, digest, content) for _ in range(12)]
            outputs = [job.result(timeout=5) for job in jobs]
        assert all(blob == outputs[0] for blob in outputs)
        assert outputs[0].size_bytes == len(content)
        assert store.read(digest) == content
        (root / "unrelated-synthetic").mkdir()
        assert store.published_keys() == (digest,)
        assert tuple(root.rglob(".incoming-*")) == ()

        path = root / digest[:2] / digest
        path.write_bytes(b"SYNTHETIC changed content")
        with pytest.raises(ArtifactError, match=ArtifactIssue.INTEGRITY.value):
            store.read(digest)
        with pytest.raises(ArtifactError, match=ArtifactIssue.INTEGRITY.value):
            store.publish(digest, content)
        assert path.read_bytes() == b"SYNTHETIC changed content"
        assert tuple(root.rglob(".incoming-*")) == ()


def test_rejects_reparse_points_or_symlinks(tmp_path: Path) -> None:
    digest = hashlib.sha256(b"SYNTHETIC").hexdigest()
    with TemporaryDirectory(dir=tmp_path) as private:
        root = Path(private)
        outside = root / "elsewhere"
        outside.mkdir()
        target = root / digest[:2]
        if os.name == "nt":
            command = (
                "New-Item -ItemType Junction -Path $env:TEST_ARTIFACT_LINK "
                "-Target $env:TEST_ARTIFACT_TARGET -ErrorAction Stop | Out-Null"
            )
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                env={
                    **os.environ,
                    "TEST_ARTIFACT_LINK": str(target),
                    "TEST_ARTIFACT_TARGET": str(outside),
                },
                check=True,
                capture_output=True,
                timeout=15,
            )
        else:
            target.symlink_to(outside, target_is_directory=True)
        store = LocalArtifactStore(root)
        for function in (
            lambda: store.publish(digest, b"SYNTHETIC"),
            lambda: store.read(digest),
            store.published_keys,
            LocalArtifactStore(target).published_keys,
        ):
            with pytest.raises(ArtifactError, match=ArtifactIssue.UNSAFE_PATH.value):
                function()
        assert tuple(outside.iterdir()) == ()


def test_write_failure_cleans_staging_without_leaking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"SYNTHETIC interrupted write"
    digest = hashlib.sha256(content).hexdigest()

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("SYNTHETIC local diagnostic")

    with TemporaryDirectory(dir=tmp_path) as private:
        root = Path(private)
        store = LocalArtifactStore(root)
        monkeypatch.setattr(os, "link", fail)
        with pytest.raises(ArtifactError, match=r"^artifact_io$"):
            store.publish(digest, content)
        assert tuple(root.rglob(".incoming-*")) == ()
        assert store.published_keys() == ()
