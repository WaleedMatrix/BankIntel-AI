import asyncio
import hashlib
import json
import subprocess
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.core.config import Settings, get_settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import (
    ArtifactError,
    ArtifactIssue,
    LocalArtifactStore,
    StoredArtifact,
)
from bankintel.documents.catalog import (
    DocumentCatalog,
    TrustedRightsDecision,
    VersionRecord,
    _version_values,
)
from bankintel.documents.extraction import (
    BlockType,
    ContentBlock,
    ExtractionError,
    ExtractionErrorCode,
    ExtractionMethod,
    ExtractionResult,
    ExtractionStatus,
    SourcePage,
)
from bankintel.documents.extraction_history import (
    EngineVersion,
    ExtractionAttempt,
    ExtractionConfiguration,
    ExtractionHistory,
    OcrVersion,
    _run_values,
)
from bankintel.documents.identity import DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import (
    AccessClassification,
    DateState,
    IngestionManifest,
    RightsStatus,
    SourceEntry,
    SourceKind,
)
from bankintel.documents.ocr import extract_with_ocr
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits
from bankintel.documents.pdf import PdfLimits, extract_pdf
from bankintel.documents.persistence import PersistenceError, PersistenceIssue
from bankintel.documents.persistence_schema import artifacts, pages, runs, versions
from bankintel.documents.validation import AcceptedInput, evaluate_manifest
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import canonical_json
from bankintel.retrieval.evidence import EvidencePreparation, EvidenceRejected, EvidenceSelection
from scripts import evaluate_native_pdfs, evaluate_ocr
from tests.integration.conftest import alembic_config

pytestmark = [pytest.mark.database, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, object]]:
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture(scope="module")
def migrated_database(database_settings: Settings) -> Settings:
    with pytest.MonkeyPatch.context() as patch:
        get_settings.cache_clear()
        try:
            command.upgrade(alembic_config(database_settings, patch), "head")
        finally:
            get_settings.cache_clear()
    return database_settings


