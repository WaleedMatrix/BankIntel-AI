"""Exercise banking attribution through disposable PostgreSQL and original PDFs."""

import hashlib
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.banking.calculation_engine import calculate_ratio
from bankintel.banking.evidence import (
    AttributedAmount,
    DocumentSource,
    attach_verified_claim,
    attach_verified_statement_cell,
)
from bankintel.banking.identity import Identity, RegulationVersion
from bankintel.banking.quantities import Amount, Currency
from bankintel.banking.ratio_contracts import (
    CalculationCode,
    StatementSelection,
    TrustedFinancialScope,
)
from bankintel.banking.ratio_formulas import FormulaId
from bankintel.banking.regulatory_contracts import ExtractionDisposition, RegulatoryAuthority
from bankintel.banking.regulatory_extraction import RegulatoryExtractionService
from bankintel.banking.statements import StatementField
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import ExtractionMethod, ExtractionStatus
from bankintel.documents.extraction_history import ExtractionConfiguration, ExtractionHistory
from bankintel.documents.ingestion_contracts import IngestionRequest, RetryPolicy
from bankintel.documents.ingestion_processor import IngestionProcessor, inspect_ocr
from bankintel.documents.ingestion_queue import IngestionQueue
from bankintel.documents.manifest import AccessClassification
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.validation import AcceptedInput, evaluate_manifest
from bankintel.generation.context import record_issue
from bankintel.generation.contracts import Abstention
from bankintel.generation.evidence import collect
from bankintel.generation.verification import parse, verify
from bankintel.retrieval.contracts import ChunkingConfiguration
from bankintel.retrieval.evidence import EvidenceSelection
from bankintel.retrieval.lexical_index import LexicalIndex
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    LexicalConfiguration,
    RetrievalError,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService
from scripts.banking_financial_corpus import attributed, financial_corpus
from scripts.banking_reference import DOCUMENT_CELLS, OCR_SPANS
from scripts.evaluate_banking_data import documents
from scripts.evaluate_final_rag import source_manifest
from scripts.final_rag_corpus import Document, pdf
from scripts.generate_pdf_fixtures import _pdf, _text
from tests.integration.test_document_persistence import (
    anyio_backend,
    catalog,
    engine_config,
    migrated_database,
    root,
    sessions,
    trusted_source,
)

pytestmark = [pytest.mark.database, pytest.mark.anyio]
_FIXTURES = (anyio_backend, catalog, engine_config, migrated_database, root, sessions)
PUBLIC, INTERNAL = AccessClassification.PUBLIC, AccessClassification.INTERNAL


