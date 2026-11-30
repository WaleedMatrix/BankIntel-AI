"""Evaluate bounded offline cross-encoders on the frozen retrieval judgments."""

import argparse
import asyncio
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from sqlalchemy import text

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.embeddings.runtime import open_model
from bankintel.retrieval.fusion import HybridConfiguration
from bankintel.retrieval.hybrid import rank_candidates
from bankintel.retrieval.rerank import RerankingService, RerankTimings, aggregate
from bankintel.retrieval.rerank_contracts import Candidate, CandidateStrategy, RerankConfiguration
from bankintel.retrieval.rerank_pairs import prepare_pairs
from bankintel.retrieval.rerank_runtime import OfflineReranker, open_reranker
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import TrustedRetrievalScope
from bankintel.retrieval.service import RetrievalService
from scripts.evaluate_embeddings import JUDGMENTS, Benchmark, Query, _rss, metrics
from scripts.evaluate_hybrid import _ACCESS, PROFILE, _capture, _Captured, _extra_cases, _probes
from scripts.evaluate_retrieval import _average, _cases, _index
from scripts.provision_embedding import models as embedding_models
from scripts.provision_reranker import models

_DEPTHS = (5, 10, 20)
_MODELS = ("minilm-l6", "minilm-l12")


def _candidates(case: _Captured, strategy: CandidateStrategy, depth: int) -> tuple[Candidate, ...]:
    if strategy is CandidateStrategy.LEXICAL:
        return case.lexical.results[:depth]
    if strategy is CandidateStrategy.SEMANTIC:
        return case.semantic.results[:depth]
    weighted = strategy is CandidateStrategy.WEIGHTED_RRF
    branch = max(depth, 10 if weighted else 20)
    config = HybridConfiguration(
        lexical_depth=branch,
        semantic_depth=branch,
        limit=depth,
        smoothing=10 if weighted else 60,
        lexical_weight=0.5 if weighted else 1,
    )
    hits, _ = rank_candidates(case.query, config, case.lexical, case.semantic)
    return hits[:depth]


def _union(case: _Captured) -> tuple[Candidate, ...]:
    return tuple(
        {
            hit.parent_chunk_id: hit for hit in (*case.lexical.results, *case.semantic.results)
        }.values()
    )


def _summarize(
    judgments: tuple[Query, ...],
    captures: list[_Captured],
    probes: list[tuple[str | None, _Captured]],
    aliases: dict[str, str],
    strategy: CandidateStrategy,
    depth: int,
    scored: dict[str, dict[str, float]],
) -> dict[str, Any]:
    categories: dict[str, list[dict[str, float]]] = defaultdict(list)
    original_categories: dict[str, list[dict[str, float]]] = defaultdict(list)
    answerable, unanswerable = [], []
    refs: list[dict[str, Any]] = []
    improved, degraded, tied, unauthorized, returned = 0, 0, 0, 0, 0
    found: set[str] = set()
    for query, case in zip(judgments, captures, strict=True):
        candidates = _candidates(case, strategy, depth)
        hit_scores = scored.get(query.id, {})
        order = (
            sorted(
                candidates,
                key=lambda hit: (-hit_scores[hit.parent_chunk_id], hit.rank, hit.parent_chunk_id),
            )
            if hit_scores
            else candidates
        )
        before = tuple(aliases[hit.parent_chunk_id] for hit in candidates)
        after = tuple(aliases[hit.parent_chunk_id] for hit in order[:10])
        found.update(hit.parent_chunk_id for hit in candidates)
        unauthorized += sum(
            hit.evidence.scope.version.version_id not in case.allowed_versions for hit in order
        )
        returned += len(order)
        value: dict[str, Any] = {
            "id": query.id,
            "expected": query.grades,
            "original": before[:10],
            "reranked": after,
            "candidate_count": len(candidates),
        }
        if not query.grades:
            value["neural_scores"] = (
                [hit_scores[hit.parent_chunk_id] for hit in order] if hit_scores else []
            )
            unanswerable.append(value)
            continue
        initial = metrics(query.grades, before[:10])
        result = metrics(query.grades, after)
        candidate_recall = len(set(before) & query.grades.keys()) / len(query.grades)
        result["candidate_recall"] = candidate_recall
        delta = result["ndcg@10"] - initial["ndcg@10"]
        improved += delta > 1e-12
        degraded += delta < -1e-12
        tied += abs(delta) <= 1e-12
        categories[query.category].append(result)
        original_categories[query.category].append(initial)
        answerable.append({**value, "ndcg_delta": delta, **result})
    for i, (expected, case) in enumerate(probes):
        candidates = _candidates(case, strategy, depth)
        hit_scores = scored.get(f"probe-{i}", {})
        order = sorted(
            candidates,
            key=lambda hit: (
                -hit_scores[hit.parent_chunk_id] if hit_scores else 0,
                hit.rank,
                hit.parent_chunk_id,
            ),
        )[:10]
        names = tuple(aliases[hit.parent_chunk_id] for hit in order)
        refs.append({"text": case.query.text, "expected": expected, "order": names})
        unauthorized += sum(
            hit.evidence.scope.version.version_id not in case.allowed_versions for hit in order
        )
        returned += len(order)
    count = sum(len(ref["order"]) for ref in refs)
    positive = [ref for ref in refs if ref["expected"] is not None]
    correct = sum(ref["expected"] in ref["order"] for ref in positive)
    return {
        "metrics": _average([value for group in categories.values() for value in group]),
        "first_stage_metrics": _average(
            [value for group in original_categories.values() for value in group]
        ),
        "categories": {category: _average(group) for category, group in sorted(categories.items())},
        "improved": improved,
        "degraded": degraded,
        "unchanged": tied,
        "returned": returned,
        "unauthorized": unauthorized,
        "distinct_parents": len(found),
        "unanswerable": unanswerable,
        "queries": answerable,
        "exact": {
            "top1": sum(ref["order"][:1] == (ref["expected"],) for ref in positive),
            "relevant": correct,
            "positive_queries": len(positive),
            "returns": count,
            "precision": correct / count if count else 0,
            "probes": refs,
        },
    }


