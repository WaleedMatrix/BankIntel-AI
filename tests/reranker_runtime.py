"""Mandatory verified CPU reranker checks, invoked explicitly in model CI."""

import math
import os
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from bankintel.retrieval.rerank_contracts import RerankError, RerankIssue
from bankintel.retrieval.rerank_pairs import prepare_pairs
from bankintel.retrieval.rerank_runtime import OfflineReranker, open_reranker
from bankintel.retrieval.search_contracts import SearchQuery
from scripts.provision_reranker import models
from tests.unit.test_rerank import candidate, table_candidate


@pytest.fixture(scope="module")
def provider() -> Iterator[OfflineReranker]:
    root = os.environ.get("BANKINTEL_MODEL_ROOT")
    model = os.environ.get("BANKINTEL_RERANKER")
    assert root and model, "Explicit verified model storage and registry key are required"

    def deny(*args: object, **kwargs: object) -> None:
        raise AssertionError("Cross-encoder tried to access the network")

    with pytest.MonkeyPatch.context() as guard:
        guard.setattr(socket.socket, "connect", deny)
        guard.setattr(socket, "create_connection", deny)
        with open_reranker(models().resolve(model), Path(root)) as runtime:
            yield runtime


def test_real_logits_order_batch_and_actual_pair_limit(provider: OfflineReranker) -> None:
    query = SearchQuery(text="What is the capital of France?")
    candidates = (
        candidate("Paris is the capital of France."),
        candidate("Fish swim in the ocean.", parent=2),
    )
    pairs = prepare_pairs(query, candidates, provider.model, provider.tokenizer, pair_budget=4)
    assert provider.model.pair_limit == 512
    assert all(pair.reference.special_tokens == 3 for pair in pairs)
    scores = provider.score(pairs)
    assert all(math.isfinite(score) for score in scores)
    assert scores[0] > scores[1]
    assert scores == pytest.approx(tuple(provider.score((pair,))[0] for pair in pairs), abs=3e-5)
    boundary = prepare_pairs(
        SearchQuery(text="Reserve"),
        (candidate("a " * 508),),
        provider.model,
        provider.tokenizer,
        pair_budget=2,
    )
    assert len(boundary) == 1 and boundary[0].reference.token_count == 512
    assert math.isfinite(provider.score(boundary)[0])
    with pytest.raises(RerankError, match=RerankIssue.PAIR_LIMIT):
        prepare_pairs(
            SearchQuery(text="a " * 515),
            candidates,
            provider.model,
            provider.tokenizer,
            pair_budget=8,
        )


def test_real_long_financial_pair_keeps_exact_cells_and_offsets(provider: OfflineReranker) -> None:
    text = "Fictional reserve requirements apply across settlement controls. " * 100
    evidence = table_candidate(text)
    pairs = prepare_pairs(
        SearchQuery(text="settlement reserve"),
        (evidence,),
        provider.model,
        provider.tokenizer,
        pair_budget=12,
    )
    assert len(pairs) > 2
    assert any("(£9,250.70)" in pair.evidence for pair in pairs)
    segments = [
        cell.cell_span for pair in pairs for cell in pair.reference.table if cell.column == 1
    ]
    assert "".join(text[span.start : span.end] for span in segments if span) == text
    assert all(pair.reference.token_count <= 512 for pair in pairs)
    assert len(provider.score(pairs)) == len(pairs)


def test_long_irrelevant_evidence_max_score_probe(provider: OfflineReranker) -> None:
    query = SearchQuery(text="Where is the branch audit signed?")
    one = "All warehouse forklifts require daily scheduled checks. " * 32
    suffix = (
        "Industrial equipment service remains a logistical requirement. " * 100
        + "The cafeteria opens at eight and serves soup. " * 85
    )
    candidates = (candidate(one), candidate(one + suffix, parent=2, rank=2))
    pairs = prepare_pairs(query, candidates, provider.model, provider.tokenizer, pair_budget=16)
    scores = provider.score(pairs)
    shorter = [
        score
        for pair, score in zip(pairs, scores, strict=True)
        if pair.reference.parent_chunk_id == candidates[0].parent_chunk_id
    ]
    longer = [
        score
        for pair, score in zip(pairs, scores, strict=True)
        if pair.reference.parent_chunk_id == candidates[1].parent_chunk_id
    ]
    print(
        f"LENGTH_PROBE short_n={len(shorter)} short_max={max(shorter):.6f} "
        f"long_n={len(longer)} long_max={max(longer):.6f}"
    )
    assert len(shorter) == 1 and len(longer) > 1
