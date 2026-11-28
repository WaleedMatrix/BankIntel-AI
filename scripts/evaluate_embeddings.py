"""Exact, offline banking relevance benchmark over common chunk identities."""

import argparse
import ctypes
import hashlib
import importlib
import json
import math
import os
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from time import perf_counter
from typing import Literal

from bankintel.documents.extraction import Table
from bankintel.documents.identity import Contract
from bankintel.documents.manifest import (
    AccessClassification,
    DateFact,
    DateState,
    EffectiveDates,
    Lifecycle,
)
from bankintel.embeddings.contracts import EmbeddingError, EmbeddingVector, ModelInput
from bankintel.embeddings.inputs import prepare_passages, query_input
from bankintel.embeddings.runtime import OfflineEmbeddingProvider, open_model
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import Chunk, ChunkSet
from bankintel.retrieval.evidence import prepare_snapshot
from scripts.chunking_fixtures import (
    OPEN,
    UNKNOWN,
    Fixture,
    corpus,
    fixture,
    table_block,
    text_block,
)
from scripts.provision_embedding import models

ROOT = Path(__file__).resolve().parents[1]
JUDGMENTS = ROOT / "tests" / "fixtures" / "embedding" / "judgments-v1.json"


class Sample(Contract):
    section: str
    access: AccessClassification
    body: str | None = None
    rows: tuple[tuple[str, ...], ...] = ()
    document: str | None = None
    revision: str = "rev-1"
    start: date | None = None
    end: date | None = None
    state: Lifecycle = Lifecycle.ACTIVE


class Query(Contract):
    id: str
    split: Literal["dev", "held"]
    group: str
    category: str
    text: str
    access: tuple[AccessClassification, ...] = (
        AccessClassification.INTERNAL,
        AccessClassification.PUBLIC,
    )
    as_of: date | None = None
    grades: dict[str, Literal[1, 2]]


class Benchmark(Contract):
    corpus_id: str
    judgment_version: Literal[1]
    notice: str
    documents: dict[str, Sample]
    queries: tuple[Query, ...]


@dataclass(frozen=True)
class Passage:
    alias: str
    chunk: Chunk
    inputs: tuple[ModelInput, ...]
    vectors: tuple[EmbeddingVector, ...]


def _chunks(example: Fixture) -> ChunkSet:
    return build_chunks(
        prepare_snapshot(example.record, example.attempt, example.selection, successors=())
    )


def document_fixture(alias: str, sample: Sample) -> Fixture:
    dates = EffectiveDates(
        published=UNKNOWN,
        effective_from=DateFact(state=DateState.KNOWN, value=sample.start)
        if sample.start
        else UNKNOWN,
        effective_until=DateFact(state=DateState.KNOWN, value=sample.end) if sample.end else OPEN,
    )
    block = (
        table_block(Table(rows=sample.rows, header_rows=1)).model_copy(
            update={"section_path": tuple(sample.section.split(" / "))}
        )
        if sample.rows
        else text_block(
            "Fictional training policy. " + (sample.body or ""),
            section=tuple(sample.section.split(" / ")),
        )
    )
    return fixture(
        alias,
        (block,),
        document=sample.document,
        revision=sample.revision,
        access=sample.access,
        dates=dates,
        lifecycle=sample.state,
        as_of=sample.start if sample.state == Lifecycle.SUPERSEDED else None,
    )


def _document(alias: str, sample: Sample) -> ChunkSet:
    return _chunks(document_fixture(alias, sample))


def _eligible(chunk: Chunk, query: Query) -> bool:
    scope = chunk.payload.scope
    if scope.access not in query.access:
        return False
    if query.as_of is None:
        return scope.lifecycle is Lifecycle.ACTIVE
    start = scope.dates.effective_from.value
    end = scope.dates.effective_until
    return (
        scope.lifecycle is not Lifecycle.WITHDRAWN
        and start is not None
        and start <= query.as_of
        and (
            end.state is DateState.NOT_APPLICABLE
            or (end.value is not None and query.as_of < end.value)
        )
    )


def ranking(
    passages: tuple[Passage, ...], query: Query, vector: EmbeddingVector
) -> tuple[tuple[str, float], ...]:
    scores: dict[str, tuple[float, str]] = {}
    for passage in passages:
        if not _eligible(passage.chunk, query):
            continue
        best = max(
            math.fsum(a * b for a, b in zip(vector.values, embedding.values, strict=True))
            for embedding in passage.vectors
            if embedding.model_id == vector.model_id
        )
        scores[passage.chunk.chunk_id] = best, passage.alias
    return tuple(
        (alias, score)
        for _, (score, alias) in sorted(scores.items(), key=lambda entry: (-entry[1][0], entry[0]))
    )