@pytest.fixture
async def sessions(migrated_database: Settings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_database_engine(migrated_database)
    try:
        yield create_session_factory(engine)
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    with TemporaryDirectory(dir=tmp_path_factory.mktemp("document-persistence")) as temporary:
        yield Path(temporary)


@pytest.fixture
def catalog(sessions: async_sessionmaker[AsyncSession], root: Path) -> DocumentCatalog:
    return DocumentCatalog(sessions, LocalArtifactStore(root))


@pytest.fixture(scope="session")
def engine_config() -> OcrConfig:
    return OcrConfig.from_environment()


def trusted_source() -> SourceEntry:
    return SourceEntry(
        source_id=f"synthetic-{uuid4().hex}",
        institution="SYNTHETIC BankIntel Training Office",
        kind=SourceKind.SYNTHETIC,
    )


def admitted(
    source: SourceEntry,
    *,
    document: str | None = None,
    revision: str = "rev-1",
    content: bytes | None = None,
    supersedes: str | None = None,
    access: str = "internal",
    rights: dict[str, str] | None = None,
    dates: dict[str, object] | None = None,
    lifecycle: str = "active",
    title: str = "SYNTHETIC document",
    path: str = "synthetic.txt",
) -> tuple[AcceptedInput, bytes]:
    key = document or f"example-{uuid4().hex}"
    payload = content if content is not None else f"SYNTHETIC payload {key}".encode()
    na = {"state": "not_applicable"}
    manifest = IngestionManifest.model_validate_json(
        json.dumps(
            {
                "schema_version": 1,
                "version": {
                    "document": {"source_id": source.source_id, "document_key": key},
                    "version_key": revision,
                },
                "title": title,
                "institution": source.institution,
                "provenance": {
                    "kind": "synthetic",
                    "generator": "task204",
                    "generator_version": "1",
                    "created_at": "2026-01-01T00:00:00Z",
                },
                "access": access,
                "rights": rights or {"status": "unreviewed"},
                "dates": dates or {"published": na, "effective_from": na, "effective_until": na},
                "lifecycle": lifecycle,
                "supersedes": supersedes,
                "relative_path": path,
                "media_type": "text/plain",
                "content_sha256": hashlib.sha256(payload).hexdigest(),
            }
        )
    )
    return AcceptedInput(outcome="accepted", manifest=manifest), payload


async def register_fixture(catalog: DocumentCatalog) -> VersionRecord:
    source = await catalog.register_source(trusted_source())
    return await catalog.register_version(*admitted(source))


async def test_source_registry_idempotence_and_conflict(catalog: DocumentCatalog) -> None:
    entry = trusted_source()
    assert await catalog.get_source(entry.source_id) is None
    assert await catalog.register_source(entry) == entry
    assert await catalog.register_source(entry) == entry
    assert await catalog.get_source(entry.source_id) == entry
    changed = entry.model_copy(update={"institution": "SYNTHETIC other source"})
    with pytest.raises(PersistenceError, match="^source_conflict$"):
        await catalog.register_source(changed)
    assert await catalog.get_source(entry.source_id) == entry


async def test_intake_preserves_original_manifest_and_verified_bytes(
    catalog: DocumentCatalog,
) -> None:
    source = trusted_source()
    intake, content = admitted(source)
    identity = intake.manifest.version
    with pytest.raises(PersistenceError, match="^unknown_source$"):
        await catalog.register_version(intake, content)
    await catalog.register_source(source)
    wrong_source = AcceptedInput(
        outcome="accepted",
        manifest=intake.manifest.model_copy(update={"institution": "SYNTHETIC wrong"}),
    )
    with pytest.raises(PersistenceError, match="^source_mismatch$"):
        await catalog.register_version(wrong_source, content)
    assert await catalog.get_document(identity.document.document_id) is None
    recorded = await catalog.register_version(intake, content)
    assert recorded.manifest.model_dump_json() == intake.manifest.model_dump_json()
    assert recorded.artifact.size_bytes == len(content)
    assert recorded.accepted_at.tzinfo is UTC
    assert await catalog.get_document(identity.document.document_id) == identity.document
    assert await catalog.get_version(identity.version_id) == recorded
    assert await catalog.read_artifact(identity.version_id) == content
    with pytest.raises(PersistenceError, match="^version_not_found$"):
        await catalog.read_artifact("0" * 64)

    renamed = intake.manifest.model_copy(update={"relative_path": "renamed-synthetic.txt"})
    assert (
        await catalog.register_version(
            AcceptedInput(outcome="duplicate", manifest=renamed), content
        )
        == recorded
    )
    assert await catalog.version_history(identity.document.document_id) == (recorded,)


@pytest.mark.parametrize("field", ["title", "content_sha256"])
async def test_conflicting_version_is_rejected(catalog: DocumentCatalog, field: str) -> None:
    source = await catalog.register_source(trusted_source())
    intake, content = admitted(source)
    original = await catalog.register_version(intake, content)
    changed_content = content + b" SYNTHETIC other" if field == "content_sha256" else content
    update_value = (
        hashlib.sha256(changed_content).hexdigest()
        if field == "content_sha256"
        else "SYNTHETIC changed"
    )
    changed = AcceptedInput(
        outcome="accepted", manifest=intake.manifest.model_copy(update={field: update_value})
    )
    with pytest.raises(PersistenceError, match="^version_conflict$"):
        await catalog.register_version(changed, changed_content)
    assert await catalog.get_version(intake.manifest.version.version_id) == original


async def test_content_dedup_preserves_provenance_and_classification(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    first = await catalog.register_source(trusted_source())
    second = await catalog.register_source(trusted_source())
    content = f"SYNTHETIC shared bytes {uuid4().hex}".encode()
    internal = await catalog.register_version(*admitted(first, document="shared", content=content))
    public = await catalog.register_version(
        *admitted(second, document="shared", content=content, access="public")
    )
    third = await catalog.register_version(
        *admitted(first, document="other", content=content, access="public")
    )
    assert (
        len({record.manifest.version.document.document_id for record in (internal, public, third)})
        == 3
    )
    assert internal.artifact == public.artifact == third.artifact
    assert internal.manifest.access == "internal"
    assert public.manifest.access == third.manifest.access == "public"
    assert (
        internal.manifest.version.document.source_id != public.manifest.version.document.source_id
    )
    async with sessions() as session:
        assert (
            await session.scalars(
                select(artifacts.c.sha256).where(artifacts.c.sha256 == public.artifact.sha256)
            )
        ).all() == [public.artifact.sha256]


async def test_lineage_and_missing_predecessor(catalog: DocumentCatalog) -> None:
    source = await catalog.register_source(trusted_source())
    original = await catalog.register_version(*admitted(source))
    key = original.manifest.version.document.document_key
    revised, content = admitted(source, document=key, revision="rev-2", supersedes="rev-1")
    for bad in (
        revised.manifest.model_copy(update={"supersedes": "missing"}),
        revised.manifest.model_copy(update={"supersedes": None}),
        revised.manifest.model_copy(
            update={
                "version": revised.manifest.version.model_copy(
                    update={
                        "document": DocumentIdentity(
                            source_id=source.source_id, document_key="other"
                        )
                    }
                )
            }
        ),
    ):
        with pytest.raises(PersistenceError, match="^invalid_supersession$"):
            await catalog.register_version(AcceptedInput(outcome="accepted", manifest=bad), content)
    new = await catalog.register_version(revised, content)
    assert new.predecessor_id == original.manifest.version.version_id
    assert await catalog.successors(new.predecessor_id) == (new,)
    assert await catalog.version_history(new.manifest.version.document.document_id) == (
        original,
        new,
    )


@pytest.mark.parametrize("conflicting", [False, True])
async def test_concurrent_registration_uses_separate_database_transactions(
    catalog: DocumentCatalog, conflicting: bool
) -> None:
    source = await catalog.register_source(trusted_source())
    intake, content = admitted(source)
    competing = (
        AcceptedInput(
            outcome="accepted",
            manifest=intake.manifest.model_copy(update={"title": "SYNTHETIC contender"}),
        )
        if conflicting
        else intake
    )
    outcomes = await asyncio.gather(
        catalog.register_version(intake, content),
        catalog.register_version(competing, content),
        return_exceptions=True,
    )
    accepted = tuple(item for item in outcomes if isinstance(item, VersionRecord))
    errors = tuple(item for item in outcomes if isinstance(item, BaseException))
    if conflicting:
        assert len(accepted) == len(errors) == 1
        assert isinstance(errors[0], PersistenceError)
        assert errors[0].issue is PersistenceIssue.VERSION_CONFLICT
    else:
        assert len(accepted) == 2 and accepted[0] == accepted[1] and not errors
    assert await catalog.version_history(intake.manifest.version.document.document_id) == (
        accepted[0],
    )


async def test_filesystem_failure_rolls_back_registration(
    catalog: DocumentCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = await catalog.register_source(trusted_source())
    intake, data = admitted(entry)

    def broken(*args: object) -> StoredArtifact:
        raise ArtifactError(ArtifactIssue.IO)

    monkeypatch.setattr(LocalArtifactStore, "publish", broken)
    with pytest.raises(ArtifactError, match="^artifact_io$"):
        await catalog.register_version(intake, data)
    assert await catalog.get_document(intake.manifest.version.document.document_id) is None
    assert await catalog.get_version(intake.manifest.version.version_id) is None


async def test_database_error_after_publication_is_recoverable(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession], root: Path
) -> None:
    source = await catalog.register_source(trusted_source())
    intake, data = admitted(source, title="SYNTHETIC force DB failure")
    async with sessions.begin() as session:
        await session.execute(
            text("""
            CREATE FUNCTION task204_reject_fixture() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.title = 'SYNTHETIC force DB failure' THEN
                    RAISE EXCEPTION 'SYNTHETIC private driver diagnostic';
                END IF;
                RETURN NEW;
            END $$
        """)
        )
        await session.execute(
            text("""
            CREATE TRIGGER task204_fail_fixture BEFORE INSERT ON document_versions
            FOR EACH ROW EXECUTE FUNCTION task204_reject_fixture()
        """)
        )
    try:
        with pytest.raises(PersistenceError, match="^document_database_failure$"):
            await catalog.register_version(intake, data)
        assert await catalog.get_document(intake.manifest.version.document.document_id) is None
        assert await catalog.get_version(intake.manifest.version.version_id) is None
        assert intake.manifest.content_sha256 in await catalog.orphan_candidates()
        assert LocalArtifactStore(root).read(intake.manifest.content_sha256) == data
    finally:
        async with sessions.begin() as session:
            await session.execute(text("DROP TRIGGER task204_fail_fixture ON document_versions"))
            await session.execute(text("DROP FUNCTION task204_reject_fixture()"))
    accepted = await catalog.register_version(intake, data)
    assert accepted.artifact.sha256 not in await catalog.orphan_candidates()


async def test_corrupt_file_detected_on_read_and_replay(
    catalog: DocumentCatalog, root: Path
) -> None:
    source = await catalog.register_source(trusted_source())
    intake, data = admitted(source)
    record = await catalog.register_version(intake, data)
    digest = record.artifact.sha256
    location = root / digest[:2] / digest
    location.write_bytes(b"SYNTHETIC damaged artifact")
    try:
        with pytest.raises(ArtifactError, match="^artifact_integrity$"):
            await catalog.read_artifact(record.manifest.version.version_id)
        with pytest.raises(ArtifactError, match="^artifact_integrity$"):
            await catalog.register_version(intake, data)
        assert await catalog.get_version(record.manifest.version.version_id) == record
    finally:
        location.write_bytes(data)


async def test_trusted_rights_require_exact_latest_decision(catalog: DocumentCatalog) -> None:
    source = await catalog.register_source(trusted_source())
    shared = {"status": "approved", "decision_ref": "SYNTHETIC rights review"}
    record = await catalog.register_version(*admitted(source, access="public", rights=shared))
    identity = record.manifest.version
    assert not await catalog.allows_redistribution(identity.version_id)
    decision = TrustedRightsDecision(
        version=identity,
        content_sha256=record.artifact.sha256,
        decision_ref=shared["decision_ref"],
        reviewer_ref="SYNTHETIC policy owner",
        status=RightsStatus.APPROVED,
    )
    with pytest.raises(PersistenceError, match="^rights_mismatch$"):
        await catalog.record_trusted_decision(
            decision.model_copy(update={"content_sha256": "0" * 64})
        )
    first = await catalog.record_trusted_decision(decision)
    assert await catalog.record_trusted_decision(decision) == first
    assert await catalog.allows_redistribution(identity.version_id)
    with pytest.raises(PersistenceError, match="^rights_conflict$"):
        await catalog.record_trusted_decision(
            decision.model_copy(update={"reviewer_ref": "SYNTHETIC other"})
        )
    denied = decision.model_copy(
        update={"status": RightsStatus.DENIED, "decision_ref": "SYNTHETIC later denial"}
    )
    assert await catalog.record_trusted_decision(denied) > first
    assert await catalog.record_trusted_decision(decision) == first
    assert not await catalog.allows_redistribution(identity.version_id)
    unreviewed = await catalog.register_version(*admitted(source, access="public"))
    await catalog.record_trusted_decision(
        decision.model_copy(
            update={
                "version": unreviewed.manifest.version,
                "content_sha256": unreviewed.artifact.sha256,
            }
        )
    )
    assert not await catalog.allows_redistribution(unreviewed.manifest.version.version_id)
    assert not await catalog.allows_redistribution("0" * 64)


def declared(start: str | None, end: str | None, end_state: str = "known") -> dict[str, object]:
    return {
        "published": {"state": "unknown"},
        "effective_from": {"state": "known", "value": start} if start else {"state": "unknown"},
        "effective_until": {"state": end_state, "value": end},
    }


async def test_effective_date_candidates_are_conservative(catalog: DocumentCatalog) -> None:
    source = await catalog.register_source(trusted_source())
    first = await catalog.register_version(
        *admitted(source, dates=declared("2025-01-01", "2025-04-01"))
    )
    doc = first.manifest.version.document
    second = await catalog.register_version(
        *admitted(
            source,
            document=doc.document_key,
            revision="rev-2",
            supersedes="rev-1",
            dates=declared("2025-04-01", None, "not_applicable"),
        )
    )
    assert await catalog.effective_candidates(doc.document_id, date(2024, 12, 31)) == ()
    assert await catalog.effective_candidates(doc.document_id, date(2025, 3, 31)) == (first,)
    assert await catalog.effective_candidates(doc.document_id, date(2025, 4, 1)) == (second,)
    for dates, status in (
        (declared(None, None, "unknown"), "active"),
        (declared("2025-01-01", None, "unknown"), "active"),
        (declared("2025-01-01", None, "not_applicable"), "withdrawn"),
        (declared("2025-01-01", None, "not_applicable"), "superseded"),
    ):
        record = await catalog.register_version(*admitted(source, dates=dates, lifecycle=status))
        assert (
            await catalog.effective_candidates(
                record.manifest.version.document.document_id, date(2025, 5, 1)
            )
            == ()
        )
    assert first.manifest.dates.published.state == "unknown"
    assert second.manifest.dates.effective_until.state == "not_applicable"


def attempt_for(result: ExtractionResult, *, ocr: OcrVersion | None = None) -> ExtractionAttempt:
    started = datetime.now(UTC)
    return ExtractionAttempt(
        run_id=uuid4(),
        parser=EngineVersion(name="pdfplumber", version=version("pdfplumber")),
        ocr=ocr,
        configuration=ExtractionConfiguration(pdf=PdfLimits(), ocr=OcrLimits() if ocr else None),
        started_at=started,
        completed_at=started + timedelta(milliseconds=1),
        result=result,
    )


def real_ocr_version(config: OcrConfig) -> OcrVersion:
    assert config.availability_issue() is None, "Required OCR setup is unavailable"
    assert config.executable is not None and config.tessdata is not None
    engine = (
        subprocess.run(
            [str(config.executable), "--version"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        )
        .stdout.splitlines()[0]
        .split()[-1]
    )
    digest = hashlib.sha256((config.tessdata / "eng.traineddata").read_bytes()).hexdigest()
    return OcrVersion(name="tesseract", version=engine, language_data=f"eng:sha256:{digest}")


@pytest.mark.parametrize(
    ("case", "mode", "status"),
    [
        ("circular", "native", "complete"),
        ("statement", "native", "complete"),
        ("clean", "ocr", "complete"),
        ("multi", "ocr", "complete"),
        ("mixed", "native", "partial"),
        ("truncated", "native", "failed"),
        ("circular", "revision", "complete"),
    ],
)
async def test_exact_end_to_end_extraction_round_trip(
    case: str,
    mode: str,
    status: str,
    sessions: async_sessionmaker[AsyncSession],
    root: Path,
    engine_config: OcrConfig,
) -> None:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    if mode == "ocr":
        intake, data = evaluate_ocr.load_fixture(case)
    else:
        native_case = next(c for c in evaluate_native_pdfs.annotations() if c.name == case)
        intake, data = evaluate_native_pdfs.load_fixture(native_case)
    source = SourceEntry(
        source_id=intake.manifest.version.document.source_id,
        institution=intake.manifest.institution,
        kind=SourceKind.SYNTHETIC,
    )
    assert await catalog.register_source(source) == source
    record = await catalog.register_version(intake, data)
    if mode == "revision":
        original = record.manifest
        new_identity = DocumentVersionIdentity(
            document=original.version.document, version_key="fixture-2"
        )
        proposed = original.model_copy(
            update={"version": new_identity, "supersedes": original.version.version_key}
        )
        evaluated = evaluate_manifest(
            proposed.model_dump_json().encode(),
            evaluate_native_pdfs.ROOT,
            {source.source_id: source},
            {original.version: original},
        )
        assert isinstance(evaluated, AcceptedInput)
        intake = evaluated
        record = await catalog.register_version(intake, data)
        assert await catalog.successors(original.version.version_id) == (record,)

    engine = real_ocr_version(engine_config) if mode == "ocr" else None
    started = datetime.now(UTC)
    result = (
        await asyncio.to_thread(extract_with_ocr, intake, data, config=engine_config)
        if mode == "ocr"
        else await asyncio.to_thread(extract_pdf, intake, data)
    )
    assert result.status == status
    entry = attempt_for(result, ocr=engine).model_copy(update={"started_at": started})
    history = ExtractionHistory(sessions)
    assert await history.save(entry) == entry

    # These services open fresh sessions for independent reads.
    fresh_catalog = DocumentCatalog(sessions, LocalArtifactStore(root))
    fresh_history = ExtractionHistory(sessions)
    fetched = await fresh_history.get_run(entry.run_id)
    assert fetched is not None
    assert fetched.model_dump_json() == entry.model_dump_json()
    assert await fresh_history.ordered_blocks(entry.run_id) == result.blocks
    for assessment in result.pages:
        physical = await fresh_history.get_page(entry.run_id, assessment.page_number)
        assert physical is not None and physical.assessment == assessment
    assert await fresh_history.get_page(entry.run_id, 101) is None
    assert await fresh_catalog.get_version(record.manifest.version.version_id) == record
    assert await fresh_catalog.read_artifact(record.manifest.version.version_id) == data
    assert await fresh_catalog.register_version(intake, data) == record
    assert await history.save(entry) == entry

    if case == "statement":
        tables = [block.table for block in result.blocks if block.table is not None]
        assert len(tables) == 1
        assert tables[0].rows[2] == ("Adjustment", "(£12.30)", "")
        assert tables[0].footnotes
    if mode == "ocr":
        assert any(block.method == "ocr" and block.confidence is None for block in result.blocks)
        if case == "multi":
            assert any("layout_uncertain" in page.quality_flags for page in result.pages)

    if case == "circular" and mode == "native":
        second_result = await asyncio.to_thread(extract_pdf, intake, data)
        again = attempt_for(second_result)
        assert await history.save(again) == again
        summaries = await history.history(record.manifest.version.version_id)
        assert {summary.run_id for summary in summaries} == {entry.run_id, again.run_id}
        assert {summary.configuration_sha256 for summary in summaries} == {
            entry.configuration.sha256
        }
        assert await fresh_history.get_run(entry.run_id) == entry


async def test_run_replay_conflicts_and_sealed_rows(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    registered = await register_fixture(catalog)
    result = ExtractionResult(
        version=registered.manifest.version,
        page_count=1,
        status=ExtractionStatus.FAILED,
        blocks=(),
        errors=(ExtractionError(code=ExtractionErrorCode.NO_CONTENT),),
    )
    entry = attempt_for(result)
    history = ExtractionHistory(sessions)
    assert await history.get_run(entry.run_id) is None
    assert await asyncio.gather(history.save(entry), history.save(entry)) == [entry, entry]
    different = entry.model_copy(
        update={"parser": EngineVersion(name="synthetic", version="different")}
    )
    with pytest.raises(PersistenceError, match="^run_conflict$"):
        await history.save(different)
    page = await history.get_page(entry.run_id, 1)
    assert page is not None and page.assessment is None
    assert await history.ordered_blocks(entry.run_id) == ()


async def test_sql_rejects_late_children_and_unsealed_attempts(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    stored = await register_fixture(catalog)
    failed = ExtractionResult(
        version=stored.manifest.version,
        page_count=None,
        status=ExtractionStatus.FAILED,
        blocks=(),
        errors=(ExtractionError(code=ExtractionErrorCode.INVALID_PDF),),
    )
    entry = attempt_for(failed)
    history = ExtractionHistory(sessions)
    with pytest.raises(DBAPIError) as unsealed:
        async with sessions.begin() as session:
            await session.execute(insert(runs).values(**_run_values(entry)))
    assert getattr(unsealed.value.orig, "sqlstate", None) == "23514"
    assert await history.get_run(entry.run_id) is None
    assert await history.save(entry) == entry
    for mutation in (
        update(runs).where(runs.c.run_id == entry.run_id).values(parser_name="SYNTHETIC tamper"),
        insert(pages).values(run_id=entry.run_id, page_number=1),
        update(versions)
        .where(versions.c.version_id == stored.manifest.version.version_id)
        .values(title="SYNTHETIC tamper"),
    ):
        with pytest.raises(DBAPIError) as tamper:
            async with sessions.begin() as session:
                await session.execute(mutation)
        assert getattr(tamper.value.orig, "sqlstate", None) == "55000"
    assert await history.get_run(entry.run_id) == entry


async def test_sealed_complete_attempt_requires_blocks(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    registered = await register_fixture(catalog)
    result = ExtractionResult(
        version=registered.manifest.version,
        page_count=1,
        status=ExtractionStatus.COMPLETE,
        blocks=(
            ContentBlock(
                source_page=SourcePage(page_number=1),
                section_path=(),
                block_type=BlockType.PARAGRAPH,
                method=ExtractionMethod.MANUAL,
                text="SYNTHETIC preserved evidence",
            ),
        ),
        errors=(),
    )
    entry = attempt_for(result)
    with pytest.raises(DBAPIError) as incomplete:
        async with sessions.begin() as session:
            await session.execute(insert(runs).values(**_run_values(entry)))
            await session.execute(insert(pages).values(run_id=entry.run_id, page_number=1))
            await session.execute(
                update(runs).where(runs.c.run_id == entry.run_id).values(sealed=True)
            )
    assert getattr(incomplete.value.orig, "sqlstate", None) == "23514"
    history = ExtractionHistory(sessions)
    assert await history.get_run(entry.run_id) is None
    assert await history.save(entry) == entry


async def test_public_provenance_replay_retains_original_retrieval(
    catalog: DocumentCatalog,
) -> None:
    source = SourceEntry.model_validate_json(
        json.dumps(
            {
                "source_id": f"synthetic-public-{uuid4().hex}",
                "kind": "public",
                "institution": "SYNTHETIC Example Publisher",
                "public_origin": "https://publisher.example",
            }
        )
    )
    await catalog.register_source(source)
    staging, content = admitted(source, access="public")
    payload = staging.manifest.model_dump(mode="json")
    payload["provenance"] = {
        "kind": "public",
        "source_url": "https://publisher.example/Evidence?version=1",
        "retrieved_at": "2026-01-01T12:00:00+05:00",
    }
    original = await catalog.register_version(
        AcceptedInput(
            outcome="accepted", manifest=IngestionManifest.model_validate_json(json.dumps(payload))
        ),
        content,
    )
    payload["relative_path"] = "synthetic-renamed.txt"
    payload["provenance"]["retrieved_at"] = "2026-01-03T07:00:00Z"
    replayed = await catalog.register_version(
        AcceptedInput(
            outcome="accepted", manifest=IngestionManifest.model_validate_json(json.dumps(payload))
        ),
        content,
    )
    assert replayed == original
    assert (
        replayed.manifest.model_dump(mode="json")["provenance"]["retrieved_at"]
        == "2026-01-01T12:00:00+05:00"
    )
    assert not await catalog.allows_redistribution(original.manifest.version.version_id)


async def test_authoritative_lineage_and_indexes(
    catalog: DocumentCatalog, sessions: async_sessionmaker[AsyncSession]
) -> None:
    left = await register_fixture(catalog)
    right = await register_fixture(catalog)
    version_id = DocumentVersionIdentity(
        document=left.manifest.version.document, version_key="rev-2"
    )
    proposed = left.manifest.model_copy(update={"version": version_id, "supersedes": "rev-1"})
    with pytest.raises(DBAPIError) as cross:
        async with sessions.begin() as session:
            await session.execute(
                insert(versions).values(
                    **_version_values(proposed, right.manifest.version.version_id)
                )
            )
    assert getattr(cross.value.orig, "sqlstate", None) == "23503"
    assert await catalog.get_version(version_id.version_id) is None
    with pytest.raises(DBAPIError) as second_root:
        async with sessions.begin() as session:
            await session.execute(insert(versions).values(**_version_values(proposed, None)))
    assert getattr(second_root.value.orig, "sqlstate", None) == "23505"
    async with sessions() as session:
        indexes = set(
            (
                await session.scalars(
                    text("SELECT indexname FROM pg_indexes WHERE schemaname = current_schema()")
                )
            ).all()
        )
        assert {
            "uq_document_first_version",
            "ix_document_versions_lineage",
            "ix_document_versions_artifact",
            "ix_document_rights_latest",
            "ix_extraction_runs_history",
            "ix_extraction_blocks_page",
        } <= indexes


async def test_chunk_preparation_reconstructs_selected_accepted_run(
    catalog: DocumentCatalog,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    source = await catalog.register_source(trusted_source())
    dates: dict[str, object] = {
        "published": {"state": "unknown"},
        "effective_from": {"state": "known", "value": "2020-01-01"},
        "effective_until": {"state": "not_applicable"},
    }
    original = await catalog.register_version(*admitted(source, dates=dates))
    history = ExtractionHistory(sessions)
    stamp = datetime.now(UTC)

    def attempt_for(body: str) -> ExtractionAttempt:
        return ExtractionAttempt(
            run_id=uuid4(),
            started_at=stamp,
            completed_at=stamp,
            configuration=ExtractionConfiguration(pdf=PdfLimits()),
            parser=EngineVersion(name="synthetic-test", version="1"),
            result=ExtractionResult(
                version=original.manifest.version,
                page_count=2,
                status=ExtractionStatus.COMPLETE,
                blocks=(
                    ContentBlock(
                        source_page=SourcePage(page_number=1),
                        section_path=("Controls",),
                        block_type=BlockType.HEADING,
                        method=ExtractionMethod.NATIVE,
                        text="Controls",
                    ),
                    ContentBlock(
                        source_page=SourcePage(page_number=2),
                        section_path=("Controls",),
                        block_type=BlockType.PARAGRAPH,
                        method=ExtractionMethod.NATIVE,
                        text=body,
                    ),
                ),
                errors=(),
            ),
        )

    old_run = await history.save(attempt_for("Keep the approved control record."))
    new_run = await history.save(attempt_for("A distinct extraction requires explicit selection."))
    service = EvidencePreparation(catalog, ExtractionHistory(sessions))
    selection = EvidenceSelection(
        version_id=original.manifest.version.version_id,
        run_id=old_run.run_id,
        permitted_access=frozenset({AccessClassification.INTERNAL}),
    )
    selected = await service.prepare(selection)
    assert selected.result == old_run.result
    assert selected.scope.artifact_sha256 == original.artifact.sha256
    assert selected.scope.dates.published.state is DateState.UNKNOWN
    first = build_chunks(selected)
    assert [f.source.page.page_number for f in first.payload.chunks[0].payload.text] == [1, 2]
    assert first.payload.chunks[0].payload.text[1].text == "Keep the approved control record."
    assert canonical_json(build_chunks(await service.prepare(selection))) == canonical_json(first)
    other = await service.prepare(selection.model_copy(update={"run_id": new_run.run_id}))
    assert build_chunks(other).chunk_set_id != first.chunk_set_id

    successor_dates = {**dates, "effective_from": {"state": "known", "value": "2024-07-01"}}
    successor = await catalog.register_version(
        *admitted(
            source,
            document=original.manifest.version.document.document_key,
            revision="rev-2",
            supersedes="rev-1",
            dates=successor_dates,
        )
    )
    wrong_version = selection.model_copy(
        update={"version_id": successor.manifest.version.version_id}
    )
    with pytest.raises(EvidenceRejected, match="version_mismatch"):
        await service.prepare(wrong_version)
    with pytest.raises(EvidenceRejected, match="successor_applies"):
        await service.prepare(selection)
    before = selection.model_copy(update={"as_of": date(2024, 6, 30)})
    assert (await service.prepare(before)).result == old_run.result
    on_start = selection.model_copy(update={"as_of": date(2024, 7, 1)})
    with pytest.raises(EvidenceRejected, match="successor_applies"):
        await service.prepare(on_start)
    assert await history.get_run(old_run.run_id) == old_run