async def test_regulatory_authority_requires_exact_persisted_scope(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    source = await catalog.register_source(trusted_source())
    doc = Document("regulatory-provenance", (("Synthetic rules",),), internal=True)
    phrase = "3.1(a) Banks must retain customer records for 5 years."
    content = _pdf([(_text(54, 650, phrase), False)])
    manifest = source_manifest(
        {**asdict(doc), "sha256": hashlib.sha256(content).hexdigest()}, source
    )
    (tmp_path / manifest.relative_path).write_bytes(content)
    intake = evaluate_manifest(
        manifest.model_dump_json().encode(), tmp_path, {source.source_id: source}, {}
    )
    assert isinstance(intake, AcceptedInput)
    configuration = ExtractionConfiguration(pdf=PdfLimits())
    queue = IngestionQueue(sessions, catalog)
    job = await queue.register_and_submit(
        intake,
        content,
        IngestionRequest(
            request_key="task403-source",
            version_id=manifest.version.version_id,
            configuration=configuration,
        ),
    )
    retry = RetryPolicy()
    claim = await queue.claim(uuid4(), timedelta(seconds=45), retry)
    assert claim is not None and claim.job.job_id == job.job_id
    processor = IngestionProcessor(catalog, inspect_ocr(OcrConfig()))
    await queue.finalize(claim, await processor.process(claim), retry)
    completed = await queue.get(job.job_id)
    assert completed is not None and completed.result_run_id is not None
    target = CandidateSelection(
        version_id=manifest.version.version_id, run_id=completed.result_run_id
    )
    scope = TrustedRetrievalScope(permitted_access=frozenset({INTERNAL}), targets=(target,))
    authority = RegulatoryAuthority(
        document=manifest.version,
        artifact_sha256=manifest.content_sha256,
        regulation=RegulationVersion(
            logical=Identity(kind="regulation", key="fixture-rules"), edition="v1"
        ),
        issuer="Fictional Cedar Supervisory Office",
        jurisdiction="fictional-north",
        document_type="regulation",
        review_ref="synthetic-pdf",
    )
    service = RegulatoryExtractionService(catalog, ExtractionHistory(sessions))
    (one,) = await service.extract(authority, scope, target)
    assert one.disposition is ExtractionDisposition.SUPPORTED
    assert one.temporal is not None and one.temporal.duration.value == 5
    assert one.provision.identifier == "3.1(a)" and one.provision.reference.page.page_number == 1
    assert one.provision.text == phrase
    assert await service.extract(authority, scope, target) == (one,)
    with pytest.raises(ValueError, match="regulatory_authority_mismatch"):
        await service.extract(
            authority, scope.model_copy(update={"permitted_access": frozenset({PUBLIC})}), target
        )
    with pytest.raises(ValueError, match="regulatory_scope_mismatch"):
        await service.extract(authority, scope, target.model_copy(update={"run_id": uuid4()}))


def _statement_pdf(subject: str) -> bytes:
    page = _text(54, 721, "Synthetic current assets statement", 18, bold=True)
    for y in (650, 621, 592):
        page += f"50 {y} m 570 {y} l S\n".encode()
    for x in (50, 265, 420, 570):
        page += f"{x} 592 m {x} 650 l S\n".encode()
    for x, label, value in (
        (56, "Entity", subject),
        (271, "Current Assets", "EUR 5,000.00"),
        (426, "Reporting Period", "FY-2026"),
    ):
        page += _text(x, 632, label, bold=True) + _text(x, 603, value)
    return _pdf([(page, False)])


async def test_banking_pdf_evidence(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    engine_config: OcrConfig,
) -> None:
    source = await catalog.register_source(trusted_source())
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    runtime = inspect_ocr(engine_config)
    assert runtime.issue is None
    processor = IngestionProcessor(catalog, runtime)
    queue = IngestionQueue(sessions, catalog)
    index = LexicalIndex(sessions, resolver)
    lexical = LexicalConfiguration()
    search = SearchConfiguration(method=SearchMethod.LEXICAL, lexical=lexical)
    backend = RetrievalService(sessions, resolver)
    scopes = {}
    customers, periods, statements, _ = financial_corpus()
    customer = customers[1]
    ratio_doc = Document(
        "ratio-cell",
        (("Synthetic current assets statement",),),
        table=(
            ("Entity", "Current Assets", "Reporting Period"),
            (customer.display_name, "EUR 5,000.00", "FY-2026"),
        ),
    )
    for doc in (*documents(), ratio_doc):
        content = _statement_pdf(customer.display_name) if doc == ratio_doc else pdf(doc)
        manifest = source_manifest(
            {**asdict(doc), "sha256": hashlib.sha256(content).hexdigest()}, source
        )
        (tmp_path / manifest.relative_path).write_bytes(content)
        accepted = evaluate_manifest(
            manifest.model_dump_json().encode(), tmp_path, {source.source_id: source}, {}
        )
        assert isinstance(accepted, AcceptedInput)
        config = ExtractionConfiguration(
            pdf=PdfLimits(), ocr=OcrLimits() if doc.mode == "ocr" else None
        )
        job = await queue.register_and_submit(
            accepted,
            content,
            IngestionRequest(
                request_key=f"task401-{doc.alias}",
                version_id=manifest.version.version_id,
                configuration=config,
            ),
        )
        claim = await queue.claim(uuid4(), timedelta(seconds=45), RetryPolicy())
        assert claim is not None and claim.job.job_id == job.job_id
        await queue.finalize(claim, await processor.process(claim), RetryPolicy())
        completed = await queue.get(job.job_id)
        assert completed is not None and completed.result_run_id is not None
        run = await history.get_run(completed.result_run_id)
        assert run is not None and run.result.status is ExtractionStatus.COMPLETE
        record = await catalog.get_version(manifest.version.version_id)
        assert record is not None and await catalog.read_verified_artifact(record) == content
        access = frozenset({INTERNAL if doc.internal else PUBLIC})
        selection = EvidenceSelection(
            version_id=manifest.version.version_id, run_id=run.run_id, permitted_access=access
        )
        generation = await index.publish(selection, ChunkingConfiguration(), lexical)
        target = CandidateSelection(
            version_id=selection.version_id,
            run_id=selection.run_id,
            lexical_generation_id=generation,
        )
        scopes[doc.alias] = TrustedRetrievalScope(permitted_access=access, targets=(target,))

    table_slot = (("marlow", "minimum balance"),)
    financial = scopes["financial"]
    ranked = await backend.search(SearchQuery(text="Marlow minimum balance"), financial, search)
    facts = collect(ranked.results, table_slot, table_required=True)
    assert record_issue(facts, table_slot) is None
    draft = parse('{"status":"answer","claims":[{"source":"S1","value":"GBP 2,501.25"}]}')
    claims, reason = verify(draft, table_slot, {"S1": facts.facts[0]})
    assert reason is None
    table = await attach_verified_claim(backend, financial, ranked.results, claims[0])
    cite = table.citation
    assert (
        cite.reference.page.page_number,
        cite.row,
        cite.column,
        cite.quote,
        table.unit,
        table.period_label,
    ) == DOCUMENT_CELLS["financial"]
    assert cite.reference.method is ExtractionMethod.NATIVE
    assert (cite.version_id, cite.run_id) == (
        financial.targets[0].version_id,
        financial.targets[0].run_id,
    )
    assert (
        table.access is PUBLIC
        and DocumentSource.model_validate_json(table.model_dump_json()) == table
    )
    structured = attributed("2501.25", Currency.GBP, "marlow-minimum-balance")
    assert AttributedAmount(
        amount=Amount(value=structured.amount.value, currency=Currency.GBP, original=cite.quote),
        evidence=table,
    ).amount.value == Decimal("2501.25")
    with pytest.raises(ValidationError, match="document_amount_mismatch"):
        AttributedAmount(
            amount=Amount(value=Decimal("2502.15"), currency=Currency.GBP, original=cite.quote),
            evidence=table,
        )
    with pytest.raises(ValidationError, match="invalid_evidence_reference"):
        DocumentSource.model_validate(
            {**table.model_dump(), "citation": cite.model_copy(update={"run_id": uuid4()})}
        )
    with pytest.raises(ValidationError, match="untrusted_table_cell"):
        DocumentSource.model_validate({**table.model_dump(), "value": "GBP 7,450.00"})
    with pytest.raises(ValueError, match="document_claim_mismatch"):
        await attach_verified_claim(
            backend,
            financial,
            ranked.results,
            claims[0].model_copy(update={"value": "GBP 2,502.15"}),
        )
    with pytest.raises(RetrievalError):
        await attach_verified_claim(backend, scopes["qualified"], ranked.results, claims[0])

    qualified = scopes["qualified"]
    blocked = await backend.search(SearchQuery(text="Marlow minimum balance"), qualified, search)
    assert (
        record_issue(collect(blocked.results, table_slot), table_slot) is Abstention.AMBIGUOUS_TABLE
    )
    with pytest.raises(ValueError, match="unresolved_document_evidence"):
        await attach_verified_claim(backend, qualified, blocked.results, claims[0])
    public_only = qualified.model_copy(update={"permitted_access": frozenset({PUBLIC})})
    assert not (
        await backend.search(SearchQuery(text="Marlow minimum balance"), public_only, search)
    ).results

    ocr = scopes["review-policy"]
    recognized = await backend.search(SearchQuery(text="marlow filing step"), ocr, search)
    slots = (("marlow", "filing step"),)
    facts = collect(recognized.results, slots)
    draft = parse('{"status":"answer","claims":[{"source":"S1","value":"file pilot records"}]}')
    claims, reason = verify(draft, slots, {"S1": facts.facts[0]})
    assert reason is None
    text_ref = await attach_verified_claim(backend, ocr, recognized.results, claims[0])
    assert text_ref.citation.quote == OCR_SPANS["review-policy"]
    assert text_ref.citation.reference.method is ExtractionMethod.OCR
    assert text_ref.citation.span is not None
    with pytest.raises(ValidationError, match="invalid_text_span"):
        DocumentSource.model_validate(
            {
                **text_ref.model_dump(),
                "citation": text_ref.citation.model_copy(update={"quote": "short"}),
            }
        )

    scoped_table = scopes["ratio-cell"]
    ranked = await backend.search(SearchQuery(text="current assets"), scoped_table, search)
    candidate = next(hit for hit in ranked.results if hit.evidence.table is not None)
    with pytest.raises(ValueError, match="statement_cell_unresolved"):
        await attach_verified_statement_cell(
            backend,
            scoped_table,
            candidate,
            subject="Wrong entity",
            field="current assets",
            period_label="FY-2026",
        )
    amount = await attach_verified_statement_cell(
        backend,
        scoped_table,
        candidate,
        subject=customer.display_name,
        field="current assets",
        period_label="FY-2026",
    )
    assert isinstance(amount.evidence, DocumentSource)
    assert amount.evidence.citation.reference.page.page_number == 1
    assert amount.evidence.citation.quote == "EUR 5,000.00"
    original = next(
        item
        for item in statements
        if item.customer == customer.identity and item.period == periods[1].identity
    )
    lines = tuple(
        line.model_copy(update={"value": amount})
        if line.field is StatementField.CURRENT_ASSETS
        else line
        for line in original.lines
        if line.field is not StatementField.NONCURRENT_ASSETS
    )
    selected = StatementSelection(
        statement=original.model_copy(update={"lines": lines}),
        period=periods[1],
        accounting_basis="standalone_commercial_v1",
    )
    access = frozenset({PUBLIC, INTERNAL})
    rejected = calculate_ratio(
        FormulaId.CURRENT, "v1", customer, selected, TrustedFinancialScope(access)
    )
    assert rejected.code is CalculationCode.EVIDENCE and not rejected.operands
    approved = TrustedFinancialScope(access, frozenset({selected.fingerprint}))
    ratio = calculate_ratio(FormulaId.CURRENT, "v1", customer, selected, approved)
    assert ratio.value == Decimal(2)
    assert ratio.access is INTERNAL
    assert ratio.operands[0].value == amount
