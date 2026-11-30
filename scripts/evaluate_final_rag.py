"""Run the frozen pipeline with requests and PDF inputs only, without reference judgments."""

import argparse
import asyncio
import hashlib
import json
from contextlib import ExitStack
from dataclasses import asdict
from datetime import date
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionConfiguration, ExtractionHistory
from bankintel.documents.identity import DocumentVersionIdentity
from bankintel.documents.ingestion_contracts import (
    IngestionRequest,
    Job,
    RetryPolicy,
    WorkerSettings,
)
from bankintel.documents.ingestion_processor import IngestionProcessor, inspect_ocr
from bankintel.documents.ingestion_queue import IngestionQueue
from bankintel.documents.ingestion_worker import IngestionWorker
from bankintel.documents.manifest import (
    AccessClassification,
    IngestionManifest,
    SourceEntry,
    SourceKind,
)
from bankintel.documents.ocr_engine import OcrConfig, OcrLimits
from bankintel.documents.pdf import PdfLimits
from bankintel.documents.validation import AcceptedInput, evaluate_manifest
from bankintel.embeddings.index import EmbeddingStore
from bankintel.embeddings.inputs import prepare_passages
from bankintel.embeddings.runtime import OfflineEmbeddingProvider, open_model
from bankintel.generation.contracts import (
    ChatMessage,
    Completion,
    GenerationConfig,
    PreparedPrompt,
    RagRequest,
)
from bankintel.generation.runtime import LlamaLocal, open_local
from bankintel.generation.service import GroundedGeneration
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import ChunkingConfiguration
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    RankedResults,
    RetrievalError,
    RetrievalResult,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService, RetrievalTimings
from scripts.generation_resources import _peak
from scripts.provision_embedding import models
from scripts.provision_generation import registry

PUBLIC = AccessClassification.PUBLIC
INTERNAL = AccessClassification.INTERNAL
GENERATION = GenerationConfig(input_tokens=768, output_tokens=96)


def source_manifest(doc: dict[str, Any], source: SourceEntry) -> IngestionManifest:
    dates = {
        field: {"state": "known", "value": value} if value else {"state": "not_applicable"}
        for field, value in (
            ("published", doc["begins"]),
            ("effective_from", doc["begins"]),
            ("effective_until", doc["ends"]),
        )
    }
    return IngestionManifest.model_validate_json(
        json.dumps(
            {
                "schema_version": 1,
                "version": {
                    "document": {
                        "source_id": source.source_id,
                        "document_key": doc["document"] or doc["alias"],
                    },
                    "version_key": doc["version"],
                },
                "title": f"SYNTHETIC {doc['alias']}",
                "institution": source.institution,
                "provenance": {
                    "kind": "synthetic",
                    "generator": "final-rag-holdout"
                    if source.source_id == "task307-fiction"
                    else source.source_id,
                    "generator_version": "v1",
                    "created_at": "2026-11-30T00:00:00Z",
                },
                "access": "internal" if doc["internal"] else "public",
                "rights": {"status": "not_applicable"},
                "dates": dates,
                "lifecycle": "superseded" if doc["ends"] else "active",
                "supersedes": "release-1" if doc["version"] == "release-2" else None,
                "relative_path": f"{doc['alias']}.pdf",
                "media_type": "application/pdf",
                "content_sha256": doc["sha256"],
            }
        )
    )


