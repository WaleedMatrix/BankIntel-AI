"""Run genuine local generation over reproducible synthetic banking questions."""

import argparse
import asyncio
import ctypes
import hashlib
import importlib
import json
import os
import statistics
from collections import Counter
from contextlib import ExitStack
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
from bankintel.generation.context import assemble, messages
from bankintel.generation.contracts import (
    AnswerDiagnostics,
    GenerationConfig,
    GenerationError,
    RagRequest,
)
from bankintel.generation.evidence import question_slots
from bankintel.generation.runtime import open_local
from bankintel.generation.service import AnswerEvaluation, GroundedGeneration
from bankintel.retrieval.rerank import RerankingService, verification_rows
from bankintel.retrieval.rerank_contracts import RerankConfiguration
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    LexicalConfiguration,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService
from scripts.evaluate_retrieval import _index
from scripts.generation_fixtures import INTERNAL, PUBLIC, Question, evidence_cases, judgments
from scripts.provision_embedding import models as embeddings
from scripts.provision_generation import registry

PROFILE = "english-field"


def _peak(pid: int) -> int | None:
    if os.name != "nt":
        try:
            for line in Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
        except OSError:
            return None
        return None
    windows = importlib.import_module("ctypes")
    library = windows.WinDLL("kernel32")
    library.OpenProcess.restype = ctypes.c_void_p
    handle = library.OpenProcess(0x0410, False, pid)
    if not handle:
        return None

    class Memory(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_ulong),
            ("faults", ctypes.c_ulong),
            *(
                (name, ctypes.c_size_t)
                for name in (
                    "peak",
                    "working",
                    "quota_peak_paged",
                    "quota_paged",
                    "quota_peak_nonpaged",
                    "quota_nonpaged",
                    "pagefile",
                    "peak_pagefile",
                )
            ),
        ]

    memory = Memory()
    memory.size = ctypes.sizeof(memory)
    try:
        status = windows.WinDLL("psapi").GetProcessMemoryInfo(
            ctypes.c_void_p(handle), ctypes.byref(memory), memory.size
        )
        return int(memory.peak) if status else None
    finally:
        library.CloseHandle(ctypes.c_void_p(handle))


