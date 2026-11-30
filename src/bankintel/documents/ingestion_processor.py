"""Process private, verified artifacts through the existing bounded extraction adapters."""

import asyncio
import hashlib
import os
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version

from bankintel.documents.artifact_store import ArtifactError, ArtifactIssue
from bankintel.documents.catalog import DocumentCatalog, VersionRecord
from bankintel.documents.extraction import ExtractionErrorCode, ExtractionResult, ExtractionStatus
from bankintel.documents.extraction_history import EngineVersion, ExtractionAttempt, OcrVersion
from bankintel.documents.extraction_quality import enforce_table_expectations
from bankintel.documents.ingestion_contracts import Claim, FailureCode, Outcome
from bankintel.documents.large_pdf import RangeMetrics, extract_reviewed_pdf
from bankintel.documents.manifest import MediaType
from bankintel.documents.ocr import extract_with_ocr
from bankintel.documents.ocr_engine import OcrConfig
from bankintel.documents.pdf import extract_pdf, pdf_failure
from bankintel.documents.pdf_ranges import ReviewedPdf
from bankintel.documents.validation import AcceptedInput

Code = ExtractionErrorCode
_FAILURES = {
    Code.INTEGRITY_MISMATCH: FailureCode.ARTIFACT_INTEGRITY,
    Code.UNSUPPORTED_MEDIA: FailureCode.UNSUPPORTED_MEDIA,
    Code.INVALID_PDF: FailureCode.INVALID_DOCUMENT,
    Code.ENCRYPTED_PDF: FailureCode.INVALID_DOCUMENT,
    Code.OCR_ENGINE_UNAVAILABLE: FailureCode.OCR_UNAVAILABLE,
    Code.OCR_LANGUAGE_UNAVAILABLE: FailureCode.OCR_UNAVAILABLE,
    Code.FILE_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.PAGE_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.OBJECT_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.TIME_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.OUTPUT_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.OCR_RASTER_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.OCR_PAGE_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.OCR_TASK_LIMIT: FailureCode.RESOURCE_LIMIT,
    Code.OCR_TIMEOUT: FailureCode.OCR_TIMEOUT,
    Code.OCR_SLOT_BUSY: FailureCode.OCR_BUSY,
}


def classify(result: ExtractionResult) -> FailureCode | None:
    if result.status is ExtractionStatus.COMPLETE:
        return None
    codes = {error.code for error in result.errors}
    # The ordering gives permanent input errors precedence over transient OCR failures.
    for code, failure in _FAILURES.items():
        if code in codes:
            if result.status is ExtractionStatus.FAILED or failure in {
                FailureCode.OCR_UNAVAILABLE,
                FailureCode.OCR_BUSY,
            }:
                return failure
            # A fixed limit alongside usable evidence closes as partial, even if another
            # page reported contention. Reprocessing requires a fresh explicit request.
            return None
    return FailureCode.EXTRACTION_FAILED if result.status is ExtractionStatus.FAILED else None


@dataclass(frozen=True)
class OcrRuntime:
    config: OcrConfig
    identity: OcrVersion | None
    issue: ExtractionErrorCode | None


def inspect_ocr(config: OcrConfig) -> OcrRuntime:
    issue = config.availability_issue()
    if issue is not None:
        return OcrRuntime(config, None, issue)
    assert config.executable is not None and config.tessdata is not None
    environment = {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "PATH")
        if key in os.environ
    }
    try:
        process = subprocess.run(
            [str(config.executable), "--version"],
            capture_output=True,
            timeout=3,
            check=True,
            env=environment,
        )
        identity = re.match(rb"tesseract v?([0-9][A-Za-z0-9.+_-]{0,79})", process.stdout)
    except (subprocess.SubprocessError, OSError):
        identity = None
    if identity is None:
        return OcrRuntime(OcrConfig(), None, Code.OCR_ENGINE_UNAVAILABLE)
    try:
        with (config.tessdata / "eng.traineddata").open("rb") as model:
            digest = hashlib.file_digest(model, "sha256").hexdigest()
    except OSError:
        return OcrRuntime(OcrConfig(config.executable), None, Code.OCR_LANGUAGE_UNAVAILABLE)
    return OcrRuntime(
        config,
        OcrVersion(
            name="tesseract",
            version=identity[1].decode("ascii"),
            language_data=f"eng-sha256-{digest}",
        ),
        None,
    )


class IngestionProcessor:
    def __init__(
        self,
        catalog: DocumentCatalog,
        ocr: OcrRuntime,
        *,
        reviewed_pdfs: Mapping[str, ReviewedPdf] | None = None,
        observe_range: Callable[[RangeMetrics], None] | None = None,
    ) -> None:
        self._catalog = catalog
        self._ocr = ocr
        self._parser = EngineVersion(name="pdfplumber", version=version("pdfplumber"))
        self._reviewed_pdfs = dict(reviewed_pdfs or {})
        self._observe_range = observe_range

    def _extract(self, claim: Claim, record: VersionRecord, content: bytes) -> ExtractionResult:
        intake = AcceptedInput(outcome="accepted", manifest=record.manifest)
        limits = claim.job.request.configuration
        if limits.native_profile is not None:
            reviewed = self._reviewed_pdfs.get(record.manifest.version.version_id)
            if reviewed is None:
                return pdf_failure(record.manifest.version, Code.PROFILE_NOT_AUTHORIZED)
            return extract_reviewed_pdf(intake, content, reviewed, observe=self._observe_range)
        if limits.ocr is None:
            return extract_pdf(intake, content, limits=limits.pdf)
        return extract_with_ocr(
            intake, content, config=self._ocr.config, pdf_limits=limits.pdf, ocr_limits=limits.ocr
        )

    async def process(self, claim: Claim) -> Outcome:
        record = await self._catalog.get_version(claim.job.request.version_id)
        if record is None:
            return Outcome(failure=FailureCode.ARTIFACT_INTEGRITY)
        try:
            content = await self._catalog.read_verified_artifact(record)
        except ArtifactError as error:
            if error.issue in {ArtifactIssue.NOT_FOUND, ArtifactIssue.IO}:
                return Outcome(failure=FailureCode.ARTIFACT_UNAVAILABLE)
            return Outcome(failure=FailureCode.ARTIFACT_INTEGRITY)

        is_pdf = record.manifest.media_type == MediaType.PDF
        if is_pdf:
            result = await asyncio.to_thread(self._extract, claim, record, content)
        else:
            # Task 201 admits verified text, but this worker only implements PDF extraction.
            result = pdf_failure(record.manifest.version, Code.UNSUPPORTED_MEDIA)
        configuration = claim.job.request.configuration
        result = enforce_table_expectations(result, configuration.required_table_pages)
        return Outcome(
            extraction=ExtractionAttempt(
                run_id=claim.token,
                parser=self._parser
                if is_pdf
                else EngineVersion(name="bankintel-media-routing", version="1"),
                ocr=self._ocr.identity if configuration.ocr is not None else None,
                configuration=configuration,
                started_at=claim.started_at,
                completed_at=max(claim.started_at, datetime.now(UTC)),
                result=result,
            ),
            failure=classify(result),
        )
