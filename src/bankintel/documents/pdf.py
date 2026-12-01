"""Public extraction boundary for validated, immutable PDF bytes."""

import hashlib
import os
import subprocess
import sys
from typing import Annotated

from pydantic import Field, ValidationError

from bankintel.documents.extraction import (
    ExtractionError,
    ExtractionErrorCode,
    ExtractionResult,
    ExtractionStatus,
)
from bankintel.documents.identity import Contract, DocumentVersionIdentity
from bankintel.documents.manifest import MediaType
from bankintel.documents.validation import DEFAULT_MAX_BYTES, AcceptedInput


class PdfLimits(Contract):
    max_bytes: Annotated[int, Field(ge=1, le=DEFAULT_MAX_BYTES)] = DEFAULT_MAX_BYTES
    max_pages: Annotated[int, Field(ge=1, le=100)] = 100
    max_objects: Annotated[int, Field(ge=1, le=100_000)] = 100_000
    timeout_seconds: Annotated[float, Field(gt=0, le=15)] = 15.0


DEFAULT_LIMITS = PdfLimits()


def pdf_failure(version: DocumentVersionIdentity, code: ExtractionErrorCode) -> ExtractionResult:
    return ExtractionResult(
        version=version,
        page_count=None,
        status=ExtractionStatus.FAILED,
        blocks=(),
        errors=(ExtractionError(code=code),),
    )


def extract_pdf(
    intake: AcceptedInput, content: bytes, *, limits: PdfLimits = DEFAULT_LIMITS
) -> ExtractionResult:
    """Extract from the caller's byte snapshot without reopening the manifest path."""
    manifest = intake.manifest
    version = manifest.version
    if manifest.media_type != MediaType.PDF:
        return pdf_failure(version, ExtractionErrorCode.UNSUPPORTED_MEDIA)
    if len(content) > limits.max_bytes:
        return pdf_failure(version, ExtractionErrorCode.FILE_LIMIT)
    if hashlib.sha256(content).hexdigest() != manifest.content_sha256:
        return pdf_failure(version, ExtractionErrorCode.INTEGRITY_MISMATCH)

    try:
        process = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "bankintel.documents.pdf_worker",
                version.model_dump_json(),
                limits.model_dump_json(),
            ],
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=worker_environment(),
            timeout=limits.timeout_seconds,
            check=True,
        )
        result = ExtractionResult.model_validate_json(process.stdout)
    except subprocess.TimeoutExpired:
        return pdf_failure(version, ExtractionErrorCode.TIME_LIMIT)
    except (subprocess.CalledProcessError, OSError, ValidationError):
        return pdf_failure(version, ExtractionErrorCode.EXTRACTION_FAILED)
    if result.version != version:
        return pdf_failure(version, ExtractionErrorCode.EXTRACTION_FAILED)
    return result


def worker_environment() -> dict[str, str]:
    # Pass only platform settings needed to start the interpreter.
    return {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG")
        if key in os.environ
    }
