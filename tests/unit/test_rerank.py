import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from bankintel.documents.extraction import Table
from bankintel.documents.manifest import AccessClassification
from bankintel.embeddings.contracts import Artifact
from bankintel.retrieval import rerank_runtime
from bankintel.retrieval.contracts import Span
from bankintel.retrieval.rerank import RerankingService, aggregate
from bankintel.retrieval.rerank_contracts import (
    CandidateStrategy,
    RerankConfiguration,
    RerankError,
    RerankIssue,
    RerankResults,
)
from bankintel.retrieval.rerank_pairs import prepare_pairs
from bankintel.retrieval.rerank_runtime import OfflineReranker
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    RankedResults,
    RetrievalDiagnostics,
    RetrievalError,
    RetrievalIssue,
    RetrievalResult,
    SearchMethod,
    SearchQuery,
    TableEvidence,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService
from scripts.evaluate_embeddings import Query
from scripts.evaluate_hybrid import _Captured
from scripts.evaluate_reranking import _summarize
from scripts.provision_reranker import models
from tests.unit.test_hybrid import hit


class Words:
    def count_single(self, text: str) -> int:
        return len(text.split())

    def count_pair(self, query: str, evidence: str) -> int:
        return self.count_single(query) + self.count_single(evidence) + 3


def candidate(text: str, *, parent: int = 1, rank: int = 1) -> RetrievalResult:
    result = hit(parent, rank, SearchMethod.SEMANTIC)
    fragment = result.evidence.text[0].model_copy(
        update={"text": text, "span": Span(start=0, end=len(text))}
    )
    return result.model_copy(
        update={"evidence": result.evidence.model_copy(update={"text": (fragment,)})}
    )


def table_candidate(text: str) -> RetrievalResult:
    result = candidate("Example table")
    table = Table(rows=(("Amount", "Description"), ("(£9,250.70)", text)), header_rows=1)
    evidence = TableEvidence(
        original=table,
        source=result.evidence.text[0].source,
        parent_rows=Span(start=1, end=2),
        parent_notes=None,
    )
    return result.model_copy(
        update={"evidence": result.evidence.model_copy(update={"text": (), "table": evidence})}
    )


def test_missing_and_corrupt_models_fail_before_loading(tmp_path: Path) -> None:
    model = models().resolve("minilm-l6")
    with pytest.raises(RerankError, match=RerankIssue.ARTIFACT_MISSING):
        OfflineReranker.load(model, tmp_path)
    graph = tmp_path / model.key / model.revision / "onnx/model.onnx"
    graph.parent.mkdir(parents=True)
    graph.write_bytes(b"Corrupt bytes")
    with pytest.raises(RerankError, match=RerankIssue.ARTIFACT_INTEGRITY):
        OfflineReranker.load(model, tmp_path)


def test_verified_loader_and_ordered_runtime_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = b"fixture"
    base = models().resolve("minilm-l6")
    model = base.model_copy(
        update={
            "artifacts": tuple(
                Artifact(
                    path=artifact.path, size=len(data), sha256=hashlib.sha256(data).hexdigest()
                )
                for artifact in base.artifacts
            )
        }
    )
    directory = tmp_path / model.key / model.revision
    for artifact in model.artifacts:
        path = directory / artifact.path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def encode(
        query: str, evidence: str | None = None, *, add_special_tokens: bool = True
    ) -> SimpleNamespace:
        tokens = query.split() + (evidence or "").split()
        size = len(tokens) + (3 if add_special_tokens else 0)
        return SimpleNamespace(ids=list(range(size)), type_ids=[0] * size)

    tokenizer = SimpleNamespace(
        no_truncation=lambda: None,
        no_padding=lambda: None,
        token_to_id=lambda name: 0,
        encode=encode,
        num_special_tokens_to_add=lambda pair: 3,
    )

    class Scores:
        def __init__(self, values: list[float]) -> None:
            self.values = values
            self.shape = (len(values), 1)

        def __getitem__(self, index: object) -> list[float]:
            return self.values

    batches: list[int] = []
    finite = True

    def run(names: list[str], feed: dict[str, list[list[int]]]) -> list[Scores]:
        assert names == ["logits"]
        batch = feed["attention_mask"]
        batches.append(len(batch))
        return [Scores([float(sum(row)) for row in batch])]

    session = SimpleNamespace(
        get_inputs=lambda: [
            SimpleNamespace(name=name, type="tensor(int64)")
            for name in ("input_ids", "attention_mask", "token_type_ids")
        ],
        get_outputs=lambda: [SimpleNamespace(name="logits", type="tensor(float)")],
        get_providers=lambda: ["CPUExecutionProvider"],
        run=run,
    )
    ort = SimpleNamespace(
        __version__="fixture",
        disable_telemetry_events=lambda: None,
        SessionOptions=SimpleNamespace,
        ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL=0),
        InferenceSession=lambda *args, **kwargs: session,
    )
    tokenizers = SimpleNamespace(
        __version__="fixture", Tokenizer=SimpleNamespace(from_str=lambda value: tokenizer)
    )
    numeric = SimpleNamespace(
        __version__="fixture",
        int64=int,
        array=lambda values, **kwargs: values,
        isfinite=lambda values: SimpleNamespace(all=lambda: finite),
    )
    monkeypatch.setattr(rerank_runtime, "_libraries", lambda: (ort, tokenizers, numeric))
    runtime = OfflineReranker.load(model, tmp_path, batch_size=1)
    query = SearchQuery(text="Reserve")
    candidates = (candidate("Fictional answer"), candidate("Fictional second answer", parent=2))
    pairs = prepare_pairs(query, candidates, model, runtime.tokenizer, pair_budget=3)
    assert runtime.score(pairs) == tuple(float(pair.reference.token_count) for pair in pairs)
    assert batches == [1, 1]
    finite = False
    with pytest.raises(RerankError, match=RerankIssue.INVALID_SCORE):
        runtime.score(pairs)
    runtime.close()
    with pytest.raises(RerankError, match=RerankIssue.MODEL_UNAVAILABLE):
        runtime.score(pairs)


