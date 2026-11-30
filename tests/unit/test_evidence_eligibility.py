import hashlib
import json
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from bankintel.documents.evidence_eligibility import EvidenceIssue, evaluate_eligibility
from bankintel.documents.extraction import ExtractionErrorCode, ExtractionStatus, QualityFlag
from bankintel.documents.extraction_history import (
    EngineVersion,
    ExtractionAttempt,
    ExtractionConfiguration,
)
from bankintel.documents.extraction_quality import enforce_table_expectations
from bankintel.documents.manifest import DateFact, DateState, EffectiveDates, Lifecycle
from bankintel.documents.pdf import PdfLimits, pdf_failure
from bankintel.documents.pdf_worker import parse_pdf
from bankintel.documents.validation import AcceptedInput
from scripts.evaluate_native_pdfs import annotations, load_fixture


def attempt_for(name: str) -> tuple[AcceptedInput, ExtractionAttempt]:
    case = next(case for case in annotations() if case.name == name)
    intake, content = load_fixture(case)
    result = parse_pdf(content, intake.manifest.version, PdfLimits())
    now = datetime.now(UTC)
    return intake, ExtractionAttempt(
        run_id=uuid4(),
        parser=EngineVersion(name="synthetic", version="1"),
        configuration=ExtractionConfiguration(pdf=PdfLimits()),
        started_at=now,
        completed_at=now,
        result=result,
    )


def test_expectations_preserve_legacy_fingerprint_and_validate_page_order() -> None:
    limits = PdfLimits()
    legacy = {"pdf": limits.model_dump(mode="json"), "ocr": None}
    encoded = json.dumps(legacy, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    configuration = ExtractionConfiguration.model_validate_json(encoded)
    assert configuration.sha256 == hashlib.sha256(encoded).hexdigest()
    assert configuration.model_dump(mode="json") == legacy
    changed = ExtractionConfiguration(pdf=limits, required_table_pages=(1, 3))
    assert changed.sha256 != configuration.sha256
    assert ExtractionConfiguration.model_validate_json(changed.model_dump_json()) == changed
    for pages in [(1, 1), (3, 1), (101,)]:
        with pytest.raises(ValidationError):
            ExtractionConfiguration(pdf=limits, required_table_pages=pages)


def test_plain_text_layout_and_a_supported_ruled_table_remain_complete() -> None:
    ordinary, text_attempt = attempt_for("circular")
    assert text_attempt.result.status == ExtractionStatus.COMPLETE
    assert enforce_table_expectations(text_attempt.result, ()) == text_attempt.result
    assert (
        evaluate_eligibility(
            ordinary.manifest, text_attempt, selected_run_id=text_attempt.run_id
        ).issue
        is None
    )

    intake, attempt = attempt_for("statement")
    table = next(block for block in attempt.result.blocks if block.table is not None)
    assert enforce_table_expectations(attempt.result, (table.source_page.page_number,)) == (
        attempt.result
    )
    assert evaluate_eligibility(
        intake.manifest, attempt, selected_run_id=attempt.run_id
    ).structured_tables == (table,)


def test_unsupported_structure_and_out_of_range_page_add_safe_review_reasons() -> None:
    intake, attempt = attempt_for("broken-grid")
    before = attempt.result
    result = enforce_table_expectations(before, (1, 100))
    assert result.status is ExtractionStatus.PARTIAL
    assert result.blocks == before.blocks
    assert {
        e.page_number for e in result.errors if e.code is ExtractionErrorCode.TABLE_REQUIRED
    } == {1, None}
    updated = attempt.model_copy(update={"result": result})
    assert (
        evaluate_eligibility(intake.manifest, updated, selected_run_id=updated.run_id).issue
        is EvidenceIssue.REVIEW_REQUIRED
    )
    reviewed = evaluate_eligibility(
        intake.manifest, updated, selected_run_id=updated.run_id, review_confirmed=True
    )
    assert reviewed.issue is None and reviewed.review_required
    assert reviewed.status is ExtractionStatus.PARTIAL and reviewed.structured_tables == ()
    assert QualityFlag.TABLE_STRUCTURE_UNCERTAIN in reviewed.flags
    assert reviewed.manifest.access == intake.manifest.access
    assert reviewed.manifest.version == intake.manifest.version
    assert reviewed.manifest.dates == intake.manifest.dates


def test_eligibility_uses_run_version_state_and_explicit_history() -> None:
    intake, attempt = attempt_for("circular")
    manifest = intake.manifest
    assert evaluate_eligibility(manifest, attempt, selected_run_id=None).issue is (
        EvidenceIssue.UNSELECTED_RUN
    )
    unrelated, _ = attempt_for("policy")
    assert (
        evaluate_eligibility(unrelated.manifest, attempt, selected_run_id=attempt.run_id).issue
        is EvidenceIssue.VERSION_MISMATCH
    )
    failed = pdf_failure(manifest.version, ExtractionErrorCode.INVALID_PDF)
    assert enforce_table_expectations(failed, (1,)) == failed
    assert (
        evaluate_eligibility(
            manifest,
            attempt.model_copy(update={"result": failed}),
            selected_run_id=attempt.run_id,
        ).issue
        is EvidenceIssue.FAILED_EXTRACTION
    )

    known = date(2020, 1, 1)
    end = date(2025, 1, 1)
    facts = EffectiveDates(
        published=DateFact(state=DateState.UNKNOWN),
        effective_from=DateFact(state=DateState.KNOWN, value=known),
        effective_until=DateFact(state=DateState.KNOWN, value=end),
    )
    older = manifest.model_copy(update={"lifecycle": Lifecycle.SUPERSEDED, "dates": facts})
    assert evaluate_eligibility(older, attempt, selected_run_id=attempt.run_id).issue is (
        EvidenceIssue.VERSION_OUTSIDE_SCOPE
    )
    assert (
        evaluate_eligibility(older, attempt, selected_run_id=attempt.run_id, as_of=known).issue
        is None
    )
    assert (
        evaluate_eligibility(older, attempt, selected_run_id=attempt.run_id, as_of=end).issue
        is EvidenceIssue.VERSION_OUTSIDE_SCOPE
    )
    withdrawn = older.model_copy(update={"lifecycle": Lifecycle.WITHDRAWN})
    assert (
        evaluate_eligibility(withdrawn, attempt, selected_run_id=attempt.run_id, as_of=known).issue
        is EvidenceIssue.VERSION_OUTSIDE_SCOPE
    )
    assert (
        evaluate_eligibility(manifest, attempt, selected_run_id=attempt.run_id, as_of=known).issue
        is EvidenceIssue.VERSION_OUTSIDE_SCOPE
    )


def test_reviewed_ocr_conflict_still_excludes_structured_financial_evidence() -> None:
    intake, attempt = attempt_for("statement")
    original = attempt.result
    page = original.pages[0].model_copy(update={"quality_flags": (QualityFlag.OCR_CONFLICT,)})
    result = original.model_copy(update={"pages": (page, *original.pages[1:])})
    assert enforce_table_expectations(result, (1,)).status is ExtractionStatus.PARTIAL
    decision = evaluate_eligibility(
        intake.manifest,
        attempt.model_copy(update={"result": result}),
        selected_run_id=attempt.run_id,
        review_confirmed=True,
    )
    assert decision.issue is None and decision.review_required
    assert decision.flags == frozenset({QualityFlag.OCR_CONFLICT})
    assert decision.structured_tables == ()
