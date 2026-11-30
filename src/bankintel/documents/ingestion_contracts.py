"""Typed commands, history and retry policy for internal ingestion."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, model_validator

from bankintel.documents.extraction import ExtractionStatus
from bankintel.documents.extraction_history import ExtractionAttempt, ExtractionConfiguration
from bankintel.documents.identity import Contract, Sha256

RequestKey = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    RETRY_WAIT = "retry_wait"
    COMPLETED = "completed"
    FAILED = "failed"


class FailureCode(StrEnum):
    LEASE_EXPIRED = "lease_expired"
    ARTIFACT_UNAVAILABLE = "artifact_unavailable"
    ARTIFACT_INTEGRITY = "artifact_integrity"
    UNSUPPORTED_MEDIA = "unsupported_media"
    INVALID_DOCUMENT = "invalid_document"
    RESOURCE_LIMIT = "resource_limit"
    OCR_UNAVAILABLE = "ocr_unavailable"
    OCR_TIMEOUT = "ocr_timeout"
    OCR_BUSY = "ocr_busy"
    EXTRACTION_FAILED = "extraction_failed"

    @property
    def retryable(self) -> bool:
        return self in {
            self.LEASE_EXPIRED,
            self.ARTIFACT_UNAVAILABLE,
            self.OCR_BUSY,
        }


class QueueIssue(StrEnum):
    REQUEST_CONFLICT = "ingestion_request_conflict"
    STALE_LEASE = "ingestion_stale_lease"
    RESULT_CONFLICT = "ingestion_result_conflict"


class QueueError(Exception):
    def __init__(self, issue: QueueIssue) -> None:
        self.issue = issue
        super().__init__(issue.value)


class IngestionRequest(Contract):
    request_key: RequestKey
    version_id: Sha256
    configuration: ExtractionConfiguration
    max_attempts: Annotated[int, Field(ge=1, le=10)] = 3
    scheduled_for: AwareDatetime | None = None
    correlation_id: UUID = Field(default_factory=uuid4)

    @model_validator(mode="after")
    def verify_reviewed_attempts(self) -> Self:
        if self.configuration.native_profile is not None and self.max_attempts != 1:
            raise ValueError("Reviewed native processing requires a single durable attempt")
        return self


class WorkerSettings(Contract):
    concurrency: Annotated[int, Field(ge=1, le=8)] = 2
    lease_seconds: Annotated[float, Field(ge=3, le=300)] = 45
    poll_seconds: Annotated[float, Field(gt=0, le=60)] = 1
    shutdown_seconds: Annotated[float, Field(gt=0, le=300)] = 70


class RetryPolicy(Contract):
    base_seconds: Annotated[float, Field(gt=0, le=3600)] = 2
    max_seconds: Annotated[float, Field(gt=0, le=86400)] = 300
    jitter_fraction: Annotated[float, Field(ge=0, le=1)] = 0.2

    def delay(self, attempt_number: int, token: UUID) -> timedelta:
        # Seed from the durable claim so a retry after rollback computes the same delay.
        fraction = (token.int & 0xFFFF) / 65535
        delay = min(self.max_seconds, self.base_seconds * 2 ** (attempt_number - 1))
        return timedelta(seconds=delay * (1 - fraction * self.jitter_fraction))


@dataclass(frozen=True)
class Job:
    job_id: UUID
    request: IngestionRequest
    status: JobStatus
    created_at: datetime
    available_at: datetime
    attempt_count: int
    started_at: datetime | None
    finished_at: datetime | None
    result_run_id: UUID | None
    failure: FailureCode | None


@dataclass(frozen=True)
class Claim:
    job: Job
    worker_id: UUID
    token: UUID
    leased_until: datetime
    started_at: datetime


@dataclass(frozen=True)
class Attempt:
    job_id: UUID
    number: int
    worker_id: UUID
    token: UUID
    started_at: datetime
    finished_at: datetime | None
    disposition: JobStatus | None
    failure: FailureCode | None
    result_run_id: UUID | None
    extraction_status: ExtractionStatus | None


@dataclass(frozen=True)
class Outcome:
    extraction: ExtractionAttempt | None = None
    failure: FailureCode | None = None