async def ingest(
    sessions: async_sessionmaker[AsyncSession],
    source_root: Path,
    artifacts: Path,
    documents: list[dict[str, Any]],
    provider: OfflineEmbeddingProvider,
    *,
    source_id: str = "task307-fiction",
) -> tuple[ScopeResolver, dict[str, CandidateSelection], dict[str, Any]]:
    catalog = DocumentCatalog(sessions, LocalArtifactStore(artifacts))
    history = ExtractionHistory(sessions)
    resolver = ScopeResolver(catalog, history)
    queue = IngestionQueue(sessions, catalog)
    runtime = inspect_ocr(OcrConfig.from_environment())
    if runtime.issue is not None:
        raise RuntimeError(f"Required OCR unavailable: {runtime.issue}")
    source = SourceEntry(
        source_id=source_id,
        institution="Synthetic Training Corpus",
        kind=SourceKind.SYNTHETIC,
    )
    await catalog.register_source(source)
    jobs: dict[str, Job] = {}
    outcomes: dict[str, Any] = {}
    known: dict[DocumentVersionIdentity, IngestionManifest] = {}
    for doc in documents:
        manifest = source_manifest(doc, source)
        evaluated = evaluate_manifest(
            manifest.model_dump_json().encode(), source_root, {source.source_id: source}, known
        )
        alias = doc["alias"]
        if not isinstance(evaluated, AcceptedInput):
            outcomes[alias] = {"admitted": False, "issue": str(evaluated.issue)}
            continue
        known[manifest.version] = manifest
        config = ExtractionConfiguration(
            pdf=PdfLimits(), ocr=OcrLimits() if doc["mode"] == "ocr" else None
        )
        jobs[alias] = await queue.register_and_submit(
            evaluated,
            (source_root / manifest.relative_path).read_bytes(),
            IngestionRequest(
                request_key=f"task307-{alias}",
                version_id=manifest.version.version_id,
                configuration=config,
            ),
        )
    worker = IngestionWorker(
        queue,
        IngestionProcessor(catalog, runtime).process,
        WorkerSettings(concurrency=2, poll_seconds=0.04),
        RetryPolicy(),
    )
    stop = asyncio.Event()
    job_runner = asyncio.create_task(worker.run(stop))
    try:
        async with asyncio.timeout(120):
            for alias, job in jobs.items():
                while True:
                    current = await queue.get(job.job_id)
                    if current is not None and current.finished_at:
                        jobs[alias] = current
                        break
                    await asyncio.sleep(0.04)
    finally:
        stop.set()
        await job_runner
    store = EmbeddingStore(sessions)
    selected: dict[str, CandidateSelection] = {}
    for doc in documents:
        alias = doc["alias"]
        if alias not in jobs:
            continue
        job = jobs[alias]
        run = await history.get_run(job.result_run_id) if job.result_run_id else None
        outcomes[alias] = {
            "admitted": True,
            "job": str(job.status),
            "run": str(job.result_run_id) if run else None,
            "version": job.request.version_id,
            "extraction": str(run.result.status) if run else None,
            "errors": [str(item.code) for item in run.result.errors] if run else [],
            "methods": sorted({str(x.method) for x in run.result.blocks}) if run else [],
            "indexed": False,
        }
        if run is None or job.result_run_id is None:
            continue
        target = CandidateSelection(version_id=job.request.version_id, run_id=job.result_run_id)
        selected[alias] = target
        scope = TrustedRetrievalScope(
            permitted_access=frozenset({PUBLIC, INTERNAL}),
            targets=(target,),
            as_of=date.fromisoformat(doc["begins"]) if doc["begins"] else None,
        )
        evidence = await resolver.resolve_one(scope, target)
        if evidence is None:
            continue
        chunks = build_chunks(evidence.prepared, ChunkingConfiguration())
        if not chunks.payload.chunks:
            continue
        inputs = prepare_passages(chunks, provider.model, provider.tokenizer)
        published = await store.publish(
            chunks, provider.model, provider.config, inputs, provider.embed_many(inputs)
        )
        selected[alias] = target.model_copy(update={"embedding_generation_id": published})
        outcomes[alias].update({"indexed": True, "generation": published})
    return resolver, selected, outcomes


