"""Local scope reconstruction and approval for the synthetic evaluation corpus."""

from typing import Annotated, Literal

from pydantic import Field

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.documents.manifest import Lifecycle
from bankintel.generation.context import Assembled, messages
from bankintel.generation.contracts import Abstention, GenerationConfig, SourceId
from bankintel.generation.evidence import Fact, collect, question_slots
from bankintel.retrieval.rerank_contracts import Candidate
from scripts.evaluate_embeddings import _chunks
from scripts.generation_exchange import FACTORIAL, Anchor, Bundle, InputCase, Mode, Packing, digest
from scripts.generation_fixtures import PUBLIC, Question, evidence_cases, judgments


class Record(Contract):
    source: SourceId
    anchor: Anchor
    slot: tuple[Key, str]
    candidate: Candidate


class FrozenCase(Contract):
    id: Key
    mode: Mode
    reason: Abstention | None
    records: Annotated[tuple[Record, ...], Field(max_length=5)]


class Snapshot(Contract):
    format: Literal["task306b-authority-v1", "task306c-authority-v2"] = "task306b-authority-v1"
    packing: Packing = "requested-only"
    packing_model_sha256: Sha256
    packing_template_sha256: Sha256
    configuration: GenerationConfig
    cases: Annotated[tuple[FrozenCase, ...], Field(min_length=1, max_length=126)]


def anchor_for(fact: Fact, alias: str) -> Anchor:
    return Anchor(
        document=alias,
        version=fact.candidate.evidence.scope.version.version_id,
        block=fact.reference.block_index,
        page=fact.reference.page.page_number,
        span=fact.span,
        row=fact.row,
        column=fact.column,
    )


def freeze(
    question: Question, mode: Mode, assembled: Assembled, aliases: dict[str, str]
) -> FrozenCase:
    if question.internal:
        raise ValueError("Portable evaluation excludes Internal cases")
    records = (
        tuple(
            Record(
                source=key,
                anchor=anchor_for(fact, aliases[fact.candidate.parent_chunk_id]),
                slot=fact.slot,
                candidate=fact.candidate,
            )
            for key, fact in assembled.sources.items()
        )
        if not assembled.reason
        else ()
    )
    return FrozenCase(id=question.id, mode=mode, reason=assembled.reason, records=records)


