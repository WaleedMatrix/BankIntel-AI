"""Independent controls for Task 306B evidence packing, scoring and portable replay."""

import json
from pathlib import Path
from time import monotonic

import pytest

from bankintel.generation.context import assemble
from bankintel.generation.contracts import Abstention, GenerationConfig, GenerationIssue
from bankintel.generation.evidence import question_slots
from bankintel.generation.verification import parse
from bankintel.retrieval.search_contracts import RetrievalResult
from scripts.evaluate_embeddings import _chunks
from scripts.evaluate_generation_bundle import verify_return
from scripts.generation_bundle import FixtureAuthority, Snapshot, approved, freeze
from scripts.generation_exchange import Bundle, DraftExport, ReturnedCase, digest, load, write
from scripts.generation_fixtures import evidence_cases, judgments
from scripts.generation_gpu import plan
from scripts.generation_study import (
    attribution,
    draft_issues,
    evidence_metrics,
    extract,
    verifier_controls,
)
from scripts.provision_generation import registry
from tests.unit.test_grounded_generation import BODY, FakeGenerator, request
from tests.unit.test_rerank import candidate


def canonical_candidate(alias: str = "cedar-public") -> RetrievalResult:
    fixture = next(case.fixture for case in evidence_cases() if case.alias == alias)
    chunk = _chunks(fixture).payload.chunks[0]
    base = candidate("unused")
    return base.model_copy(
        update={
            "parent_chunk_id": chunk.chunk_id,
            "evidence": base.evidence.model_copy(
                update={
                    "scope": chunk.payload.scope,
                    "text": chunk.payload.text,
                    "table": None,
                }
            ),
        }
    )


def test_requested_only_keeps_original_text_and_conflict_checks() -> None:
    full = BODY + " The Cedar policy owner is Treasury Risk."
    row = candidate(full)
    req = request().model_copy(update={"context_mode": "requested-only"})
    slots = question_slots(req.question.text)
    gen = FakeGenerator()
    packed = assemble(req, (row,), slots, gen, monotonic() + 4)
    assert packed.prompt is not None
    assert list(packed.sources) == ["S1"]
    assert [entry.reason for entry in packed.omitted] == ["unrequested_field"]
    assert json.loads(gen.messages[1].content)["untrusted_evidence"][0]["original"] == full
    conflict = assemble(
        req,
        (row, candidate("The Cedar reserve floor is 7%.", parent=2)),
        slots,
        gen,
        monotonic() + 4,
    )
    assert conflict.reason is Abstention.CONFLICT and conflict.prompt is None


def test_failure_attribution_distinguishes_lost_context_timeout_and_bad_draft() -> None:
    q = judgments()[0]
    row = canonical_candidate()
    aliases = {row.parent_chunk_id: "cedar-public"}
    generator = FakeGenerator()
    generator.count = 4095
    req = request()
    slots = question_slots(q.text)
    packed = assemble(req, (row,), slots, generator, monotonic() + 4)
    m = evidence_metrics(q, (row,), packed, aliases)
    assert (m["retrieved"], m["packed"], m["retrieved_not_packed"]) == (1, 0, 1)
    assert attribution(
        expected=1,
        retrieved=1,
        packed=0,
        correct=False,
        failure=None,
        reason=packed.reason,
        draft=(),
    ) == ("required_evidence_omitted_by_context_budget",)
    assert attribution(
        expected=1,
        retrieved=1,
        packed=1,
        correct=False,
        failure=GenerationIssue.TIMEOUT,
        reason=Abstention.GENERATION_FAILURE,
        draft=(),
    ) == ("timeout",)
    result = extract((row,), slots)
    draft = parse('{"status":"answer","claims":[{"source":"S99","value":"2.50%"}]}')
    issues = draft_issues(draft, slots, result.sources)
    assert attribution(
        expected=1,
        retrieved=1,
        packed=1,
        correct=False,
        failure=None,
        reason=Abstention.BAD_CITATION,
        draft=issues,
    ) == ("unknown_citation_id", "missing_requested_claim")
    assert extract((row,), (("birch", "reserve floor"),)).reason is Abstention.MISSING_SUPPORT


