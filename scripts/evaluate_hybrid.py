"""Measure real PostgreSQL and offline E5 hybrid retrieval on the frozen judgments."""

import argparse
import asyncio
import hashlib
import json
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import text

from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import AccessClassification
from bankintel.embeddings.runtime import open_model
from bankintel.retrieval.fusion import HybridConfiguration
from bankintel.retrieval.hybrid import HybridRetrievalService, HybridTimings, rank_candidates
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    RankedResults,
    RetrievalError,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService
from scripts.chunking_fixtures import fixture, synthetic_bytes, text_block
from scripts.evaluate_embeddings import JUDGMENTS, Benchmark, Query, _rss, metrics
from scripts.evaluate_retrieval import PROFILES, _average, _Case, _cases, _index, _Indexed
from scripts.provision_embedding import models

BASELINE = "k60-w1-d20"
PROFILE = "english-field"
# One-factor sweeps and three interactions keep the grid bounded.
GRID = {
    f"k{k}-w{weight:g}-d{depth}": HybridConfiguration(
        smoothing=k, lexical_weight=weight, lexical_depth=depth, semantic_depth=depth
    )
    for k, weight, depth in (
        (60, 1, 20),
        (10, 1, 20),
        (30, 1, 20),
        (60, 0.5, 20),
        (60, 2, 20),
        (60, 1, 5),
        (60, 1, 10),
        (10, 0.5, 10),
        (30, 0.5, 10),
        (30, 2, 10),
    )
}


@dataclass(frozen=True)
class _Probe:
    value: str
    expected: str | None
    aliases: tuple[str, ...]
    as_of: date | None = None


@dataclass(frozen=True)
class _Captured:
    query: SearchQuery
    scope: TrustedRetrievalScope
    lexical: RankedResults
    semantic: RankedResults
    allowed_versions: frozenset[str]


@dataclass(frozen=True)
class _Ranking:
    candidates: tuple[str, ...]
    scores: tuple[float, ...]
    guarded: bool = False


_REFERENCE_PAIRS = (
    ("CIRC-2025/07", "CIRC-2025/70"),
    ("(£1,250.75)", "£1,250.75"),
    ("POL-RSK-19", "POL-RSK-91"),
    ("SEC-12.4", "SEC-12.40"),
    ("FY-2025/Q1", "FY-2025/Q2"),
    ("2.50%", "2.05%"),
)
_ACCESS = frozenset({AccessClassification.PUBLIC, AccessClassification.INTERNAL})


def _extra_cases() -> tuple[_Case, ...]:
    first = "Fictional policy POL-RSK-19, section SEC-12.4, period FY-2025/Q1, threshold 2.50%."
    second = "Fictional policy POL-RSK-91, section SEC-12.40, period FY-2025/Q2, threshold 2.05%."
    result = []
    for name, body in (("near-a", first), ("near-b", second)):
        specimen = fixture(name, (text_block(body),))
        result.append(_Case(name, specimen, synthetic_bytes(specimen.attempt.result.blocks), True))
    return tuple(result)


def _probes() -> tuple[_Probe, ...]:
    cases: list[_Probe] = []
    for index, pair in enumerate(_REFERENCE_PAIRS):
        aliases = ("probe-negative", "probe-positive") if index < 2 else ("near-a", "near-b")
        cases.extend(
            _Probe(value, alias, aliases) for value, alias in zip(pair, aliases, strict=True)
        )
    versions = ("versionold", "versionnew")
    return (
        *cases,
        _Probe("rev-1", "versionold", versions, date(2023, 7, 1)),
        _Probe("rev-2", "versionnew", versions),
        _Probe("rev-1", None, versions),
        _Probe("POL-RSK-11", None, ("near-a", "near-b")),
    )


