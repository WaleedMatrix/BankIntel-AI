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

from bankintel.banking.evidence import AttributedAmount, DocumentSource, attach_verified_claim
from bankintel.banking.quantities import Amount, Currency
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
from scripts.banking_financial_corpus import attributed
from scripts.banking_reference import DOCUMENT_CELLS, OCR_SPANS
from scripts.evaluate_banking_data import documents
from scripts.evaluate_final_rag import source_manifest
from scripts.final_rag_corpus import pdf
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
    for doc in documents():
        content = pdf(doc)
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