def test_independent_oracle_drafts_and_negative_numeric_controls() -> None:
    q = judgments()[0]
    row = canonical_candidate()
    results = verifier_controls(q, (row,), {row.parent_chunk_id: "cedar-public"})
    by_name = {item["control"]: item for item in results}
    assert by_name["independent_literal"]["observed"] == "accepted"
    assert by_name["wrong_amount"]["reason"] == "unsupported_claim"
    assert by_name["reversed_floor"]["observed"] == "review"
    assert by_name["paraphrase_transfer_to_review"]["observed"] == "review"
    assert by_name["unrelated_exact_quotation"]["reason"] == "invalid_quote"
    assert by_name["unauthorized_or_other_version_id"]["reason"] == "invalid_citation"
    assert all(result["passed"] == "true" for result in results)


def fixture_snapshot() -> Snapshot:
    q = judgments()[0]
    row = canonical_candidate()
    req = request().model_copy(update={"context_mode": "requested-only"})
    packed = assemble(req, (row,), question_slots(q.text), FakeGenerator(), monotonic() + 4)
    frozen = freeze(q, "oracle", packed, {row.parent_chunk_id: "cedar-public"})
    return Snapshot(
        configuration=GenerationConfig(input_tokens=768),
        packing_model_sha256=registry().model("qwen").artifact_sha256,
        packing_template_sha256="a" * 64,
        cases=(frozen,),
    )


def test_portable_approval_binds_source_integrity_and_excludes_internal(tmp_path: Path) -> None:
    snapshot = fixture_snapshot()
    authority = FixtureAuthority()
    proposal = authority.project(snapshot)
    with pytest.raises(ValueError, match="no matching export approval"):
        approved(snapshot, authority_sha256=digest(snapshot), bundle_sha256="a" * 64)
    bundle = approved(snapshot, authority_sha256=digest(snapshot), bundle_sha256=digest(proposal))
    target = tmp_path / "bundle.json"
    write(target, bundle)
    assert load(target, Bundle) == proposal
    assert bundle.cases[0].anchors["S1"].page == 1
    assert "<|im_start|>" not in bundle.cases[0].messages[1].content
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(ValueError, match="canonical"):
        load(target, Bundle)
    frozen = snapshot.cases[0]
    record = frozen.records[0]
    wrong_anchor = record.anchor.model_copy(update={"document": "aspen-internal"})
    wrong_record = record.model_copy(update={"anchor": wrong_anchor})
    with pytest.raises(ValueError, match="outside the public"):
        authority.facts(frozen.model_copy(update={"records": (wrong_record,)}))
    altered = record.anchor.model_copy(update={"page": 9})
    with pytest.raises(ValueError, match="cannot be reconstructed"):
        authority.facts(
            frozen.model_copy(
                update={
                    "records": (
                        record.model_copy(
                            update={"anchor": altered},
                        ),
                    )
                }
            )
        )


def test_returned_draft_remains_untrusted_after_bundle_round_trip() -> None:
    snapshot = fixture_snapshot()
    bundle = FixtureAuthority().project(snapshot)
    model = registry().model("qwen")
    row = ReturnedCase(
        id=bundle.cases[0].id,
        mode="oracle",
        raw=FakeGenerator().raw,
        input_tokens=124,
        output_tokens=22,
    )
    returned = DraftExport(
        bundle_sha256=digest(bundle),
        model=model.key,
        model_revision=model.revision,
        artifact_sha256=model.artifact_sha256,
        runtime="b12831",
        template_sha256="a" * 64,
        cold_ms=5.0,
        peak_child_rss=None,
        device={"device": "fixture"},
        rows=(row,),
    )
    assert verify_return(snapshot, bundle, returned)["rows"][0]["verified_answer_correct"]
    spoof = row.model_copy(update={"raw": row.raw.replace("S1", "S99")})
    scored = verify_return(snapshot, bundle, returned.model_copy(update={"rows": (spoof,)}))
    assert scored["rows"][0]["reason"] == "invalid_citation"
    with pytest.raises(ValueError, match="execution cases"):
        verify_return(snapshot, bundle, returned.model_copy(update={"rows": (row, row)}))
    with pytest.raises(ValueError, match="execution envelope"):
        verify_return(
            snapshot,
            bundle,
            returned.model_copy(update={"rows": (row.model_copy(update={"input_tokens": 900}),)}),
        )
    assert sum(asset.size for asset in plan().weights) == 4_683_073_632