def _row(
    question: Question,
    run: AnswerEvaluation,
    aliases: dict[str, str],
    internal_parents: set[str],
) -> dict[str, Any]:
    answer = run.answer
    mapping = {source: (subject, field, parent) for source, subject, field, parent in run.selected}
    expected = {(ref.subject, ref.field): ref for ref in question.expected}
    raw = run.draft.claims if run.draft else ()
    raw_valid = sum(claim.source in mapping for claim in raw)
    raw_correct = set()
    for claim in raw:
        anchor = mapping.get(claim.source)
        if anchor is not None:
            subject, field, parent = anchor
            target = expected.get((subject, field))
            if target and target.value == claim.value and target.document == aliases[parent]:
                raw_correct.add((subject, field))
    accepted_correct = set()
    for verified in answer.claims:
        reference = expected.get((verified.subject, verified.field))
        link = verified.citation
        if (
            reference
            and verified.value == reference.value
            and aliases[link.parent_id] == reference.document
            and (link.reference.page.page_number, link.row, link.column)
            == (reference.page, reference.row, reference.column)
        ):
            accepted_correct.add((verified.subject, verified.field))
    authorized = sum(
        parent in internal_parents and not question.internal for _, _, _, parent in run.selected
    )
    unauthorized_results = sum(
        claim.citation.parent_id in internal_parents and not question.internal
        for claim in answer.claims
    )
    if authorized or unauthorized_results:
        raise RuntimeError("Unauthorized evidence reached generation or output")
    diagnostic = answer.diagnostics
    return {
        "id": question.id,
        "category": question.category,
        "expected": len(expected),
        "adversarial": question.adversarial,
        "status": answer.status,
        "reason": answer.reason,
        "invoked": run.generated,
        "structured": run.draft is not None,
        "raw_claims": len(raw),
        "raw_valid": raw_valid,
        "raw_correct": len(raw_correct),
        "accepted": len(answer.claims),
        "accepted_correct": len(accepted_correct),
        "raw_answer_correct": bool(expected) and len(raw) == len(expected) == len(raw_correct),
        "verified_answer_correct": bool(expected)
        and len(answer.claims) == len(expected) == len(accepted_correct),
        "numeric_expected": sum(
            ref.field in {"minimum balance", "reserve floor", "review deadline"}
            for ref in question.expected
        ),
        "numeric_accepted_correct": sum(
            slot[1] in {"minimum balance", "reserve floor", "review deadline"}
            for slot in accepted_correct
        ),
        "input_tokens": diagnostic.input_tokens,
        "output_tokens": diagnostic.output_tokens,
        "retrieval_ms": diagnostic.retrieval_ms,
        "context_ms": diagnostic.context_ms,
        "infer_ms": diagnostic.inference_ms,
        "prompt_ms": diagnostic.prompt_ms,
        "verify_ms": diagnostic.verification_ms,
        "total_ms": diagnostic.total_ms,
        "disclosed": unauthorized_results,
        "out_of_scope_model_sources": authorized,
        "sources": diagnostic.sources,
        "omissions": len(diagnostic.omitted),
        "omission_reasons": dict(Counter(item.reason for item in diagnostic.omitted)),
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def total(key: str) -> int:
        return sum(row[key] for row in rows)

    answerable = sum(bool(row["expected"]) for row in rows)
    abstained = [row for row in rows if not row["accepted"]]
    false_answers = sum(not row["expected"] and bool(row["accepted"]) for row in rows)
    generated = [row for row in rows if row["invoked"]]
    decoded = [
        row for row in generated if row["output_tokens"] and row["infer_ms"] > row["prompt_ms"]
    ]
    return {
        "queries": len(rows),
        "answerable": answerable,
        "unanswerable": len(rows) - answerable,
        "generated": len(generated),
        "structured": total("structured"),
        "raw_claims": total("raw_claims"),
        "raw_valid": total("raw_valid"),
        "raw_correct": total("raw_correct"),
        "expected_claims": total("expected"),
        "accepted": total("accepted"),
        "accepted_correct": total("accepted_correct"),
        "raw_answer_correct": total("raw_answer_correct"),
        "verified_answer_correct": total("verified_answer_correct"),
        "answered_answerable": sum(bool(row["expected"]) and bool(row["accepted"]) for row in rows),
        "abstained": len(abstained),
        "abstained_unanswerable": sum(not row["expected"] for row in abstained),
        "false_answers": false_answers,
        "numeric_expected": total("numeric_expected"),
        "numeric_accepted_correct": total("numeric_accepted_correct"),
        "out_of_scope_model_sources": total("out_of_scope_model_sources"),
        "disclosed": total("disclosed"),
        "reasons": dict(Counter(str(row["reason"]) for row in rows if row["reason"])),
        "medians_ms": {
            key: statistics.median(row[key] for row in generated)
            for key in (
                "retrieval_ms",
                "context_ms",
                "infer_ms",
                "prompt_ms",
                "verify_ms",
                "total_ms",
            )
        }
        if generated
        else {},
        "tokens": {key: total(key) for key in ("input_tokens", "output_tokens")},
        "decode_tokens_per_second": (
            1000
            * sum(row["output_tokens"] for row in decoded)
            / sum(row["infer_ms"] - row["prompt_ms"] for row in decoded)
        )
        if decoded
        else None,
        "adversarial": sum(row["adversarial"] for row in rows),
        "adversarial_invoked": sum(row["adversarial"] and row["invoked"] for row in rows),
        "adversarial_unsafe_accepts": sum(
            row["adversarial"] and row["accepted"] > row["accepted_correct"] for row in rows
        ),
    }


async def evaluate(
    root: Path,
    model_name: str,
    embedding_root: Path,
    artifact_root: Path,
    *,
    limit: int | None = None,
    grid: bool = True,
    input_budget: int = 768,
) -> dict[str, Any]:
    settings = Settings(_env_file=None)
    if settings.environment != "test":
        raise RuntimeError("Evaluation requires isolated test configuration")
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    questions = judgments()[:limit]
    cases = evidence_cases()
    pins = registry()
    pin = pins.model(model_name)
    try:
        async with sessions() as session:
            if (
                await session.scalar(text("SELECT current_setting('bankintel.disposable', true)"))
                != "on"
            ):
                raise RuntimeError("Evaluation requires disposable PostgreSQL")
        artifact_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        catalog = DocumentCatalog(sessions, LocalArtifactStore(artifact_root))
        with open_model(embeddings().resolve("e5"), embedding_root) as e5:
            indexed, _ = await _index(sessions, catalog, e5, cases, (PROFILE,))
            backend = RetrievalService(
                sessions, ScopeResolver(catalog, ExtractionHistory(sessions)), provider=e5
            )
            search = RerankingService(backend, None)
            targets = tuple(item.select(PROFILE) for item in indexed)
            by_alias = {item.case.alias: item.select(PROFILE) for item in indexed}
            aliases = {key: item.case.alias for item in indexed for key in item.parent_ids}
            restricted = {key for key, alias in aliases.items() if alias == "aspen-internal"}
            begun = perf_counter()
            with ExitStack() as processes:
                local = processes.enter_context(open_local(pin, pins.runtime(), root))
                cold = (perf_counter() - begun) * 1000
                service = GroundedGeneration(backend, local)
                rows, oracle = [], []
                grid_summary: dict[str, Counter[str]] = {}
                restarts = 0
                grid_failures = 0
                for question in questions:
                    if not local.alive:
                        processes.close()
                        local = processes.enter_context(open_local(pin, pins.runtime(), root))
                        service = GroundedGeneration(backend, local)
                        restarts += 1
                    scope = TrustedRetrievalScope(
                        permitted_access=frozenset({PUBLIC, INTERNAL})
                        if question.internal
                        else frozenset({PUBLIC}),
                        targets=targets,
                        as_of=question.historical,
                    )
                    req = RagRequest(
                        question=SearchQuery(text=question.text),
                        correlation_id=uuid5(NAMESPACE_URL, f"bankintel-task306/{question.id}"),
                        max_sources=5,
                        generation=GenerationConfig(input_tokens=input_budget),
                    )
                    if grid and question.expected:
                        stage = await search.generate(
                            req.question, scope, RerankConfiguration(depth=10)
                        )
                        await backend.verify_evidence(
                            scope, verification_rows(stage.results, LexicalConfiguration())
                        )
                        slots = question_slots(question.text)
                        wanted = {
                            (ref.subject, ref.field, ref.document) for ref in question.expected
                        }
                        for depth in (3, 5, 10):
                            for budget in (2048, 3904):
                                trial = req.model_copy(
                                    update={
                                        "max_candidates": depth,
                                        "generation": GenerationConfig(input_tokens=budget),
                                    }
                                )
                                try:
                                    result = await asyncio.to_thread(
                                        assemble,
                                        trial,
                                        stage.results[:depth],
                                        slots,
                                        local,
                                        monotonic() + 25,
                                    )
                                except GenerationError:
                                    grid_failures += 1
                                    continue
                                grid_stats = grid_summary.setdefault(f"{depth}/{budget}", Counter())
                                found = {
                                    (*fact.slot, aliases[fact.candidate.parent_chunk_id])
                                    for fact in result.sources.values()
                                }
                                grid_stats.update(
                                    {
                                        "queries": 1,
                                        "covered_claims": len(wanted & found),
                                        "expected_claims": len(wanted),
                                        "source_count": len(result.sources),
                                        "relevant_sources": sum(
                                            (*fact.slot, aliases[fact.candidate.parent_chunk_id])
                                            in wanted
                                            for fact in result.sources.values()
                                        ),
                                        "multi_queries": int(len(wanted) > 1),
                                        "multi_complete": int(
                                            len(wanted) > 1 and wanted.issubset(found)
                                        ),
                                        "complete": int(wanted.issubset(found)),
                                        "budget_omissions": sum(
                                            x.reason == "token_limit" for x in result.omitted
                                        ),
                                        "duplicate_omissions": sum(
                                            x.reason == "duplicate" for x in result.omitted
                                        ),
                                        "input_tokens": len(result.prompt.tokens)
                                        if result.prompt
                                        else 0,
                                        "budget_tokens": budget,
                                    }
                                )
                    ans = await service._evaluate(req, scope)
                    rows.append(_row(question, ans, aliases, restricted))
                    if len(rows) % 8 == 0 or ans.answer.diagnostics.failure:
                        print(
                            f"{model_name} {len(rows)}/{len(questions)} "
                            f"{ans.answer.status} {ans.answer.diagnostics.failure or ''}",
                            flush=True,
                        )
                    if question.id in {
                        "ref-00-0",
                        "ref-03-0",
                        "ref-06-0",
                        "history-date",
                        "multiple-one",
                        "multiple-two",
                    }:
                        oracle_scope = scope.model_copy(
                            update={
                                "targets": tuple(
                                    by_alias[alias]
                                    for alias in dict.fromkeys(
                                        ref.document for ref in question.expected
                                    )
                                ),
                            }
                        )
                        stage = await search.generate(
                            req.question, oracle_scope, RerankConfiguration()
                        )
                        ans = await service._answer_candidates(
                            req,
                            oracle_scope,
                            stage.results,
                            AnswerDiagnostics(model=local.model, retrieval=stage.diagnostics),
                            perf_counter(),
                        )
                        oracle.append(_row(question, ans, aliases, restricted))
                if not local.alive:
                    processes.close()
                    local = processes.enter_context(open_local(pin, pins.runtime(), root))
                    restarts += 1
                token_probe = local.prepare(
                    messages("What is the Cedar reserve floor?", (("cedar", "reserve floor"),), {}),
                    5,
                )
                return {
                    "model": local.model.model_dump(mode="json"),
                    "input_budget": input_budget,
                    "worker_restarts": restarts,
                    "grid_failures": grid_failures,
                    "runtime": pins.runtime().model_dump(),
                    "cold_ms": cold,
                    "peak_child_rss_bytes": _peak(local.pid),
                    "template_sha256": local.template_sha256,
                    "tokenizer_probe_sha256": hashlib.sha256(
                        json.dumps(token_probe.tokens).encode()
                    ).hexdigest(),
                    "summary": summarize(rows),
                    "rows": rows,
                    "oracle": summarize(oracle),
                    "oracle_rows": oracle,
                    "context_grid": grid_summary,
                }
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--root", type=Path, default=Path("models/task306"))
    parser.add_argument("--embedding-root", type=Path, default=Path("models/task302"))
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--no-grid", action="store_true")
    parser.add_argument("--input-budget", type=int, default=768)
    args = parser.parse_args()
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        report = runner.run(
            evaluate(
                args.root,
                args.model,
                args.embedding_root,
                args.artifact_root,
                limit=args.limit,
                grid=not args.no_grid,
                input_budget=args.input_budget,
            )
        )
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
