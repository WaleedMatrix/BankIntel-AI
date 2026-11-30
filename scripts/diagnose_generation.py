"""Run isolated, synthetic Task 306B stage and model diagnostics."""

import argparse
import asyncio
import json
import platform
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, perf_counter
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.embeddings.runtime import open_model
from bankintel.generation.context import Assembled, assemble
from bankintel.generation.contracts import (
    Abstention,
    AnswerDiagnostics,
    GenerationConfig,
    RagRequest,
)
from bankintel.generation.evidence import question_slots
from bankintel.generation.runtime import LlamaLocal, open_local
from bankintel.generation.service import GroundedGeneration
from bankintel.generation.verification import verify
from bankintel.retrieval.rerank import RerankingService, verification_rows
from bankintel.retrieval.rerank_contracts import Candidate, RerankConfiguration
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    LexicalConfiguration,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService
from scripts.evaluate_generation import PROFILE, _row, summarize
from scripts.evaluate_retrieval import _index
from scripts.generation_fixtures import INTERNAL, PUBLIC, Question, evidence_cases, judgments
from scripts.generation_resources import _peak
from scripts.generation_study import (
    EvidenceMeasurements,
    attribution,
    draft_issues,
    evidence_metrics,
    extract,
    reference_in_candidate,
    reference_in_fact,
    verifier_controls,
)
from scripts.provision_embedding import models as embeddings
from scripts.provision_generation import registry

SAMPLE = (
    "ref-00-0",
    "ref-02-0",
    "ref-03-0",
    "ref-06-0",
    "history-date",
    "multiple-one",
    "negative-02",
    "negative-05",
    "negative-15",
)


@dataclass(frozen=True)
class Study:
    backend: RetrievalService
    targets: dict[str, CandidateSelection]
    aliases: dict[str, str]

    async def retrieve(
        self, request: RagRequest, question: Question, *, oracle: bool = False
    ) -> tuple[TrustedRetrievalScope, tuple[Candidate, ...]]:
        wanted = {r.document for r in question.expected} if oracle and question.expected else None
        scope = TrustedRetrievalScope(
            permitted_access=frozenset({PUBLIC, INTERNAL})
            if question.internal
            else frozenset({PUBLIC}),
            targets=tuple(
                target for key, target in self.targets.items() if wanted is None or key in wanted
            ),
            as_of=question.historical,
        )
        stage = await RerankingService(self.backend, None).generate(
            request.question,
            scope,
            RerankConfiguration(depth=request.max_candidates, limit=request.max_candidates),
        )
        candidates: tuple[Candidate, ...] = stage.results
        if wanted is not None:
            candidates = tuple(
                c
                for c in candidates
                if any(reference_in_candidate(ref, c, self.aliases) for ref in question.expected)
            )
        await self.check(scope, candidates)
        return scope, candidates

    async def check(self, scope: TrustedRetrievalScope, candidates: tuple[Candidate, ...]) -> None:
        if candidates:
            await self.backend.verify_evidence(
                scope, verification_rows(candidates, LexicalConfiguration())
            )


@asynccontextmanager
async def study_source(embedding_root: Path, artifact_root: Path) -> AsyncIterator[Study]:
    settings = Settings(_env_file=None)
    if settings.environment != "test":
        raise RuntimeError("Diagnostics require explicit test configuration")
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    try:
        async with sessions() as session:
            if (
                await session.scalar(text("SELECT current_setting('bankintel.disposable', true)"))
                != "on"
            ):
                raise RuntimeError("Diagnostics require disposable PostgreSQL")
        artifact_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        catalog = DocumentCatalog(sessions, LocalArtifactStore(artifact_root))
        with open_model(embeddings().resolve("e5"), embedding_root) as e5:
            indexed, _ = await _index(sessions, catalog, e5, evidence_cases(), (PROFILE,))
            yield Study(
                RetrievalService(
                    sessions,
                    ScopeResolver(catalog, ExtractionHistory(sessions)),
                    provider=e5,
                ),
                {item.case.alias: item.select(PROFILE) for item in indexed},
                {key: item.case.alias for item in indexed for key in item.parent_ids},
            )
    finally:
        await engine.dispose()


