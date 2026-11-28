"""Evaluate real PostgreSQL retrieval and E5 on the frozen synthetic judgment corpus."""

import argparse
import asyncio
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from sqlalchemy import Select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.compiler import SQLCompiler
from sqlalchemy.sql.expression import ClauseElement, Executable

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import AccessClassification, SourceEntry, SourceKind
from bankintel.documents.validation import AcceptedInput
from bankintel.embeddings.index import EmbeddingStore
from bankintel.embeddings.inputs import prepare_passages
from bankintel.embeddings.runtime import OfflineEmbeddingProvider, open_model
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import ChunkingConfiguration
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
from bankintel.retrieval.search_sql import lexical_query, lexical_ranking, semantic_ranking
from bankintel.retrieval.service import RetrievalService, RetrievalTimings
from scripts.chunking_fixtures import Fixture, corpus, fixture, synthetic_bytes, text_block
from scripts.evaluate_embeddings import (
    JUDGMENTS,
    Benchmark,
    Query,
    _chunks,
    document_fixture,
    metrics,
)
from scripts.evaluate_native_pdfs import annotations, load_fixture
from scripts.provision_embedding import models

PROFILES = {
    f"{dictionary}-{weight}": LexicalConfiguration(dictionary=dictionary, weighting=weight)
    for dictionary in ("english", "simple")
    for weight in ("uniform", "field")
}
BASELINE = "english-uniform"


class _Explain(Executable, ClauseElement):
    inherit_cache = False

    def __init__(self, statement: Select[tuple[Any, ...]]) -> None:
        self.statement = statement


@compiles(_Explain, "postgresql")
def _compile_explain(element: _Explain, compiler: SQLCompiler, **kwargs: Any) -> str:
    return "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + compiler.process(
        element.statement, **kwargs
    )


@dataclass(frozen=True)
class _Case:
    alias: str
    fixture: Fixture
    asset: bytes
    probe: bool = False


@dataclass(frozen=True)
class _Indexed:
    case: _Case
    parent_ids: tuple[str, ...]
    lexical: dict[str, str]
    embedding: str

    def select(self, profile: str | None) -> CandidateSelection:
        selection = self.case.fixture.selection
        return CandidateSelection(
            version_id=selection.version_id,
            run_id=selection.run_id,
            review_confirmed=selection.review_confirmed,
            embedding_generation_id=self.embedding,
            lexical_generation_id=self.lexical[profile] if profile is not None else None,
        )


def _cases(benchmark: Benchmark, *, probes: bool) -> tuple[_Case, ...]:
    cases = []
    for alias, sample in benchmark.documents.items():
        example = document_fixture(alias, sample)
        cases.append(_Case(alias, example, synthetic_bytes(example.attempt.result.blocks)))
    example = next(case for case in corpus() if case.name == "phase2-ruled-table")
    annotated = next(case for case in annotations() if case.name == "statement")
    _, asset = load_fixture(annotated)
    cases.append(_Case("phase2-ruled", example, asset))
    if probes:
        for alias, body in (
            (
                "probe-negative",
                "Fictional notice CIRC-2025/07 records settlement reserve (£1,250.75).",
            ),
            (
                "probe-positive",
                "Fictional notice CIRC-2025/70 records settlement reserve £1,250.75.",
            ),
        ):
            example = fixture(alias, (text_block(body),))
            cases.append(
                _Case(alias, example, synthetic_bytes(example.attempt.result.blocks), True)
            )
    return tuple(cases)


