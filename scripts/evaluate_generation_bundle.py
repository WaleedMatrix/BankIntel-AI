"""Prepare, approve and verify a synthetic-only generation bundle."""

import argparse
import asyncio
import json
import statistics
from pathlib import Path
from typing import Any

from bankintel.generation.contracts import GenerationConfig, GenerationError, GenerationIssue
from bankintel.generation.evidence import question_slots
from bankintel.generation.runtime import open_local
from bankintel.generation.verification import parse, verify
from scripts.diagnose_generation import pack, request_for, study_source
from scripts.generation_bundle import FixtureAuthority, FrozenCase, Snapshot, approved, freeze
from scripts.generation_exchange import (
    FACTORIAL,
    BoundDraftExport,
    Bundle,
    DraftExport,
    Mode,
    digest,
    load,
    write,
)
from scripts.generation_gpu import plan
from scripts.generation_study import draft_issues, reference_in_fact
from scripts.provision_generation import registry


async def prepare(args: argparse.Namespace) -> Snapshot:
    authority = FixtureAuthority()
    selected = set(args.case or authority.questions)
    if not selected.issubset(authority.questions):
        raise ValueError("The bundle can only contain listed Public synthetic cases")
    result: list[FrozenCase] = []
    pins = registry()
    async with study_source(args.embedding_root, args.artifact_root) as study:
        with open_local(pins.model(args.model), pins.runtime(), args.model_root) as local:
            for question in authority.questions.values():
                if question.id not in selected:
                    continue
                req = request_for(question, args.packing)
                modes: tuple[Mode, ...] = (
                    ("retrieved", "oracle") if question.expected else ("retrieved",)
                )
                if args.retrieved_only:
                    modes = ("retrieved",)
                for mode in modes:
                    scope, candidates = await study.retrieve(req, question, oracle=mode == "oracle")
                    assembled = pack(req, candidates, local)
                    await study.check(scope, candidates)
                    result.append(freeze(question, mode, assembled, study.aliases))
            snapshot = Snapshot(
                format="task306c-authority-v2"
                if args.retrieved_only or args.packing == "baseline"
                else "task306b-authority-v1",
                packing=args.packing,
                configuration=GenerationConfig(input_tokens=768),
                packing_model_sha256=local.model.artifact_sha256,
                packing_template_sha256=local.template_sha256,
                cases=tuple(result),
            )
    authority.project(snapshot)
    return snapshot