async def _capture(
    service: RetrievalService,
    resolver: ScopeResolver,
    text_value: str,
    scope: TrustedRetrievalScope,
) -> _Captured:
    query = SearchQuery(text=text_value)
    lexical = await service.search(
        query,
        scope,
        SearchConfiguration(method=SearchMethod.LEXICAL, limit=20, lexical=PROFILES[PROFILE]),
    )
    semantic = await service.search(
        query, scope, SearchConfiguration(method=SearchMethod.SEMANTIC, limit=20)
    )
    return _Captured(
        query,
        scope,
        lexical,
        semantic,
        frozenset(item.target.version_id for item in await resolver.resolve(scope)),
    )


def _rank(case: _Captured, configuration: HybridConfiguration | SearchMethod) -> _Ranking:
    if isinstance(configuration, SearchMethod):
        ranking = case.lexical if configuration is SearchMethod.LEXICAL else case.semantic
        return _Ranking(
            tuple(item.parent_chunk_id for item in ranking.results),
            tuple(item.raw_score for item in ranking.results),
        )
    fused, guarded = rank_candidates(case.query, configuration, case.lexical, case.semantic)
    return _Ranking(
        tuple(item.parent_chunk_id for item in fused),
        tuple(item.fused_score for item in fused),
        guarded,
    )


def _summarize(
    queries: tuple[Query, ...],
    captured: list[_Captured],
    probes: list[tuple[_Probe, _Captured]],
    configuration: HybridConfiguration | SearchMethod,
    indexed: tuple[_Indexed, ...],
) -> dict[str, Any]:
    aliases = {parent: item.case.alias for item in indexed for parent in item.parent_ids}
    versions = {item.case.alias: item.case.fixture.selection.version_id for item in indexed}
    groups: dict[str, list[dict[str, float]]] = defaultdict(list)
    scored = []
    negatives = []
    seen: set[str] = set()
    unauthorized = 0
    for judgment, case in zip(queries, captured, strict=True):
        ranking = _rank(case, configuration)
        ids = ranking.candidates[:10]
        seen.update(ids)
        ordered = tuple(aliases[parent] for parent in ids)
        unauthorized += sum(versions[alias] not in case.allowed_versions for alias in ordered)
        result = {
            "id": judgment.id,
            "category": judgment.category,
            "expected": judgment.grades,
            "top": ordered,
            "candidate_count": len(ranking.candidates),
            "top_scores": ranking.scores[:10],
        }
        if judgment.grades:
            values = metrics(judgment.grades, ordered)
            values["candidate_recall"] = sum(
                aliases[parent] in judgment.grades for parent in ranking.candidates
            ) / len(judgment.grades)
            groups[judgment.category].append(values)
            scored.append({**result, **values})
        else:
            negatives.append(result)
    probe_rows: list[dict[str, Any]] = []
    for probe, case in probes:
        ranking = _rank(case, configuration)
        order = tuple(aliases[parent] for parent in ranking.candidates[:10])
        unauthorized += sum(versions[alias] not in case.allowed_versions for alias in order)
        probe_rows.append(
            {
                "query": probe.value,
                "expected": probe.expected,
                "top": order,
                "as_of": probe.as_of.isoformat() if probe.as_of else None,
                "guarded": ranking.guarded,
            }
        )
    answerable = [row for row in probe_rows if row["expected"] is not None]
    probe_returned = sum(len(row["top"]) for row in probe_rows)
    probe_relevant = sum(row["expected"] in row["top"] for row in answerable)
    return {
        "metrics": _average([value for group in groups.values() for value in group]),
        "categories": {category: _average(group) for category, group in sorted(groups.items())},
        "queries": scored,
        "unanswerable": negatives,
        "empty": sum(not row["top"] for row in (*scored, *negatives)),
        "reference_probes": probe_rows,
        "probe_relevance": {
            "top1": sum(row["top"][:1] == (row["expected"],) for row in answerable),
            "answerable": len(answerable),
            "relevant": probe_relevant,
            "returned": probe_returned,
            "precision": probe_relevant / probe_returned if probe_returned else 0,
        },
        "unauthorized": unauthorized,
        "distinct_parents": len(seen),
        "corpus_parents": sum(len(item.parent_ids) for item in indexed if not item.case.probe),
    }