async def _index(
    sessions: async_sessionmaker[AsyncSession],
    catalog: DocumentCatalog,
    provider: OfflineEmbeddingProvider,
    cases: tuple[_Case, ...],
    selected_profiles: tuple[str, ...],
) -> tuple[tuple[_Indexed, ...], dict[str, float]]:
    history = ExtractionHistory(sessions)
    scope = ScopeResolver(catalog, history)
    lexical = LexicalIndex(sessions, scope)
    store = EmbeddingStore(sessions)
    timing: dict[str, float] = defaultdict(float)
    indexed = []
    chunking = ChunkingConfiguration()
    for case in cases:
        example = case.fixture
        manifest = example.record.manifest
        await catalog.register_source(
            SourceEntry(
                source_id=manifest.version.document.source_id,
                kind=SourceKind.SYNTHETIC,
                institution=manifest.institution,
            )
        )
        await catalog.register_version(
            AcceptedInput(outcome="accepted", manifest=manifest), case.asset
        )
        await history.save(example.attempt)
        # Use the original Task 302 parent IDs and cross-check the catalog reconstruction.
        original = _chunks(example)
        selected = TrustedRetrievalScope(
            permitted_access=example.selection.permitted_access,
            targets=(
                CandidateSelection(
                    version_id=example.selection.version_id, run_id=example.attempt.run_id
                ),
            ),
            as_of=example.selection.as_of,
        )
        (actual,) = await scope.resolve(selected)
        if build_chunks(actual.prepared, chunking) != original:
            raise RuntimeError("Frozen retrieval parent identity changed")
        ids = {}
        for profile in selected_profiles:
            start = perf_counter()
            ids[profile] = await lexical.publish(example.selection, chunking, PROFILES[profile])
            timing[profile] += (perf_counter() - start) * 1000
        start = perf_counter()
        inputs = prepare_passages(original, provider.model, provider.tokenizer)
        embedding = await store.publish(
            original, provider.model, provider.config, inputs, provider.embed_many(inputs)
        )
        timing["semantic-e5"] += (perf_counter() - start) * 1000
        indexed.append(
            _Indexed(
                case, tuple(chunk.chunk_id for chunk in original.payload.chunks), ids, embedding
            )
        )
    return tuple(indexed), dict(timing)


def _average(rows: list[dict[str, float]]) -> dict[str, float | int]:
    return {
        "count": len(rows),
        **({key: statistics.mean(row[key] for row in rows) for key in rows[0]} if rows else {}),
    }


def _timings(values: list[RetrievalTimings]) -> dict[str, object]:
    first = values[0]
    warm = [asdict(value) for value in values[1:]]
    return {
        "samples": len(values),
        "first_ms": asdict(first),
        "warm_median_ms": {
            name: statistics.median(float(item[name]) for item in warm) for name in asdict(first)
        },
    }


async def _run_queries(
    service: RetrievalService,
    config: SearchConfiguration,
    indexed: tuple[_Indexed, ...],
    queries: tuple[Query, ...],
    profile: str | None,
) -> dict[str, object]:
    normal = tuple(item for item in indexed if not item.case.probe)
    aliases = {parent: item.case.alias for item in normal for parent in item.parent_ids}
    all_targets = tuple(item.select(profile) for item in normal)
    seen_parents: set[str] = set()
    timings: list[RetrievalTimings] = []
    groups: dict[str, list[dict[str, float]]] = defaultdict(list)
    scores = []
    scored = []
    unanswerable = []
    empty: Counter[str] = Counter()
    for query in queries:
        scope = TrustedRetrievalScope(
            permitted_access=frozenset(query.access),
            targets=all_targets,
            as_of=query.as_of,
        )
        answer = await service.search(
            SearchQuery(text=query.text), scope, config, measurements=timings.append
        )
        order = tuple(aliases[hit.parent_chunk_id] for hit in answer.results)
        seen_parents.update(hit.parent_chunk_id for hit in answer.results)
        reason = answer.diagnostics.issue
        if reason:
            empty[reason.value] += 1
        row = {
            "id": query.id,
            "category": query.category,
            "expected": query.grades,
            "top": order[:5],
            "eligible_parents": answer.diagnostics.eligible_parents,
            "ranked_count": len(order),
            "reason": reason,
            "highest_rank_score": answer.results[0].raw_score if answer.results else None,
        }
        if query.grades:
            score = metrics(query.grades, order)
            scores.append(score)
            groups[query.category].append(score)
            scored.append({**row, **score})
        else:
            unanswerable.append(row)
    probe_results = []
    if len(normal) != len(indexed):
        probes = tuple(item for item in indexed if item.case.probe)
        scope = TrustedRetrievalScope(
            permitted_access=frozenset({AccessClassification.INTERNAL}),
            targets=tuple(item.select(profile) for item in probes),
        )
        lookup = {parent: item.case.alias for item in probes for parent in item.parent_ids}
        for query_text, expected in (
            ("CIRC-2025/07", "probe-negative"),
            ("CIRC-2025/70", "probe-positive"),
            ("(£1,250.75)", "probe-negative"),
            ("£1,250.75", "probe-positive"),
        ):
            result = await service.search(SearchQuery(text=query_text), scope, config)
            probe_results.append(
                {
                    "query": query_text,
                    "expected": expected,
                    "top": [lookup[hit.parent_chunk_id] for hit in result.results],
                }
            )
    return {
        "metrics": _average(scores),
        "categories": {key: _average(values) for key, values in groups.items()},
        "queries": scored,
        "unanswerable": unanswerable,
        "empty": dict(empty),
        "returned_unique_parents": len(seen_parents),
        "corpus_parents": len(aliases),
        "timings": _timings(timings),
        "reference_probes": probe_results,
    }