class ObservedGenerator:
    def __init__(self, local: LlamaLocal) -> None:
        self.native = local
        self.model = local.model
        self.prepared: dict[tuple[int, ...], dict[str, Any]] = {}
        self.invoked: dict[str, Any] | None = None
        self.input_tokens = 0

    def prepare(self, messages: tuple[ChatMessage, ...], timeout: float) -> PreparedPrompt:
        prompt = self.native.prepare(messages, timeout)
        assert tuple(m.role for m in messages) == ("system", "user")
        self.prepared[prompt.tokens] = json.loads(messages[1].content)
        return prompt

    def complete(self, prompt: PreparedPrompt, config: GenerationConfig) -> Completion:
        self.input_tokens = len(prompt.tokens)
        self.invoked = self.prepared[prompt.tokens]
        return self.native.complete(prompt, config)


class ObservedRetrieval(RetrievalService):
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        resolver: ScopeResolver,
        provider: OfflineEmbeddingProvider,
    ) -> None:
        super().__init__(sessions, resolver, provider=provider)
        self.events: list[list[str]] = []

    async def verify_evidence(
        self, scope: TrustedRetrievalScope, results: tuple[RetrievalResult, ...]
    ) -> None:
        await super().verify_evidence(scope, results)
        self.events.append([r.parent_chunk_id for r in results])


def scoped_request(
    q: dict[str, Any],
    selected: dict[str, CandidateSelection],
    *,
    default_ocr: frozenset[str] = frozenset(),
    default_targets: tuple[str, ...] | None = None,
) -> TrustedRetrievalScope:
    group = (
        q["only"]
        or default_targets
        or tuple(
            k
            for k in selected
            if not k.startswith("archive-")
            and (
                k in default_ocr
                or k
                not in {
                    "spindle-a",
                    "spindle-b",
                    "unclear-grid",
                    "damaged",
                    "partial",
                    "comet",
                    "attack-grid",
                    "ocr-sable",
                }
            )
        )
    )
    targets = {alias: selected[alias] for alias in group if alias in selected}
    wrong = q["wrong_run"]
    if wrong and wrong in targets:
        other_run = (
            selected["larkspur"].run_id
            if default_targets is None
            else next(item.run_id for alias, item in selected.items() if alias != wrong)
        )
        targets[wrong] = targets[wrong].model_copy(update={"run_id": other_run})
    return TrustedRetrievalScope(
        permitted_access=frozenset({PUBLIC, INTERNAL} if q["internal"] else {PUBLIC}),
        targets=tuple(targets.values()),
        as_of=date.fromisoformat(q["as_of"]) if q["as_of"] else None,
    )


def frozen_scope_targets(
    payload: dict[str, Any], outcomes: dict[str, Any]
) -> tuple[str, ...] | None:
    if "default_targets" not in payload:
        return None
    defaults = tuple(payload["default_targets"])
    if not defaults:
        raise ValueError("A frozen default scope must contain at least one target")
    used = {alias for request in payload["requests"] for alias in request["only"] or defaults}
    for document in payload["documents"]:
        alias = document["alias"]
        if alias not in used:
            raise ValueError(f"Document missing from frozen scope inventory: {alias}")
        if document["mode"] not in {"invalid", "partial"} and not outcomes[alias].get("indexed"):
            raise ValueError(f"Eligible scope target has no index generation: {alias}")
    if used - outcomes.keys():
        raise ValueError("Frozen scope refers to a document outside its manifest")
    return defaults