def _pick(runs: dict[str, dict[str, Any]]) -> str:
    def key(name: str) -> tuple[float, float, float, float, int, int, str]:
        row = runs[name]["metrics"]
        cfg = GRID[name]
        return (
            -row["ndcg@10"],
            -row["recall@3"],
            -row["mrr@10"],
            -runs[name]["probe_relevance"]["precision"],
            cfg.lexical_depth + cfg.semantic_depth,
            cfg.smoothing,
            name,
        )

    return min(runs, key=key)


def _measurements(sample: HybridTimings) -> dict[str, float]:
    lex, sem = sample.lexical, sample.semantic
    assert lex is not None and sem is not None
    return {
        "lexical_ms": lex.total_ms,
        "semantic_ms": sem.total_ms,
        "lexical_db_ms": lex.ranking_ms,
        "semantic_db_ms": sem.ranking_ms,
        "embedding_ms": sem.embedding_ms,
        "fusion_ms": sample.fusion_ms,
        "reconstruction_ms": lex.reconstruction_ms + sem.reconstruction_ms,
        "recheck_ms": sample.recheck_ms,
        "total_ms": sample.total_ms,
    }


async def _latency(
    service: HybridRetrievalService,
    cases: list[_Captured],
    selected: HybridConfiguration,
) -> dict[str, object]:
    by_mode: dict[str, object] = {}
    for depth in (5, 10, 20):
        measures: dict[str, list[dict[str, float]]] = {"sequential": [], "concurrent": []}
        for index, case in enumerate(cases):
            for mode in (
                ("sequential", "concurrent") if index % 2 == 0 else ("concurrent", "sequential")
            ):
                cfg = selected.model_copy(
                    update={"execution": mode, "lexical_depth": depth, "semantic_depth": depth},
                )
                timing: list[HybridTimings] = []
                response = await service.search(
                    case.query, case.scope, cfg, measurements=timing.append
                )
                expected, _ = rank_candidates(case.query, cfg, case.lexical, case.semantic)
                if tuple(hit.parent_chunk_id for hit in response.results) != tuple(
                    hit.parent_chunk_id for hit in expected[: cfg.limit]
                ):
                    raise RuntimeError("Live hybrid candidate order differed from the replay")
                measures[mode].append(_measurements(timing[0]))
        for mode, rows in measures.items():
            by_mode[f"d{depth}-{mode}"] = {
                "samples": len(rows),
                "median_ms": {key: statistics.median(row[key] for row in rows) for key in rows[0]},
            }
    return by_mode