async def _plans(
    sessions: async_sessionmaker[AsyncSession],
    indexed: tuple[_Indexed, ...],
    provider: OfflineEmbeddingProvider,
    profile: str,
) -> dict[str, Any]:
    targets = tuple(item.select(profile) for item in indexed if not item.case.probe)
    scope = TrustedRetrievalScope(
        permitted_access=frozenset({AccessClassification.INTERNAL, AccessClassification.PUBLIC}),
        targets=targets,
    )
    lexical = PROFILES[profile]
    # Match the current fixture policy selection in the representative plans.
    allowed = tuple(
        item
        for item in indexed
        if not item.case.probe and item.case.fixture.selection.as_of is None
    )
    statements = {
        "lexical": lexical_ranking(
            lexical_query("settlement reserve", lexical),
            lexical,
            scope,
            tuple(item.lexical[profile] for item in allowed),
            10,
        ),
        "semantic": semantic_ranking(
            provider.embed_query("settlement reserve"),
            provider.config.sha256,
            scope,
            tuple(item.embedding for item in allowed),
            10,
        ),
    }
    async with sessions() as session:
        result = {
            name: await session.scalar(_Explain(statement))
            for name, statement in statements.items()
        }
        result["storage_bytes"] = (
            (
                await session.execute(
                    text("""
            SELECT pg_relation_size('ix_lexical_entries_vector') AS gin,
                   pg_total_relation_size('lexical_entries') AS lexical_total,
                   pg_total_relation_size('evidence_embeddings') AS vectors_total
        """)
                )
            )
            .mappings()
            .one()
        )
        result["storage_bytes"] = dict(result["storage_bytes"])
    return result


async def evaluate(
    model_root: Path,
    artifact_root: Path,
    split: Literal["dev", "held"],
    chosen: str | None,
) -> dict[str, object]:
    settings = Settings(_env_file=None)
    if settings.environment != "test":
        raise RuntimeError("Retrieval evaluation requires isolated test configuration")
    if split == "held" and (chosen is None or not chosen.endswith("-field")):
        raise ValueError("Supply the previously selected weighted profile for held-out evaluation")
    selected_profiles = tuple(PROFILES) if split == "dev" else (BASELINE, str(chosen))
    payload = JUDGMENTS.read_bytes()
    benchmark = Benchmark.model_validate_json(payload)
    queries = tuple(query for query in benchmark.queries if query.split == split)
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    try:
        async with sessions() as session:
            proof = await session.scalar(
                text("SELECT current_setting('bankintel.disposable', true)")
            )
            if proof != "on":
                raise RuntimeError("Retrieval evaluation requires the PostgreSQL disposable marker")
        artifact_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        catalog = DocumentCatalog(sessions, LocalArtifactStore(artifact_root))
        cases = _cases(benchmark, probes=split == "dev")
        before = perf_counter()
        with open_model(models().resolve("e5"), model_root) as provider:
            load_ms = (perf_counter() - before) * 1000
            indexed, publication_times = await _index(
                sessions, catalog, provider, cases, selected_profiles
            )
            resolver = ScopeResolver(catalog, ExtractionHistory(sessions))
            lexical = RetrievalService(sessions, resolver)
            semantic = RetrievalService(sessions, resolver, provider=provider)
            result = {
                name: await _run_queries(
                    lexical,
                    SearchConfiguration(method=SearchMethod.LEXICAL, lexical=PROFILES[name]),
                    indexed,
                    queries,
                    name,
                )
                for name in selected_profiles
            }
            result["semantic-e5"] = await _run_queries(
                semantic,
                SearchConfiguration(method=SearchMethod.SEMANTIC),
                indexed,
                queries,
                None,
            )
            plans = await _plans(sessions, indexed, provider, chosen or "english-field")
        return {
            "corpus_id": benchmark.corpus_id,
            "judgment_version": benchmark.judgment_version,
            "judgments_sha256": hashlib.sha256(payload).hexdigest(),
            "split": split,
            "queries": len(queries),
            "model_load_ms": load_ms,
            "publication_ms": publication_times,
            "methods": result,
            "plans": plans,
        }
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--split", choices=("dev", "held"), required=True)
    parser.add_argument("--selected-profile", choices=tuple(PROFILES))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            report = runner.run(
                evaluate(args.model_root, args.artifact_root, args.split, args.selected_profile)
            )
    except RetrievalError as exc:
        parser.exit(1, f"Retrieval evaluation failed ({exc.issue.value})\n")
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