def _score(
    provider: OfflineReranker, case: _Captured
) -> tuple[dict[str, float], int, float, float]:
    candidates = _union(case)
    if any(
        hit.evidence.scope.version.version_id not in case.allowed_versions for hit in candidates
    ):
        raise RuntimeError("Unauthorized frozen candidate")
    started = perf_counter()
    pairs = prepare_pairs(
        case.query, candidates, provider.model, provider.tokenizer, pair_budget=256
    )
    prepared = perf_counter()
    scores = provider.score(pairs)
    finished = perf_counter()
    hits = aggregate(candidates, pairs, scores)
    return (
        {hit.original.parent_chunk_id: float(hit.score) for hit in hits if hit.score is not None},
        len(pairs),
        (prepared - started) * 1000,
        (finished - prepared) * 1000,
    )


async def _measure(
    backend: RetrievalService,
    provider: OfflineReranker,
    selected: RerankConfiguration,
    captured: list[_Captured],
) -> dict[str, Any]:
    service = RerankingService(backend, provider)
    values: dict[str, Any] = {}
    for depth in _DEPTHS:
        rows = []
        reconstruction: list[int] = []
        config = selected.model_copy(update={"depth": depth, "limit": min(depth, 10)})
        for case in captured[:3]:
            timings: list[RerankTimings] = []
            response = await service.search(
                case.query, case.scope, config, measurements=timings.append
            )
            stage = _candidates(case, config.strategy, depth)
            if {hit.original.parent_chunk_id for hit in response.results} - {
                hit.parent_chunk_id for hit in stage
            }:
                raise RuntimeError("Live reranking introduced evidence outside the candidate set")
            rows.append(vars(timings[0]))
            reconstruction.extend(
                len(hit.original.evidence.text) or int(hit.original.evidence.table is not None)
                for hit in response.results
            )
        values[str(depth)] = {
            "samples": len(rows),
            "median_ms": {key: statistics.median(row[key] for row in rows) for key in rows[0]},
            "source_mappings": sum(reconstruction),
        }
    return values