class FixtureAuthority:
    """Reconstructs only original records that match the pinned public synthetic fixtures."""

    def __init__(self) -> None:
        self.questions = {q.id: q for q in judgments() if not q.internal}
        self.fixtures = {
            case.alias: case.fixture
            for case in evidence_cases()
            if case.fixture.record.manifest.access is PUBLIC
        }
        self.parents = {
            alias: {chunk.chunk_id for chunk in _chunks(fixture).payload.chunks}
            for alias, fixture in self.fixtures.items()
        }

    def facts(self, frozen: FrozenCase) -> dict[str, Fact]:
        question = self.questions.get(frozen.id)
        if question is None or (frozen.mode == "oracle" and not question.expected):
            raise ValueError("Case is outside the portable public synthetic catalog")
        if bool(frozen.records) == (frozen.reason is not None):
            raise ValueError("A portable case requires either evidence or a typed reason")
        slots = question_slots(question.text)
        facts: dict[str, Fact] = {}
        for i, record in enumerate(frozen.records, 1):
            if record.source != f"S{i}":
                raise ValueError("Portable source IDs are not canonical")
            fact = self._record(record, question)
            if frozen.mode == "oracle" and not any(
                ref.document == record.anchor.document for ref in question.expected
            ):
                raise ValueError("Oracle cites a document outside the independent reference")
            facts[record.source] = fact
        if facts and not set(slots).issubset(f.slot for f in facts.values()):
            raise ValueError("Portable source set omits requested support")
        for slot in slots:
            if len({fact.value for fact in facts.values() if fact.slot == slot}) > 1:
                raise ValueError("Conflicting evidence cannot be exported for inference")
        return facts

    def _record(self, record: Record, question: Question) -> Fact:
        fixture = self.fixtures.get(record.anchor.document)
        if fixture is None:
            raise ValueError("Candidate is outside the public synthetic fixture catalog")
        manifest = fixture.record.manifest
        scope = record.candidate.evidence.scope
        if (
            scope.lifecycle is Lifecycle.SUPERSEDED
            and question.historical != fixture.selection.as_of
        ):
            raise ValueError("Superseded evidence is outside the approved historical selection")
        if (
            scope.access is not PUBLIC
            or scope.provenance != manifest.provenance
            or scope.version != manifest.version
            or scope.artifact_sha256 != manifest.content_sha256
            or scope.extraction_run_id != fixture.attempt.run_id
            or scope.dates != manifest.dates
            or scope.lifecycle != manifest.lifecycle
            or scope.as_of != question.historical
            or record.candidate.parent_chunk_id not in self.parents[record.anchor.document]
        ):
            raise ValueError("Candidate does not match approved synthetic provenance and scope")
        blocks = fixture.attempt.result.blocks
        evidence = record.candidate.evidence
        for fragment in evidence.text:
            if fragment.source.block_index >= len(blocks):
                raise ValueError("Unknown portable source block")
            block = blocks[fragment.source.block_index]
            if (
                block.text is None
                or fragment.text != block.text[fragment.span.start : fragment.span.end]
                or block.source_page != fragment.source.page
                or block.section_path != fragment.source.section_path
            ):
                raise ValueError("Candidate text is not original synthetic evidence")
        if table := evidence.table:
            if table.source.block_index >= len(blocks):
                raise ValueError("Unknown portable table block")
            block = blocks[table.source.block_index]
            if (
                block.table != table.original
                or block.source_page != table.source.page
                or block.section_path != table.source.section_path
            ):
                raise ValueError("Candidate table is not original synthetic evidence")
        matching = [
            f
            for f in collect((record.candidate,), question_slots(question.text)).facts
            if f.slot == record.slot and anchor_for(f, record.anchor.document) == record.anchor
        ]
        if len(matching) != 1:
            raise ValueError("Portable reference cannot be reconstructed uniquely")
        # The body is reconstructed from validated original fragments and whole table rows.
        return matching[0]

    def project(self, snapshot: Snapshot) -> Bundle:
        cases = []
        seen: set[tuple[str, Mode]] = set()
        for frozen in snapshot.cases:
            key = frozen.id, frozen.mode
            if key in seen:
                raise ValueError("Duplicate portable case")
            seen.add(key)
            facts = self.facts(frozen)
            question = self.questions[frozen.id]
            prepared = (
                messages(question.text, question_slots(question.text), facts) if facts else None
            )
            if prepared is None:
                pair = None
            else:
                system, user = prepared
                pair = (system, user)
            cases.append(
                InputCase(
                    id=frozen.id,
                    mode=frozen.mode,
                    reason=frozen.reason,
                    messages=pair,
                    anchors={r.source: r.anchor for r in frozen.records},
                )
            )
        return Bundle(
            format=FACTORIAL
            if snapshot.format == "task306c-authority-v2"
            else "task306b-synthetic-inference-v1",
            packing=snapshot.packing,
            authority_sha256=digest(snapshot),
            configuration=snapshot.configuration,
            packing_model_sha256=snapshot.packing_model_sha256,
            packing_template_sha256=snapshot.packing_template_sha256,
            cases=tuple(cases),
        )


def approved(snapshot: Snapshot, *, authority_sha256: str, bundle_sha256: str) -> Bundle:
    if digest(snapshot) != authority_sha256:
        raise ValueError("The local authority snapshot does not match the approval")
    bundle = FixtureAuthority().project(snapshot)
    if digest(bundle) != bundle_sha256:
        raise ValueError("The exact bundle has no matching export approval")
    return bundle