async def evaluate(
    model_root: Path, artifact_root: Path, split: Literal["dev", "held"], freeze: Path | None
) -> dict[str, Any]:
    settings = Settings(_env_file=None)
    if settings.environment != "test":
        raise RuntimeError("Hybrid evaluation requires isolated test configuration")
    payload = JUDGMENTS.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    benchmark = Benchmark.model_validate_json(payload)
    queries = tuple(query for query in benchmark.queries if query.split == split)
    selected_name = None
    evaluate_guard: bool | None = None
    if split == "held":
        frozen = json.loads(freeze.read_text(encoding="utf-8")) if freeze else None
        if (
            not frozen
            or frozen.get("split") != "dev"
            or frozen.get("judgments_sha256") != digest
            or frozen.get("selected") not in GRID
            or frozen.get("selected_configuration")
            != GRID[frozen["selected"]].model_dump(mode="json")
        ):
            raise ValueError("Supply the frozen development evaluation as --selection")
        selected_name = frozen["selected"]
        evaluate_guard = "exact_guard" in frozen["methods"]
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    try:
        async with sessions() as session:
            if (
                await session.scalar(text("SELECT current_setting('bankintel.disposable', true)"))
                != "on"
            ):
                raise RuntimeError("Hybrid evaluation requires the PostgreSQL disposable marker")
        artifact_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        catalog = DocumentCatalog(sessions, LocalArtifactStore(artifact_root))
        resolver = ScopeResolver(catalog, ExtractionHistory(sessions))
        with open_model(models().resolve("e5"), model_root) as provider:
            indexed, _ = await _index(
                sessions,
                catalog,
                provider,
                (*_cases(benchmark, probes=True), *_extra_cases()),
                (PROFILE,),
            )
            backend = RetrievalService(sessions, resolver, provider=provider)
            hybrid = HybridRetrievalService(backend)
            normal = tuple(item.select(PROFILE) for item in indexed if not item.case.probe)
            by_alias = {item.case.alias: item.select(PROFILE) for item in indexed}
            captured = [
                await _capture(
                    backend,
                    resolver,
                    query.text,
                    TrustedRetrievalScope(
                        permitted_access=frozenset(query.access),
                        as_of=query.as_of,
                        targets=normal,
                    ),
                )
                for query in queries
            ]
            probes = [
                (
                    probe,
                    await _capture(
                        backend,
                        resolver,
                        probe.value,
                        TrustedRetrievalScope(
                            permitted_access=_ACCESS,
                            as_of=probe.as_of,
                            targets=tuple(by_alias[alias] for alias in probe.aliases),
                        ),
                    ),
                )
                for probe in _probes()
            ]

            def summarize(cfg: HybridConfiguration | SearchMethod) -> dict[str, Any]:
                return _summarize(queries, captured, probes, cfg, indexed)

            names = (
                tuple(GRID)
                if selected_name is None
                else tuple(dict.fromkeys((BASELINE, selected_name)))
            )
            runs = {name: summarize(GRID[name]) for name in names}
            selected_name = selected_name or _pick(runs)
            selected = GRID[selected_name]
            methods = {method.value: summarize(method) for method in SearchMethod}
            methods.update(baseline=runs[BASELINE], selected=runs[selected_name])
            if evaluate_guard is None:
                evaluate_guard = (
                    methods["selected"]["probe_relevance"]["precision"]
                    < methods["lexical"]["probe_relevance"]["precision"]
                )
            if evaluate_guard:
                guard = selected.model_copy(update={"exact_reference_guard": True})
                methods["exact_guard"] = summarize(guard)
                _, sample = probes[0]
                verified = await hybrid.search(sample.query, sample.scope, guard)
                expected, applied = rank_candidates(
                    sample.query, guard, sample.lexical, sample.semantic
                )
                if not applied or tuple(hit.parent_chunk_id for hit in verified.results) != tuple(
                    hit.parent_chunk_id for hit in expected[: guard.limit]
                ):
                    raise RuntimeError("Live exact reference result differed from the replay")
            latency = await _latency(hybrid, captured[:6], selected)
            if any(run["unauthorized"] for run in (*methods.values(), *runs.values())):
                raise RuntimeError("Unauthorized retrieval candidate escaped the trusted scope")
            return {
                "split": split,
                "query_count": len(queries),
                "judgments_sha256": digest,
                "corpus_id": benchmark.corpus_id,
                "selected": selected_name,
                "selected_configuration": selected.model_dump(mode="json"),
                "grid": {
                    name: {
                        "configuration": GRID[name].model_dump(mode="json"),
                        "metrics": run["metrics"],
                        "probes": run["probe_relevance"],
                    }
                    for name, run in runs.items()
                },
                "methods": methods,
                "latency": latency,
                "peak_rss_bytes": _rss(),
            }
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "held"), required=True)
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            report = runner.run(
                evaluate(args.model_root, args.artifact_root, args.split, args.selection)
            )
    except (RetrievalError, ValueError) as exc:
        parser.exit(1, f"Hybrid evaluation failed ({exc})\n")
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