def metrics(grades: dict[str, Literal[1, 2]], order: tuple[str, ...]) -> dict[str, float]:
    if not grades:
        raise ValueError("Unanswerable queries are measured separately")
    scores = {}
    for cutoff in (1, 3, 5, 10):
        hits = sum(alias in grades for alias in order[:cutoff])
        scores[f"recall@{cutoff}"] = hits / len(grades)
        scores[f"precision@{cutoff}"] = hits / min(cutoff, len(order)) if order else 0.0
    scores["mrr@10"] = next(
        (1 / rank for rank, alias in enumerate(order[:10], 1) if alias in grades), 0.0
    )
    ideal = sorted(grades.values(), reverse=True)[:10]
    actual = [grades.get(alias, 0) for alias in order[:10]]
    scores["ndcg@10"] = _dcg(actual) / _dcg(ideal)
    return scores


def _dcg(grades: list[int] | list[Literal[1, 2]]) -> float:
    return float(sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(grades, 1)))


def _averages(rows: list[dict[str, float]]) -> dict[str, object]:
    return {
        "count": len(rows),
        **({key: statistics.mean(row[key] for row in rows) for key in rows[0]} if rows else {}),
    }


def _rss() -> int:
    if os.name != "nt":
        resource = importlib.import_module("resource")
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024)

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    data = Counters()
    data.cb = ctypes.sizeof(data)
    windll = importlib.import_module("ctypes").windll
    call = windll.psapi.GetProcessMemoryInfo
    kernel = windll.kernel32.GetCurrentProcess
    kernel.restype = ctypes.c_void_p
    call.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    if not call(kernel(), ctypes.byref(data), data.cb):
        raise RuntimeError("Windows process memory counters unavailable")
    return int(data.PeakWorkingSetSize)


def _performance(
    provider: OfflineEmbeddingProvider, examples: tuple[ModelInput, ...]
) -> dict[str, object]:
    fixed = examples[: provider.config.batch_size]
    provider.embed(fixed)
    singles = []
    batches = []
    for _ in range(5):
        start = perf_counter()
        provider.embed((fixed[0],))
        singles.append(perf_counter() - start)
        start = perf_counter()
        provider.embed(fixed)
        batches.append(perf_counter() - start)
    return {
        "single_ms": statistics.median(singles) * 1000,
        "batch_ms": statistics.median(batches) * 1000,
        "batch_size": len(fixed),
        "throughput_items_per_second": len(fixed) / statistics.median(batches),
    }


def _stress(provider: OfflineEmbeddingProvider, existing: tuple[Fixture, ...]) -> dict[str, object]:
    phrase = "quarterly reserve threshold 1,250.75 and contingent funding buffer "
    dense = fixture(
        "benchmark-dense-row",
        (
            table_block(
                Table(
                    rows=(
                        ("Component", "Amount", "Details"),
                        ("Buffered reserve", "(£1,250.75)", phrase * 95),
                    ),
                    header_rows=1,
                )
            ),
        ),
    )
    text = fixture("benchmark-dense-text", (text_block(phrase * 120, section=("Liquidity",)),))
    result: dict[str, object] = {}
    for case in (*existing, dense, text):
        chunks = _chunks(case)
        try:
            inputs = prepare_passages(chunks, provider.model, provider.tokenizer)
            vectors = provider.embed_many(inputs)
        except EmbeddingError as exc:
            result[case.name] = {"issue": exc.issue.value}
            continue
        result[case.name] = {
            "chunks": len(chunks.payload.chunks),
            "segments": len(inputs),
            "max_tokens": max(item.tokens for item in inputs),
            "maximum_parent_tokens": max(
                provider.tokenizer.count(
                    provider.model.passage_prefix + chunk.payload.retrieval_text
                )
                for chunk in chunks.payload.chunks
            ),
            "table_cell_mappings": sum(
                loc.column is not None for item in inputs for loc in item.table
            ),
            "unknown_tokens": sum(provider.tokenizer.unknown_count(item.text) for item in inputs),
            "context_omissions": sum(item.context_omitted for item in inputs),
            "vectors": len(vectors),
        }
    return result