def request_for(question: Question, variant: str) -> RagRequest:
    return RagRequest(
        question=SearchQuery(text=question.text),
        correlation_id=uuid5(NAMESPACE_URL, f"bankintel-task306/{question.id}"),
        max_candidates=5,
        max_sources=5,
        context_mode="requested-only" if variant.startswith("requested") else "baseline",
        generation=GenerationConfig(
            input_tokens=768, output_tokens=64 if variant.endswith("64") else 96
        ),
    )


def pack(req: RagRequest, candidates: tuple[Candidate, ...], local: LlamaLocal) -> Assembled:
    slots = question_slots(req.question.text)
    if not slots:
        return Assembled(None, {}, (), Abstention.UNSUPPORTED_QUESTION)
    if not candidates:
        return Assembled(None, {}, (), Abstention.NONE_ELIGIBLE)
    return assemble(req, candidates, slots, local, monotonic() + req.generation.timeout_seconds)


def compare_extract(
    question: Question, candidates: tuple[Candidate, ...], study: Study
) -> dict[str, object]:
    slots = question_slots(question.text)
    result = extract(candidates, slots)
    matched = sum(
        any(reference_in_fact(ref, f, study.aliases) for f in result.sources.values())
        for ref in question.expected
    )
    accepted = 0
    if result.draft is not None:
        accepted = len(verify(result.draft, slots, result.sources)[0])
    return {
        "mode": result.mode,
        "expected": len(question.expected),
        "accepted": accepted,
        "relevant": matched if accepted else 0,
        "correct": bool(question.expected) and accepted == matched == len(question.expected),
        "reason": result.reason,
    }


def historical_attribution(
    previous: dict[str, Any], stages: EvidenceMeasurements
) -> tuple[str, ...]:
    if previous["verified_answer_correct"]:
        return ("verified_correct",)
    if not previous["expected"]:
        return ("unanswerable_abstention",) if not previous["accepted"] else ("unresolved",)
    secondary = (
        (
            f"replay_retrieval_{stages['retrieved']}_of_{previous['expected']}",
            f"replay_context_{stages['packed']}_of_{previous['expected']}",
        ),
    )[0]
    reason = previous["reason"]
    if reason == "unsupported_claim":
        return ("historical_unsupported_claim_detail_unavailable", *secondary)
    if reason == "generation_failure":
        return ("historical_generation_failure", *secondary)
    return (str(reason) if reason else "unresolved", *secondary)