def verify_return(
    snapshot: Snapshot, bundle: Bundle, returned: DraftExport, *, expected_model: str | None = None
) -> dict[str, Any]:
    if returned.bundle_sha256 != digest(bundle) or bundle.authority_sha256 != digest(snapshot):
        raise ValueError("Returned draft provenance does not match the approved input")
    if returned.model == "qwen-7b-gpu":
        pinned = plan()
        expected_revision, expected_hash = pinned.revision, digest(pinned)
    else:
        cpu = registry().model(returned.model)
        expected_revision, expected_hash = cpu.revision, cpu.artifact_sha256
    if (returned.model_revision, returned.artifact_sha256, returned.runtime) != (
        expected_revision,
        expected_hash,
        "b12831",
    ):
        raise ValueError("Returned model identity is outside the reproducibility manifest")
    if bundle.format == FACTORIAL:
        if (
            not isinstance(returned, BoundDraftExport)
            or returned.format != "task306c-returned-drafts-v2"
            or expected_model not in {"qwen", "qwen-7b-gpu"}
            or returned.model != expected_model
            or returned.configuration_sha256 != digest(bundle.configuration)
        ):
            raise ValueError("Returned comparison configuration is not approved")
        for case, row in zip(bundle.cases, returned.rows, strict=False):
            status = "skipped" if row.skipped else "failed" if row.failure else "drafted"
            if (
                row.context_sha256 != digest(case)
                or row.status != status
                or (row.failure is not None and row.raw is not None)
            ):
                raise ValueError("Returned context fingerprint or status does not match")
    elif returned.format != "task306b-returned-drafts-v1":
        raise ValueError("Returned wire format does not match the approved bundle")
    keys = [(case.id, case.mode) for case in snapshot.cases]
    if keys != [(row.id, row.mode) for row in returned.rows]:
        raise ValueError("Missing, extra, reordered or duplicate execution cases")
    authority = FixtureAuthority()
    if authority.project(snapshot) != bundle:
        raise ValueError("Bundle does not match the local reconstructed authority")
    results = []
    for frozen, source, got in zip(snapshot.cases, bundle.cases, returned.rows, strict=True):
        if (
            got.skipped != (source.messages is None)
            or (got.skipped and (got.raw or got.failure or got.input_tokens or got.output_tokens))
            or (got.raw is not None and got.failure not in {None, GenerationIssue.OUTPUT_INVALID})
            or (got.raw is None and got.failure is None and not got.skipped)
            or (
                got.raw is not None
                and not 0 < got.input_tokens <= bundle.configuration.input_tokens
            )
            or (got.raw is not None and not got.output_tokens)
            or got.output_tokens > bundle.configuration.output_tokens
        ):
            raise ValueError("Returned draft violates its execution envelope")
        question = authority.questions[frozen.id]
        facts = authority.facts(frozen)
        slots = question_slots(question.text)
        issues: tuple[str, ...] = ()
        accepted: set[str] = set()
        raw_claims = raw_valid = raw_correct = numeric_correct = 0
        citation_correct = surplus = unsupported = 0
        supported: set[tuple[str, str]] = set()
        reason = str(frozen.reason or got.failure or "")
        if got.raw is not None:
            try:
                draft = parse(got.raw)
            except GenerationError:
                reason = "output_invalid"
            else:
                if got.failure is not None:
                    raise ValueError("Valid draft conflicts with declared worker failure")
                issues = draft_issues(draft, slots, facts)
                raw_claims = len(draft.claims)
                raw_valid = sum(claim.source in facts for claim in draft.claims)
                seen: set[tuple[str, str]] = set()
                for claim in draft.claims:
                    fact = facts.get(claim.source)
                    if fact is None:
                        unsupported += 1
                        continue
                    alias = source.anchors[claim.source].document
                    correct_source = any(
                        reference_in_fact(ref, fact, {fact.candidate.parent_chunk_id: alias})
                        for ref in question.expected
                    )
                    extra = fact.slot not in slots or fact.slot in seen
                    citation_correct += correct_source
                    surplus += extra
                    seen.add(fact.slot)
                    if (
                        correct_source
                        and not extra
                        and claim.value == fact.value
                        and (claim.quote is None or claim.quote == fact.quote)
                    ):
                        supported.add(fact.slot)
                    else:
                        unsupported += 1
                raw_correct = len(supported)
                claims, problem = verify(draft, slots, facts)
                reason = str(problem or "")
                accepted = {claim.citation.source_id for claim in claims}
        matched = set()
        for key in accepted:
            f = facts[key]
            aliases = {f.candidate.parent_chunk_id: source.anchors[key].document}
            if any(reference_in_fact(ref, f, aliases) for ref in question.expected):
                matched.add(f.slot)
                numeric_correct += f.slot[1] in {
                    "minimum balance",
                    "reserve floor",
                    "review deadline",
                }
        results.append(
            {
                "id": got.id,
                "mode": got.mode,
                "reason": reason,
                "issues": issues,
                "expected": len(question.expected),
                "expected_numeric": sum(
                    ref.field in {"minimum balance", "reserve floor", "review deadline"}
                    for ref in question.expected
                ),
                "skipped": got.skipped,
                "accepted": len(accepted),
                "correct_accepted_claims": len(matched),
                "correct_numeric_claims": numeric_correct,
                "incorrect_accepted_claims": len(accepted) - len(matched),
                "raw_claims": raw_claims,
                "raw_valid_citations": raw_valid,
                "raw_correct_citations": citation_correct,
                "raw_correct_claims": raw_correct,
                "surplus_claims": surplus,
                "unsupported_claims": unsupported,
                "correct_incomplete_draft": 0 < raw_correct == raw_claims < len(question.expected),
                "worker_failure": got.failure,
                "valid_draft": got.raw is not None and reason != "output_invalid",
                "raw_correct_answer": bool(question.expected)
                and raw_claims == raw_correct == len(question.expected),
                "verified_answer_correct": bool(question.expected)
                and len(accepted) == len(matched) == len(question.expected),
                "input_tokens": got.input_tokens,
                "output_tokens": got.output_tokens,
                "prompt_ms": got.prompt_ms,
                "inference_ms": got.inference_ms,
                "elapsed_ms": got.elapsed_ms,
                "out_of_scope_accepted": 0,
            }
        )
    return {
        "bundle_sha256": returned.bundle_sha256,
        "worker": returned.model_dump(mode="json", exclude={"rows"}),
        "modes": {
            mode: mode_metrics([row for row in results if row["mode"] == mode])
            for mode in dict.fromkeys(row["mode"] for row in results)
        },
        "rows": results,
    }


