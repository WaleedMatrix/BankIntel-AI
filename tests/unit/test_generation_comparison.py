"""Strict Task 306C context binding and local verification controls."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from bankintel.generation.contracts import Abstention, GenerationConfig, GenerationIssue
from scripts.evaluate_generation_bundle import verify_return
from scripts.freeze_generation_comparison import manifest
from scripts.generation_bundle import FixtureAuthority
from scripts.generation_exchange import (
    FACTORIAL,
    BoundCase,
    BoundDraftExport,
    Bundle,
    DraftExport,
    InputCase,
    digest,
    load,
    write,
)
from scripts.generation_fixtures import judgments
from scripts.generation_gpu import gpu_process_memory_mib
from scripts.provision_generation import registry
from scripts.run_generation_bundle import run
from tests.unit.test_generation_diagnostics import fixture_snapshot
from tests.unit.test_grounded_generation import FakeGenerator


def test_context_and_configuration_are_bound_before_local_verification(tmp_path: Path) -> None:
    snapshot = fixture_snapshot().model_copy(update={"format": "task306c-authority-v2"})
    bundle = FixtureAuthority().project(snapshot)
    model = registry().model("qwen")
    case = bundle.cases[0]
    row = BoundCase(
        id=case.id,
        mode=case.mode,
        context_sha256=digest(case),
        status="drafted",
        raw=FakeGenerator().raw,
        input_tokens=124,
        output_tokens=22,
    )
    declared = BoundDraftExport(
        bundle_sha256=digest(bundle),
        configuration_sha256=digest(bundle.configuration),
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
    target = tmp_path / "returned.json"
    write(target, declared)
    actual = load(target, BoundDraftExport)
    result = verify_return(snapshot, bundle, actual, expected_model="qwen")
    assert result["rows"][0]["verified_answer_correct"]
    for altered, message in (
        (actual.model_copy(update={"configuration_sha256": "b" * 64}), "configuration"),
        (actual.model_copy(update={"model_revision": "forged"}), "identity"),
        (
            actual.model_copy(
                update={
                    "rows": (
                        row.model_copy(
                            update={"context_sha256": "b" * 64},
                        ),
                    )
                }
            ),
            "context fingerprint",
        ),
        (
            actual.model_copy(update={"rows": (row.model_copy(update={"status": "failed"}),)}),
            "status",
        ),
        (actual.model_copy(update={"rows": (row, row)}), "execution cases"),
    ):
        with pytest.raises(ValueError, match=message):
            verify_return(snapshot, bundle, altered, expected_model="qwen")
    with pytest.raises(ValueError, match="configuration"):
        verify_return(snapshot, bundle, actual, expected_model="qwen-7b-gpu")
    failed = row.model_copy(
        update={"failure": GenerationIssue.OUTPUT_INVALID, "status": "failed"},
    )
    with pytest.raises(ValueError, match="status"):
        verify_return(
            snapshot, bundle, actual.model_copy(update={"rows": (failed,)}), expected_model="qwen"
        )
    safe_failure = failed.model_copy(update={"raw": None})
    rejected = verify_return(
        snapshot,
        bundle,
        actual.model_copy(update={"rows": (safe_failure,)}),
        expected_model="qwen",
    )
    assert rejected["modes"]["oracle"]["generation_failures"] == 1
    assert rejected["modes"]["oracle"]["incorrect_accepted_claims"] == 0
    legacy = DraftExport.model_validate(
        actual.model_dump(exclude={"configuration_sha256", "draft_schema", "rows", "format"})
        | {"rows": (row.model_dump(exclude={"context_sha256", "status"}),)}
    )
    with pytest.raises(ValueError, match="configuration"):
        verify_return(snapshot, bundle, legacy, expected_model="qwen")


def test_frozen_manifest_preserves_inventory_and_worker_approval(tmp_path: Path) -> None:
    public = tuple(q.id for q in judgments() if not q.internal)
    cases = tuple(
        InputCase(
            id=case, mode="retrieved", reason=Abstention.NONE_ELIGIBLE, messages=None, anchors={}
        )
        for case in public
    )
    original = Bundle(
        format=FACTORIAL,
        packing="baseline",
        packing_model_sha256="1" * 64,
        packing_template_sha256="2" * 64,
        authority_sha256="3" * 64,
        configuration=GenerationConfig(input_tokens=768),
        cases=cases,
    )
    requested = original.model_copy(update={"packing": "requested-only"})
    frozen = manifest(original, requested)
    assert len(public) == 62
    assert frozen["local_only_cases"] == ["internal-positive"]
    assert frozen["case_inventories"]["baseline"]["bundle_sha256"] == digest(original)
    assert frozen["case_inventories"]["baseline"]["contexts_sha256"][public[0]] == digest(cases[0])
    assert "references" not in original.model_dump() and "authority" not in original.model_dump()
    with pytest.raises(ValueError, match="paired corpus"):
        manifest(original, requested.model_copy(update={"cases": cases[::-1]}))
    with pytest.raises(ValueError, match="approved bundle digest"):
        run(original, "qwen", tmp_path, "0" * 64)
    with pytest.raises(ValueError, match="outside the frozen comparison"):
        run(original, "smollm", tmp_path, digest(original))


def test_gpu_placement_is_bound_to_worker_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "scripts.generation_gpu.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(stdout="503, 100\n601, 4210\n"),
    )
    assert gpu_process_memory_mib(601) == 4210
    with pytest.raises(RuntimeError, match="placement could not be verified"):
        gpu_process_memory_mib(725)