def test_pair_split_bounds_source_mapping_and_budget() -> None:
    source = "liquidity buffer and ( £1,250.75 ) settlement " * 18 + "unique tail"
    row = candidate(source)
    spec = models().resolve("minilm-l6").model_copy(update={"pair_limit": 25})
    query = SearchQuery(text="Settlement reserve")
    pieces = prepare_pairs(query, (row,), spec, Words(), pair_budget=32)
    assert len(pieces) > 1
    spans = [location.span for pair in pieces for location in pair.reference.original_text]
    assert "".join(source[span.start : span.end] for span in spans) == source
    assert all(
        pair.reference.query_tokens == 2 and pair.reference.special_tokens == 3 for pair in pieces
    )
    assert all(pair.reference.token_count <= 25 for pair in pieces)
    assert all(pair.evidence.count("(") == pair.evidence.count(")") for pair in pieces)
    assert len({pair.reference.segment_id for pair in pieces}) == len(pieces)
    with pytest.raises(RerankError, match=RerankIssue.PAIR_LIMIT):
        prepare_pairs(query, (row,), spec, Words(), pair_budget=1)
    with pytest.raises(RerankError, match=RerankIssue.PAIR_LIMIT):
        prepare_pairs(SearchQuery(text="term " * 25), (row,), spec, Words(), pair_budget=32)


def test_table_cells_keep_headers_amount_and_source_spans() -> None:
    content = "counterparty approved liquidity reserve " * 20
    row = table_candidate(content)
    spec = models().resolve("minilm-l6").model_copy(update={"pair_limit": 24})
    pairs = prepare_pairs(SearchQuery(text="Reserve"), (row,), spec, Words(), pair_budget=32)
    assert any("(£9,250.70)" in pair.evidence for pair in pairs)
    assert all(pair.reference.contextual_headers[0].row == 0 for pair in pairs)
    spans = [part.cell_span for pair in pairs for part in pair.reference.table if part.column == 1]
    assert "".join(content[span.start : span.end] for span in spans if span) == content
    assert any("Header" in pair.evidence and "Description" in pair.evidence for pair in pairs)


def test_parent_max_and_stable_ties_keep_original_ranking() -> None:
    candidates = (candidate("alpha " * 30), candidate("beta unique", parent=2, rank=2))
    spec = models().resolve("minilm-l6").model_copy(update={"pair_limit": 24})
    inputs = prepare_pairs(SearchQuery(text="Reserve"), candidates, spec, Words(), pair_budget=32)
    all_equal = aggregate(candidates, inputs, (0.5,) * len(inputs))
    assert [row.original.rank for row in all_equal] == [1, 2]
    assert all_equal[0].best_pair is not None and all_equal[0].best_pair.sequence == 0
    promoted = aggregate(candidates, inputs, (0.5,) * (len(inputs) - 1) + (1.0,))
    assert promoted[0].original == candidates[1] and promoted[0].score == 1.0
    with pytest.raises(RerankError, match=RerankIssue.INVALID_SCORE):
        aggregate(candidates, inputs, (float("nan"),) * len(inputs))
    with pytest.raises(ValidationError):
        RerankConfiguration(strategy=CandidateStrategy.SEMANTIC, exact_reference_guard=True)


