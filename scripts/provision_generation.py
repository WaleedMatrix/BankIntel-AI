"""Explicit operator setup for pinned local inference artifacts."""

import argparse
import hashlib
import os
from http.client import HTTPMessage
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bankintel.generation.artifacts import Registry, model_path, verify_file
from bankintel.generation.contracts import GenerationError, GenerationIssue

REGISTRY = Path(__file__).resolve().parents[1] / "configs" / "generation-models.json"


def registry() -> Registry:
    return Registry.model_validate_json(REGISTRY.read_bytes())


def _allowed(url: str) -> bool:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return (
        parsed.scheme == "https"
        and parsed.username is None
        and parsed.password is None
        and (
            host in {"huggingface.co", "github.com"}
            or host.endswith((".huggingface.co", ".hf.co", ".githubusercontent.com"))
        )
    )


class _Redirect(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        if not _allowed(newurl):
            raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(root: Path, target: Path, url: str, size: int, checksum: str) -> None:
    if target.exists():
        verify_file(root, target, size, checksum)
        return
    if not _allowed(url) or not target.parent.resolve().is_relative_to(root.resolve()):
        raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
    target.parent.mkdir(parents=True, exist_ok=True)
    opener = build_opener(_Redirect())
    pending: Path | None = None
    try:
        with (
            opener.open(
                Request(url, headers={"User-Agent": "BankIntel model provisioning"}), timeout=90
            ) as source,
            NamedTemporaryFile(dir=target.parent, delete=False) as staging,
        ):
            pending = Path(staging.name)
            remaining = size
            digest = hashlib.sha256()
            while part := source.read(min(1_048_576, remaining + 1)):
                remaining -= len(part)
                if remaining < 0:
                    raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
                digest.update(part)
                staging.write(part)
        if remaining != 0 or digest.hexdigest() != checksum:
            raise GenerationError(GenerationIssue.ARTIFACT_INTEGRITY)
        os.replace(pending, target)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--root", type=Path, default=Path("models/task306"))
    parser.add_argument("--all-runtimes", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    try:
        pins = registry()
        model = pins.model(args.model)
        if not args.verify_only:
            download(
                args.root,
                model.path(args.root),
                model.url,
                model.artifact_bytes,
                model.artifact_sha256,
            )
        model_path(args.root, model)
        for runtime in pins.runtimes if args.all_runtimes else (pins.runtime(),):
            target = args.root / "runtime" / runtime.filename
            if not args.verify_only:
                download(args.root, target, runtime.url, runtime.size, runtime.sha256)
            verify_file(args.root, target, runtime.size, runtime.sha256)
            print(f"Verified llama.cpp {runtime.revision} {runtime.platform} {runtime.sha256}")
        print(f"Verified {model.key} {model.revision} {model.artifact_sha256}")
    except GenerationError as error:
        parser.exit(1, f"Provisioning failed ({error.issue.value})\n")
    except OSError:
        parser.exit(1, "Provisioning could not access required artifacts\n")


if __name__ == "__main__":
    main()
