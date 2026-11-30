"""Synthetic fixtures and independently authored spans for the offline comparison."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import NAMESPACE_URL, uuid5

from bankintel.documents.artifact_store import StoredArtifact
from bankintel.documents.catalog import VersionRecord
from bankintel.documents.evidence_eligibility import EvidenceIssue
from bankintel.documents.extraction import (
    BlockType,
    BoundingRegion,
    ContentBlock,
    ExtractionError,
    ExtractionErrorCode,
    ExtractionMethod,
    ExtractionResult,
    ExtractionStatus,
    PageAssessment,
    PageContent,
    QualityFlag,
    SourcePage,
    Table,
)
from bankintel.documents.extraction_history import (
    EngineVersion,
    ExtractionAttempt,
    ExtractionConfiguration,
)
from bankintel.documents.identity import DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import (
    AccessClassification,
    DateFact,
    DateState,
    EffectiveDates,
    IngestionManifest,
    Lifecycle,
    RightsReview,
    RightsStatus,
    SyntheticProvenance,
)
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.pdf_worker import parse_pdf
from bankintel.retrieval.evidence import EvidenceSelection, PreparationIssue
from scripts.evaluate_native_pdfs import annotations, load_fixture

STAMP = datetime(2026, 1, 1, tzinfo=UTC)
UNKNOWN = DateFact(state=DateState.UNKNOWN)
OPEN = DateFact(state=DateState.NOT_APPLICABLE)
REGION = BoundingRegion(left=0.1, top=0.3, right=0.9, bottom=0.5)


@dataclass(frozen=True)
class GoldSpan:
    block: int
    start: int
    end: int


@dataclass(frozen=True)
class GoldBlock:
    page: int
    kind: BlockType
    section: tuple[str, ...]
    method: ExtractionMethod
    text: str | None
    table: Table | None


@dataclass(frozen=True)
class Fixture:
    name: str
    record: VersionRecord
    attempt: ExtractionAttempt
    selection: EvidenceSelection
    original: tuple[GoldBlock, ...]
    required_spans: tuple[tuple[GoldSpan, ...], ...]
    tables_allowed: bool
    expected_issue: EvidenceIssue | PreparationIssue | None = None


def text_block(
    text: str,
    page: int = 1,
    section: tuple[str, ...] = (),
    kind: BlockType = BlockType.PARAGRAPH,
    method: ExtractionMethod = ExtractionMethod.NATIVE,
    flags: tuple[QualityFlag, ...] = (),
) -> ContentBlock:
    return ContentBlock(
        source_page=SourcePage(page_number=page, region=REGION),
        section_path=section,
        block_type=kind,
        method=method,
        text=text,
        quality_flags=flags,
    )


def table_block(table: Table, flags: tuple[QualityFlag, ...] = ()) -> ContentBlock:
    return ContentBlock(
        source_page=SourcePage(page_number=1, region=REGION),
        section_path=("Capital",),
        block_type=BlockType.TABLE,
        method=ExtractionMethod.NATIVE,
        table=table,
        quality_flags=flags,
    )


def synthetic_bytes(blocks: tuple[ContentBlock, ...]) -> bytes:
    return "\n".join(block.model_dump_json() for block in blocks).encode("utf-8") or b"synthetic"


def fixture(
    name: str,
    blocks: tuple[ContentBlock, ...],
    requirements: tuple[tuple[tuple[int, str], ...], ...] = (),
    *,
    errors: tuple[ExtractionError, ...] = (),
    review_confirmed: bool = False,
    expected_issue: EvidenceIssue | PreparationIssue | None = None,
    document: str | None = None,
    revision: str = "rev-1",
    source: str = "synthetic-task301",
    access: AccessClassification = AccessClassification.INTERNAL,
    dates: EffectiveDates | None = None,
    lifecycle: Lifecycle = Lifecycle.ACTIVE,
    as_of: date | None = None,
) -> Fixture:
    version = DocumentVersionIdentity(
        document=DocumentIdentity(source_id=source, document_key=document or name),
        version_key=revision,
    )
    blob = synthetic_bytes(blocks)
    digest = hashlib.sha256(blob).hexdigest()
    manifest = IngestionManifest(
        schema_version=1,
        version=version,
        title=f"SYNTHETIC {name}",
        institution="SYNTHETIC BankIntel Training Office",
        provenance=SyntheticProvenance(
            kind="synthetic", generator="task301", generator_version="1", created_at=STAMP
        ),
        access=access,
        rights=RightsReview(status=RightsStatus.UNREVIEWED),
        dates=dates
        or EffectiveDates(published=UNKNOWN, effective_from=UNKNOWN, effective_until=UNKNOWN),
        lifecycle=lifecycle,
        supersedes="rev-1" if revision == "rev-2" else None,
        relative_path="synthetic.txt",
        media_type="text/plain",
        content_sha256=digest,
    )
    page_count = max((block.source_page.page_number for block in blocks), default=1)
    status = ExtractionStatus.COMPLETE
    if errors:
        status = ExtractionStatus.PARTIAL if blocks else ExtractionStatus.FAILED
    result = ExtractionResult(
        version=version,
        page_count=page_count,
        status=status,
        blocks=blocks,
        errors=errors,
        pages=tuple(
            PageAssessment(page_number=page, content=PageContent.NATIVE_TEXT, ocr_required=False)
            for page in range(1, page_count + 1)
        ),
    )
    return _case(
        name,
        VersionRecord(manifest, StoredArtifact(digest, len(blob)), STAMP, None),
        result,
        tuple(
            GoldBlock(
                block.source_page.page_number,
                block.block_type,
                block.section_path,
                block.method,
                block.text,
                block.table,
            )
            for block in blocks
        ),
        requirements,
        review_confirmed=review_confirmed,
        expected_issue=expected_issue,
        as_of=as_of,
    )


def _case(
    name: str,
    record: VersionRecord,
    result: ExtractionResult,
    original: tuple[GoldBlock, ...],
    requirements: tuple[tuple[tuple[int, str], ...], ...],
    *,
    review_confirmed: bool = False,
    expected_issue: EvidenceIssue | PreparationIssue | None = None,
    as_of: date | None = None,
) -> Fixture:
    run = ExtractionAttempt(
        run_id=uuid5(NAMESPACE_URL, f"bankintel.task301/{name}"),
        parser=EngineVersion(name="synthetic", version="1"),
        configuration=ExtractionConfiguration(pdf=PdfLimits()),
        started_at=STAMP,
        completed_at=STAMP,
        result=result,
    )
    selection = EvidenceSelection(
        version_id=record.manifest.version.version_id,
        run_id=run.run_id,
        permitted_access=frozenset({record.manifest.access}),
        as_of=as_of,
        review_confirmed=review_confirmed,
    )
    annotations_by_requirement = []
    for requirement in requirements:
        spans = []
        for index, phrase in requirement:
            text = original[index].text
            if text is None or text.count(phrase) != 1:
                raise ValueError(f"Synthetic annotation must identify a unique span in {name}")
            start = text.index(phrase)
            spans.append(GoldSpan(index, start, start + len(phrase)))
        annotations_by_requirement.append(tuple(spans))
    return Fixture(
        name,
        record,
        run,
        selection,
        original,
        tuple(annotations_by_requirement),
        not review_confirmed and expected_issue is None,
        expected_issue,
    )


def _phase2_table() -> Fixture:
    case = next(c for c in annotations() if c.name == "statement")
    accepted, content = load_fixture(case)
    manifest = accepted.manifest
    record = VersionRecord(
        manifest, StoredArtifact(manifest.content_sha256, len(content)), STAMP, None
    )
    result = parse_pdf(content, manifest.version, case.limits)
    return _case(
        "phase2-ruled-table",
        record,
        result,
        tuple(
            GoldBlock(
                block.page,
                block.type,
                block.section_path,
                ExtractionMethod.NATIVE,
                block.text,
                block.table,
            )
            for block in case.blocks
        ),
        (((2, "Synthetic illustrative figures only."),),),
    )


def corpus() -> tuple[Fixture, ...]:
    oversight = ("Operations", "Settlement oversight")
    escalation = ("Operations", "Escalation")
    p1 = "At each settlement cycle the operator records the reconciliation and retains the log. "
    p2 = "The control owner reviews each unresolved item against the exceptions procedure. "
    regulation = fixture(
        "regulatory-sections",
        (
            text_block("Operations", section=("Operations",), kind=BlockType.HEADING),
            text_block("Settlement oversight", section=oversight, kind=BlockType.HEADING),
            text_block(p1 * 12 + "Notify the duty manager within 30 minutes.", section=oversight),
            text_block("Retain the incident record for 90 days. " + p2 * 4, 2, oversight),
            text_block("Escalation", 2, escalation, BlockType.HEADING),
            text_block("1. Contact the assigned supervisor.", 2, escalation, BlockType.LIST_ITEM),
            text_block("2. Record the supervisor's decision.", 2, escalation, BlockType.LIST_ITEM),
            text_block("* The time limit starts at discovery.", 2, escalation),
            text_block("SYNTHETIC Operations Manual", 1, flags=(QualityFlag.RUNNING_HEADER,)),
            text_block("SYNTHETIC Operations Manual", 2, flags=(QualityFlag.RUNNING_HEADER,)),
            text_block("1 of 2", 1, flags=(QualityFlag.RUNNING_FOOTER,)),
            text_block("2 of 2", 2, flags=(QualityFlag.RUNNING_FOOTER,)),
        ),
        (
            (
                (2, "Notify the duty manager within 30 minutes."),
                (3, "Retain the incident record for 90 days."),
            ),
            ((5, "Contact the assigned supervisor."), (6, "Record the supervisor's decision.")),
            ((7, "The time limit starts at discovery."),),
        ),
    )
    hard_word = "X" * 8401
    long_text = (
        "Threshold: (£9,120.45).\n\n" + (p2 * 52) + hard_word + "\nThis suffix must survive."
    )
    oversized_text = fixture(
        "oversized-clause",
        (text_block(long_text, section=("Thresholds",)),),
        (((0, "(£9,120.45)"),), ((0, "This suffix must survive."),)),
    )
    table = Table(
        rows=(
            ("Reserve class", "Amount", "Note"),
            ("Restricted", "($1,250.25)", ""),
            *tuple((f"Tier {index}", f"€{index}.60", "case " * 18) for index in range(26)),
            ("Unsplit cell", "£15.20", "W" * 2301),
            ("Final tier", "-₹12.35", "*"),
        ),
        header_rows=1,
        footnotes=("* Synthetic scenario assumption.", "* Values are illustrative."),
    )
    financial = fixture("segmented-table", (table_block(table),))
    uncertain_blocks = (
        text_block("Native record confirms the approved limit.", section=("Limit",)),
        text_block(
            "OCR observed 45.00 54.00 without safe column labels.",
            2,
            ("Limit",),
            method=ExtractionMethod.OCR,
            flags=(QualityFlag.OCR_CONFLICT, QualityFlag.TABLE_STRUCTURE_UNCERTAIN),
        ),
        table_block(
            Table(rows=(("OCR column?", "54.00"),)), (QualityFlag.TABLE_STRUCTURE_UNCERTAIN,)
        ),
    )
    error = (ExtractionError(code=ExtractionErrorCode.TABLE_REQUIRED, page_number=2),)
    partial = fixture(
        "reviewed-partial",
        uncertain_blocks,
        (((1, "45.00 54.00"),),),
        errors=error,
        review_confirmed=True,
    )
    unreviewed = fixture(
        "unreviewed-partial",
        uncertain_blocks,
        errors=error,
        expected_issue=EvidenceIssue.REVIEW_REQUIRED,
    )
    old_dates = EffectiveDates(
        published=UNKNOWN,
        effective_from=DateFact(state=DateState.KNOWN, value=date(2020, 1, 1)),
        effective_until=DateFact(state=DateState.KNOWN, value=date(2024, 1, 1)),
    )
    policy_body = (text_block("Notify compliance before accepting a policy exception."),)
    prior = fixture(
        "policy-2020",
        policy_body,
        (((0, "Notify compliance"),),),
        document="exception-policy",
        lifecycle=Lifecycle.SUPERSEDED,
        dates=old_dates,
        as_of=date(2023, 7, 1),
    )
    current = fixture(
        "policy-current",
        policy_body,
        (((0, "Notify compliance"),),),
        document="exception-policy",
        revision="rev-2",
        access=AccessClassification.PUBLIC,
    )
    failed = fixture(
        "failed-document",
        (),
        errors=(ExtractionError(code=ExtractionErrorCode.INVALID_PDF),),
        expected_issue=EvidenceIssue.FAILED_EXTRACTION,
    )
    return (
        regulation,
        oversized_text,
        financial,
        _phase2_table(),
        partial,
        unreviewed,
        prior,
        current,
        failed,
    )