def test_candidate_metrics_have_independent_denominators() -> None:
    low = candidate("Fictional irrelevant", parent=1)
    relevant = candidate("Fictional answer", parent=2, rank=2)
    scope = TrustedRetrievalScope(
        permitted_access=frozenset({AccessClassification.PUBLIC}), targets=()
    )
    stage = RankedResults(
        configuration=low.configuration,
        results=(low, relevant),
        diagnostics=RetrievalDiagnostics(
            selected_targets=1,
            eligible_generations=1,
            eligible_parents=2,
            excluded_targets=0,
        ),
    )
    query = Query(
        id="known",
        split="dev",
        group="synthetic",
        category="table",
        text="Fictional answer?",
        grades={"found": 2, "missing": 1},
    )
    capture = _Captured(
        SearchQuery(text=query.text),
        scope,
        stage,
        stage,
        frozenset({relevant.evidence.scope.version.version_id}),
    )
    ranks = _summarize(
        (query,),
        [capture],
        [],
        {low.parent_chunk_id: "noise", relevant.parent_chunk_id: "found"},
        CandidateStrategy.SEMANTIC,
        2,
        {"known": {low.parent_chunk_id: 0.1, relevant.parent_chunk_id: 0.2}},
    )
    assert ranks["metrics"]["candidate_recall"] == 0.5
    assert ranks["metrics"]["recall@10"] == 0.5
    assert ranks["metrics"]["precision@10"] == 0.5
    assert ranks["metrics"]["mrr@10"] == 1
    assert ranks["first_stage_metrics"]["mrr@10"] == 0.5
    assert ranks["improved"] == 1 and ranks["unauthorized"] == 0


@pytest.mark.anyio
async def test_fallback_empty_and_authorization_before_inference() -> None:
    backend = AsyncMock(spec=RetrievalService)
    example = candidate("Fictional settlement rule")
    scope = TrustedRetrievalScope(
        permitted_access=frozenset({AccessClassification.PUBLIC}),
        targets=(
            CandidateSelection(
                version_id=example.evidence.scope.version.version_id,
                run_id=example.evidence.scope.extraction_run_id,
                embedding_generation_id=example.generation_id,
            ),
        ),
    )
    diagnostics = RetrievalDiagnostics(
        selected_targets=1, eligible_generations=1, eligible_parents=1, excluded_targets=0
    )
    backend.search.return_value = RankedResults(
        configuration=example.configuration, results=(example,), diagnostics=diagnostics
    )
    query = SearchQuery(text="ACH review")
    fallback = RerankingService(backend, None)
    with pytest.raises(RerankError, match=RerankIssue.MODEL_UNAVAILABLE):
        await fallback.search(query, scope, RerankConfiguration())
    result = await fallback.search(query, scope, RerankConfiguration(fallback_if_unavailable=True))
    assert result.status == "fallback" and result.results[0].original == example
    assert not result.features.transformations and not result.features.standalone_reference
    assert RerankResults.model_validate_json(result.model_dump_json()) == result
    fake_model = SimpleNamespace(
        model=models().resolve("minilm-l6"), tokenizer=Words(), score=Mock(return_value=(0.75,))
    )
    rerank = RerankingService(backend, fake_model)
    ranked = await rerank.search(query, scope, RerankConfiguration())
    assert ranked.status == "reranked" and ranked.results[0].score == 0.75
    assert ranked.results[0].original == example
    fake_model.score.reset_mock()
    backend.verify_evidence.side_effect = RetrievalError(RetrievalIssue.STALE_EVIDENCE)
    with pytest.raises(RetrievalError, match=RetrievalIssue.STALE_EVIDENCE):
        await RerankingService(backend, fake_model).search(query, scope, RerankConfiguration())
    fake_model.score.assert_not_called()
    backend.search.return_value = RankedResults(
        configuration=example.configuration,
        results=(),
        diagnostics=diagnostics.model_copy(update={"issue": RetrievalIssue.NO_MATCHES}),
    )
    empty = await fallback.search(query, scope, RerankConfiguration())
    assert empty.status == "empty" and not empty.results