def mode_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    attempted = [row for row in rows if not row["skipped"]]
    decoded = [row for row in attempted if row["inference_ms"] > row["prompt_ms"]]
    return {
        "cases": len(rows),
        "answerable": sum(bool(row["expected"]) for row in rows),
        "attempted": len(attempted),
        "answerable_attempted": sum(bool(row["expected"]) for row in attempted),
        "unanswerable_attempted": sum(not row["expected"] for row in attempted),
        "generation_failures": sum(row["worker_failure"] is not None for row in attempted),
        "model_abstentions_on_answerable": sum(
            bool(row["expected"]) and row["reason"] == "model_abstained" for row in attempted
        ),
        "unanswerable": sum(not row["expected"] for row in rows),
        "unanswerable_abstentions": sum(
            not row["expected"] and not row["accepted"] for row in rows
        ),
        "timeouts": sum(row["reason"] == "timeout" for row in attempted),
        "median_elapsed_ms": statistics.median(row["elapsed_ms"] for row in attempted)
        if attempted
        else None,
        "decode_tokens_per_second": (
            1000
            * sum(row["output_tokens"] for row in decoded)
            / sum(row["inference_ms"] - row["prompt_ms"] for row in decoded)
        )
        if decoded
        else None,
        **{
            key: sum(row[key] for row in rows)
            for key in (
                "expected",
                "expected_numeric",
                "valid_draft",
                "raw_correct_answer",
                "verified_answer_correct",
                "raw_claims",
                "raw_valid_citations",
                "raw_correct_citations",
                "raw_correct_claims",
                "surplus_claims",
                "unsupported_claims",
                "correct_incomplete_draft",
                "input_tokens",
                "output_tokens",
                "correct_accepted_claims",
                "correct_numeric_claims",
                "incorrect_accepted_claims",
                "out_of_scope_accepted",
            )
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    stages = parser.add_subparsers(dest="stage", required=True)
    prep = stages.add_parser("prepare")
    prep.add_argument("--model", choices=("qwen", "smollm"), default="qwen")
    prep.add_argument("--packing", choices=("baseline", "requested-only"), default="requested-only")
    prep.add_argument("--retrieved-only", action="store_true")
    prep.add_argument("--model-root", type=Path, default=Path("models/task306"))
    prep.add_argument("--embedding-root", type=Path, default=Path("models/task302"))
    prep.add_argument("--artifact-root", type=Path, required=True)
    prep.add_argument("--snapshot", type=Path, required=True)
    prep.add_argument("--case", action="append")
    review = stages.add_parser("review")
    review.add_argument("--snapshot", type=Path, required=True)
    for action in ("export", "verify"):
        command = stages.add_parser(action)
        command.add_argument("--snapshot", type=Path, required=True)
        command.add_argument("--approved-authority-sha256", required=True)
        command.add_argument("--approved-bundle-sha256", required=True)
        command.add_argument("--output", type=Path, required=True)
        if action == "verify":
            command.add_argument("--drafts", type=Path, required=True)
            command.add_argument("--expected-model", choices=("qwen", "qwen-7b-gpu"))
    args = parser.parse_args()
    if args.stage == "prepare":
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            write(args.snapshot, runner.run(prepare(args)))
        return
    snapshot = load(args.snapshot, Snapshot)
    if args.stage == "review":
        reviewed = FixtureAuthority().project(snapshot)
        print(
            json.dumps(
                {
                    "authority_sha256": digest(snapshot),
                    "bundle_sha256": digest(reviewed),
                    "cases": [(case.id, case.mode) for case in reviewed.cases],
                },
                sort_keys=True,
            )
        )
        return
    bundle = approved(
        snapshot,
        authority_sha256=args.approved_authority_sha256,
        bundle_sha256=args.approved_bundle_sha256,
    )
    if args.stage == "export":
        write(args.output, bundle)
    else:
        schema = BoundDraftExport if bundle.format == FACTORIAL else DraftExport
        result = verify_return(
            snapshot, bundle, load(args.drafts, schema), expected_model=args.expected_model
        )
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, sort_keys=True)
            stream.write("\n")


if __name__ == "__main__":
    main()