async def run(args: argparse.Namespace) -> None:
    data = (args.input / "requests.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != args.request_sha256:
        raise ValueError("Request freeze integrity mismatch")
    payload = json.loads(data)
    settings = Settings(_env_file=None)
    if settings.environment != "test":
        raise RuntimeError("Explicit isolated test environment required")
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    try:
        async with sessions() as session:
            if (
                await session.scalar(text("SELECT current_setting('bankintel.disposable', true)"))
                != "on"
            ):
                raise RuntimeError("A disposable database is required")
        configured = models().resolve("e5")
        pins = registry()
        with open_model(configured, args.embedding_root) as e5, ExitStack() as worker:
            resolver, selected, outcomes = await ingest(
                sessions,
                args.input,
                args.artifacts,
                payload["documents"],
                e5,
                source_id="task309-fiction" if "default_targets" in payload else "task307-fiction",
            )
            targets = frozen_scope_targets(payload, outcomes)
            default_ocr = (
                frozenset(
                    d["alias"]
                    for d in payload["documents"]
                    if d["mode"] == "ocr" and not d["internal"]
                )
                if args.include_default_ocr
                else frozenset()
            )
            if any(not outcomes.get(alias, {}).get("indexed") for alias in default_ocr):
                raise RuntimeError("Default Public OCR scope has an unpublished document")
            backend = ObservedRetrieval(sessions, resolver, e5)
            started = perf_counter()
            local = worker.enter_context(
                open_local(pins.model("qwen"), pins.runtime(), args.model_root)
            )
            cold = (perf_counter() - started) * 1000
            with args.output.open("x", encoding="utf-8") as report:

                def save(data: dict[str, Any]) -> None:
                    report.write(json.dumps(data, ensure_ascii=True, separators=(",", ":")) + "\n")
                    report.flush()

                save(
                    {
                        "type": "run",
                        "documents": outcomes,
                        "initialization_ms": cold,
                        "template": local.template_sha256,
                        "model": local.model.model_dump(mode="json"),
                        "embedding": e5.model.model_dump(mode="json"),
                        "configuration": GENERATION.model_dump(mode="json"),
                        "request_sha256": args.request_sha256,
                        "checked_scope_inventory": targets is not None,
                    }
                )
                for q in payload["requests"]:
                    scope = scoped_request(
                        q, selected, default_ocr=default_ocr, default_targets=targets
                    )
                    question = SearchQuery(text=q["text"])
                    timings: list[RetrievalTimings] = []
                    ranked: RankedResults | None = None
                    issue = None
                    verified = None
                    try:
                        ranked = await backend.search(
                            question,
                            scope,
                            SearchConfiguration(method=SearchMethod.SEMANTIC, limit=10),
                            measurements=timings.append,
                        )
                        await backend.verify_evidence(scope, ranked.results)
                        verified = True
                    except RetrievalError as error:
                        issue = str(error.issue)
                        verified = False if ranked is not None else None
                    if not local.alive:
                        worker.close()
                        local = worker.enter_context(
                            open_local(pins.model("qwen"), pins.runtime(), args.model_root)
                        )
                    generator = ObservedGenerator(local)
                    backend.events.clear()
                    result = await GroundedGeneration(backend, generator)._evaluate(
                        RagRequest(
                            question=question,
                            correlation_id=uuid4(),
                            max_candidates=5,
                            max_sources=5,
                            context_mode="requested-only",
                            generation=GENERATION,
                        ),
                        scope,
                    )
                    save(
                        {
                            "type": "case",
                            "id": q["id"],
                            "ranked": [row.model_dump(mode="json") for row in ranked.results]
                            if ranked
                            else [],
                            "timings": asdict(timings[0]) if timings else None,
                            "retrieval_issue": issue,
                            "retrieval_integrity": verified,
                            "input": generator.invoked,
                            "input_tokens": generator.input_tokens,
                            "generation_invoked": result.generated,
                            "answer": result.answer.model_dump(mode="json"),
                            "draft": result.draft.model_dump(mode="json") if result.draft else None,
                            "selected": result.selected,
                            "verification_checks": backend.events,
                            "rss": _peak(local.pid) if local.alive else None,
                        }
                    )
                    print(q["id"], result.answer.status, flush=True)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "artifacts", "model-root", "embedding-root", "output"):
        p.add_argument(f"--{name}", type=Path, required=True)
    p.add_argument("--request-sha256", required=True)
    p.add_argument("--include-default-ocr", action="store_true")
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(run(p.parse_args()))