async def evaluate(
    reranker_root: Path,
    embedding_root: Path,
    artifact_root: Path,
    split: Literal["dev", "held"],
    selection: Path | None,
) -> dict[str, Any]:
    settings = Settings(_env_file=None)
    if settings.environment != "test":
        raise RuntimeError("Evaluation requires isolated test configuration")
    raw = JUDGMENTS.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    benchmark = Benchmark.model_validate_json(raw)
    queries = tuple(query for query in benchmark.queries if query.split == split)
    frozen = json.loads(selection.read_bytes()) if selection else {}
    if split == "held" and (
        not frozen or frozen.get("split") != "dev" or frozen.get("judgments_sha256") != digest
    ):
        raise ValueError("Held-out evaluation requires the saved development selection")
    selected_model, selected_strategy, selected_depth = "", CandidateStrategy.SEMANTIC, 10
    if split == "held":
        entry = frozen["selected"]
        selected_model = str(entry["model"])
        selected_strategy = CandidateStrategy(entry["strategy"])
        selected_depth = int(entry["depth"])
        if selected_model not in _MODELS or selected_depth not in _DEPTHS:
            raise ValueError("Invalid frozen selection")
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    try:
        async with sessions() as session:
            if (
                await session.scalar(text("SELECT current_setting('bankintel.disposable', true)"))
                != "on"
            ):
                raise RuntimeError("Evaluation requires disposable PostgreSQL")
        artifact_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        catalog = DocumentCatalog(sessions, LocalArtifactStore(artifact_root))
        resolver = ScopeResolver(catalog, ExtractionHistory(sessions))
        with open_model(embedding_models().resolve("e5"), embedding_root) as e5:
            indexed, _ = await _index(
                sessions,
                catalog,
                e5,
                (*_cases(benchmark, probes=True), *_extra_cases()),
                (PROFILE,),
            )
            service = RetrievalService(sessions, resolver, provider=e5)
            available = tuple(item.select(PROFILE) for item in indexed if not item.case.probe)
            aliases = {parent: item.case.alias for item in indexed for parent in item.parent_ids}
            targets = {item.case.alias: item.select(PROFILE) for item in indexed}
            first_stage_ms = []
            captures = []
            for query in queries:
                started = perf_counter()
                captures.append(
                    await _capture(
                        service,
                        resolver,
                        query.text,
                        TrustedRetrievalScope(
                            permitted_access=frozenset(query.access),
                            targets=available,
                            as_of=query.as_of,
                        ),
                    )
                )
                first_stage_ms.append((perf_counter() - started) * 1000)
            probes = [
                (
                    probe.expected,
                    await _capture(
                        service,
                        resolver,
                        probe.value,
                        TrustedRetrievalScope(
                            permitted_access=_ACCESS,
                            targets=tuple(targets[a] for a in probe.aliases),
                            as_of=probe.as_of,
                        ),
                    ),
                )
                for probe in _probes()
            ]
            for case in (*captures, *(case for _, case in probes)):
                await service.verify_evidence(
                    case.scope, (*case.lexical.results, *case.semantic.results)
                )

            runs: dict[str, Any] = {}
            resources: dict[str, Any] = {}
            names = (selected_model,) if split == "held" else _MODELS
            for model_name in ("first-stage", *names):
                scored: dict[str, dict[str, float]] = {}
                if model_name != "first-stage":
                    before = perf_counter()
                    with open_reranker(models().resolve(model_name), reranker_root) as model:
                        load = (perf_counter() - before) * 1000
                        timings = []
                        cases = [
                            (query.id, case) for query, case in zip(queries, captures, strict=True)
                        ]
                        cases.extend((f"probe-{i}", case) for i, (_, case) in enumerate(probes))
                        for key, case in cases:
                            scores, count, preparation, inference = _score(model, case)
                            scored[key] = scores
                            timings.append((count, preparation, inference))
                        bench_pairs = prepare_pairs(
                            captures[0].query,
                            _union(captures[0]),
                            model.model,
                            model.tokenizer,
                            pair_budget=256,
                        )
                        batch_profiles = {}
                        for batch_size in (1, 4, 8):
                            samples = []
                            for _ in range(5):
                                started = perf_counter()
                                for offset in range(0, len(bench_pairs), batch_size):
                                    model.score(bench_pairs[offset : offset + batch_size])
                                samples.append((perf_counter() - started) * 1000)
                            median = statistics.median(samples)
                            batch_profiles[str(batch_size)] = {
                                "samples": len(samples),
                                "median_ms": median,
                                "pairs_per_s": len(bench_pairs) * 1000 / median,
                            }
                        resources[model_name] = {
                            "load_ms": load,
                            "sample_count": len(timings),
                            "pair_count": sum(row[0] for row in timings),
                            "prepared_ms_median": statistics.median(row[1] for row in timings),
                            "inference_ms_median": statistics.median(row[2] for row in timings),
                            "per_pair_ms": sum(row[2] for row in timings)
                            / sum(row[0] for row in timings),
                            "batch_profiles": batch_profiles,
                            "batch_pairs": len(bench_pairs),
                            "peak_rss_bytes": _rss(),
                            "artifact_bytes": sum(item.size for item in model.model.artifacts),
                        }
                depths = (
                    _DEPTHS if split == "dev" or model_name == "first-stage" else (selected_depth,)
                )
                for strategy in CandidateStrategy:
                    for depth in depths:
                        key = f"{model_name}:{strategy.value}:{depth}"
                        values = _summarize(
                            queries, captures, probes, aliases, strategy, depth, scored
                        )
                        if values["unauthorized"]:
                            raise RuntimeError("Unauthorized reranking result")
                        runs[key] = values
            if split == "dev":
                key = min(
                    (key for key in runs if not key.startswith("first-stage:")),
                    key=lambda key: (
                        -runs[key]["metrics"]["ndcg@10"],
                        -runs[key]["metrics"]["recall@3"],
                        -runs[key]["metrics"]["mrr@10"],
                        -runs[key]["exact"]["precision"],
                        int(key.split(":")[-1]),
                        key,
                    ),
                )
                selected_model, strategy_key, depth_key = key.split(":")
                selected_strategy = CandidateStrategy(strategy_key)
                selected_depth = int(depth_key)
            selected = {
                "model": selected_model,
                "strategy": selected_strategy.value,
                "depth": selected_depth,
            }
            with open_reranker(models().resolve(selected_model), reranker_root) as model:
                choice = RerankConfiguration(
                    strategy=selected_strategy,
                    depth=selected_depth,
                    limit=min(selected_depth, 10),
                )
                latency = await _measure(service, model, choice, captures)
        return {
            "split": split,
            "judgments_sha256": digest,
            "selected": selected,
            "runs": runs,
            "resources": resources,
            "capture_median_ms": statistics.median(first_stage_ms),
            "latency": latency,
        }
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "held"), required=True)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--model-root", type=Path, default=Path("models/task305"))
    parser.add_argument("--embedding-root", type=Path, default=Path("models/task302"))
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        report = runner.run(
            evaluate(
                args.model_root, args.embedding_root, args.artifact_root, args.split, args.selection
            )
        )
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