async def diagnose(args: argparse.Namespace) -> dict[str, Any]:
    pins = registry()
    pin = pins.model(args.model)
    chosen = frozenset(() if args.prepare_only else args.case or SAMPLE)
    questions = judgments()
    if chosen.difference(q.id for q in questions):
        raise ValueError("Unknown diagnostic case ID")
    original = json.loads(args.original.read_text(encoding="utf-8")) if args.original else None
    if original and (
        original["model"]["key"] != args.model
        or {r["id"] for r in original["rows"]} != {q.id for q in questions}
    ):
        raise ValueError("Historical results do not match the selected model and corpus")
    by_id = {r["id"]: r for r in original["rows"]} if original else {}
    rows: list[dict[str, Any]] = []
    outcomes: dict[str, list[dict[str, Any]]] = {}
    controls: list[dict[str, Any]] = []
    restarts: list[float] = []
    async with study_source(args.embedding_root, args.artifact_root) as study:
        with ExitStack() as processes:
            start = perf_counter()
            local = processes.enter_context(open_local(pin, pins.runtime(), args.root))
            cold = (perf_counter() - start) * 1000
            internal = {key for key, alias in study.aliases.items() if alias == "aspen-internal"}
            for question in questions:
                req = request_for(question, "baseline")
                scope, candidates = await study.retrieve(req, question)
                baseline = pack(req, candidates, local)
                record = evidence_metrics(question, candidates, baseline, study.aliases)
                extracted = compare_extract(question, candidates, study)
                prior = by_id.get(question.id)
                rows.append(
                    {
                        "id": question.id,
                        "stages": record,
                        "extractive": extracted,
                        "historical": prior,
                        "historical_causes": historical_attribution(prior, record)
                        if prior
                        else None,
                    }
                )
                for control in verifier_controls(question, candidates, study.aliases):
                    controls.append(control)
                if question.id not in chosen:
                    continue
                variants = ["baseline", "oracle"] if question.expected else ["baseline"]
                if args.experiments:
                    variants.append("requested-only")
                    if question.id in {"ref-03-0", "ref-06-0", "multiple-one"}:
                        variants.append("requested-only-64")
                for variant in variants:
                    if not local.alive:
                        processes.close()
                        start = perf_counter()
                        local = processes.enter_context(open_local(pin, pins.runtime(), args.root))
                        restarts.append((perf_counter() - start) * 1000)
                    req = request_for(question, variant)
                    selected_scope, selected_candidates = (
                        await study.retrieve(req, question, oracle=True)
                        if variant == "oracle"
                        else (scope, candidates)
                    )
                    prepared = pack(req, selected_candidates, local)
                    stage = evidence_metrics(question, selected_candidates, prepared, study.aliases)
                    run = await GroundedGeneration(study.backend, local)._answer_candidates(
                        req,
                        selected_scope,
                        selected_candidates,
                        AnswerDiagnostics(model=local.model),
                        perf_counter(),
                    )
                    scored = _row(question, run, study.aliases, internal)
                    draft = draft_issues(run.draft, question_slots(question.text), prepared.sources)
                    scored.update(
                        {
                            "context": stage,
                            "timeout": run.answer.diagnostics.failure == "timeout",
                            "failure": run.answer.diagnostics.failure,
                            "causes": attribution(
                                expected=len(question.expected),
                                retrieved=stage["retrieved"],
                                packed=stage["packed"],
                                correct=scored["verified_answer_correct"],
                                failure=run.answer.diagnostics.failure,
                                reason=run.answer.reason,
                                draft=draft,
                                raw_correct=scored["raw_answer_correct"],
                                integrity_failure=run.answer.reason is Abstention.EVIDENCE_CHANGED,
                            ),
                        }
                    )
                    outcomes.setdefault(variant, []).append(scored)
                    print(f"{args.model} {question.id} {variant} {run.answer.status}", flush=True)
                if not local.alive:
                    processes.close()
                    start = perf_counter()
                    local = processes.enter_context(open_local(pin, pins.runtime(), args.root))
                    restarts.append((perf_counter() - start) * 1000)
            return {
                "format": "generation-diagnostics-v1",
                "platform": platform.platform(),
                "model": pin.identity.model_dump(mode="json"),
                "runtime": pins.runtime().model_dump(),
                "configuration": request_for(questions[0], "baseline").generation.model_dump(),
                "cold_ms": cold,
                "restart_ms": restarts,
                "peak_last_child_rss": _peak(local.pid),
                "template_sha256": local.template_sha256,
                "cases": rows,
                "controls": controls,
                "runs": {k: {"summary": summarize(v), "rows": v} for k, v in outcomes.items()},
                "control_counts": dict(
                    Counter(f"{x['expected']}:{x['observed']}" for x in controls)
                ),
            }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", required=True)
    p.add_argument("--root", type=Path, default=Path("models/task306"))
    p.add_argument("--embedding-root", type=Path, default=Path("models/task302"))
    p.add_argument("--artifact-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--original", type=Path)
    p.add_argument("--case", action="append")
    p.add_argument("--experiments", action="store_true")
    p.add_argument("--prepare-only", action="store_true")
    args = p.parse_args()
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        result = runner.run(diagnose(args))
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