def evaluate(
    model_key: str, model_root: Path, split: Literal["dev", "held"], threads: int
) -> dict[str, object]:
    raw = JUDGMENTS.read_bytes()
    benchmark = Benchmark.model_validate_json(raw)
    queries = tuple(query for query in benchmark.queries if query.split == split)
    if {q.group for q in queries} & {q.group for q in benchmark.queries if q.split != split}:
        raise ValueError("Query groups cross the model-selection boundary")
    fixtures = corpus()
    reuse = _chunks(next(case for case in fixtures if case.name == "phase2-ruled-table"))
    datasets = {alias: _document(alias, sample) for alias, sample in benchmark.documents.items()}
    datasets["phase2-ruled"] = reuse
    model = models().resolve(model_key)
    start = perf_counter()
    with open_model(model, model_root, threads=threads) as provider:
        cold_ms = (perf_counter() - start) * 1000
        by_parent = {}
        for alias, chunks in datasets.items():
            inputs = prepare_passages(chunks, model, provider.tokenizer)
            for chunk in chunks.payload.chunks:
                mapped = tuple(item for item in inputs if item.parent_chunk_id == chunk.chunk_id)
                if not mapped:
                    raise ValueError("Benchmark lost a parent chunk")
                by_parent[chunk.chunk_id] = (alias, chunk, mapped)
        ordered = tuple(item for _, _, inputs in by_parent.values() for item in inputs)
        embedded = dict(
            zip((item.segment_id for item in ordered), provider.embed_many(ordered), strict=True)
        )
        passages = tuple(
            Passage(alias, chunk, inputs, tuple(embedded[item.segment_id] for item in inputs))
            for alias, chunk, inputs in by_parent.values()
        )
        queries_inputs = tuple(query_input(model, provider.tokenizer, q.text) for q in queries)
        vectors = provider.embed_many(queries_inputs)
        per_category: dict[str, list[dict[str, float]]] = defaultdict(list)
        per_query = {}
        no_answer = []
        scored = []
        for query, vector in zip(queries, vectors, strict=True):
            ranked = ranking(passages, query, vector)
            order = tuple(alias for alias, _ in ranked)
            if not query.grades:
                no_answer.append(
                    {
                        "id": query.id,
                        "candidates": len(order),
                        "top_cosine": ranked[0][1] if ranked else None,
                    }
                )
                continue
            if not query.grades.keys() <= set(order):
                raise ValueError(f"Judgment falls outside the selected scope for {query.id}")
            result = metrics(query.grades, order)
            scored.append(result)
            per_query[query.id] = {
                "category": query.category,
                "candidate_parents": len(order),
                "relevant_parents": len(query.grades),
                **result,
            }
            per_category[query.category].append(result)
        perf = _performance(provider, ordered)
        stress = _stress(
            provider,
            tuple(
                case for case in fixtures if case.name in {"oversized-clause", "segmented-table"}
            ),
        )
        return {
            "corpus": benchmark.corpus_id,
            "judgment_version": benchmark.judgment_version,
            "judgments_sha256": hashlib.sha256(raw).hexdigest(),
            "split": split,
            "model": model.model_dump(mode="json"),
            "model_id": model.model_id,
            "manifest_sha256": model.artifact_manifest_sha256,
            "runtime": provider.config.model_dump(mode="json"),
            "total_queries": len(queries),
            "metrics": _averages(scored),
            "query_results": per_query,
            "category_scores": {
                category: _averages(values) for category, values in per_category.items()
            },
            "unanswerable": no_answer,
            "candidate_parents": len(passages),
            "embedded_parents": len(by_parent),
            "passage_segments": len(ordered),
            "query_tokens": [
                min(item.tokens for item in queries_inputs),
                max(item.tokens for item in queries_inputs),
            ],
            "passage_tokens": [
                min(item.tokens for item in ordered),
                max(item.tokens for item in ordered),
            ],
            "cold_load_ms": cold_ms,
            "peak_rss_bytes": _rss(),
            "stress": stress,
            "model_artifact_bytes": sum(item.size for item in model.artifacts),
            **perf,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--root", type=Path, default=Path("models/task302"))
    parser.add_argument("--split", choices=("dev", "held"), required=True)
    parser.add_argument("--threads", default=2, type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = evaluate(args.model, args.root, args.split, args.threads)
    except EmbeddingError as exc:
        parser.exit(1, f"Mandatory embedding evaluation failed ({exc.issue.value})\n")
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
