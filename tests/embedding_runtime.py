"""Mandatory real-model checks, invoked explicitly in the embedding validation job."""

import math
import os
import socket
from pathlib import Path

import pytest

from bankintel.documents.extraction import Table
from bankintel.embeddings.contracts import EmbeddingError, EmbeddingIssue
from bankintel.embeddings.inputs import prepare_passages, query_input
from bankintel.embeddings.runtime import OfflineEmbeddingProvider, open_model
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.evidence import prepare_snapshot
from scripts.chunking_fixtures import fixture, table_block, text_block
from scripts.provision_embedding import models


@pytest.fixture(scope="module")
def provider() -> tuple[OfflineEmbeddingProvider, pytest.MonkeyPatch]:
    root = os.environ.get("BANKINTEL_MODEL_ROOT")
    assert root, "BANKINTEL_MODEL_ROOT must point to explicitly provisioned verified artifacts"
    key = os.environ.get("BANKINTEL_EMBEDDING_MODEL")
    assert key, "BANKINTEL_EMBEDDING_MODEL must name a reviewed registry entry"

    def deny(*args: object, **kwargs: object) -> None:
        raise AssertionError("The offline embedding runtime attempted network access")

    with pytest.MonkeyPatch.context() as guard:
        guard.setattr(socket.socket, "connect", deny)
        guard.setattr(socket, "create_connection", deny)
        with open_model(models().resolve(key), Path(root)) as loaded:
            yield loaded, guard


def test_real_prefix_special_tokens_normalization_order_and_batch(
    provider: tuple[OfflineEmbeddingProvider, pytest.MonkeyPatch],
) -> None:
    runtime, _ = provider
    phrases = ("Review the AML intake.", "Settle an old disbursement with documented clearance.")
    queries = tuple(query_input(runtime.model, runtime.tokenizer, text) for text in phrases)
    assert all(item.text.startswith(runtime.model.query_prefix) for item in queries)
    assert all(
        runtime.counter("query").count(text) == item.tokens
        for text, item in zip(phrases, queries, strict=True)
    )
    assert runtime.tokenizer.count("") == 2
    assert all(item.tokens <= runtime.model.input_limit for item in queries)
    batch = runtime.embed(queries)
    singles = tuple(runtime.embed_query(text) for text in phrases)
    assert [result.segment_id for result in batch] == [item.segment_id for item in queries]
    for result, independent in zip(batch, singles, strict=True):
        assert result.dimensions == runtime.model.dimensions == 384
        assert math.hypot(*result.values) == pytest.approx(1, abs=1e-6)
        assert result.values == pytest.approx(independent.values, abs=2e-5, rel=0)
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.INPUT_LIMIT):
        runtime.embed_query("credit pressure " * 800)


def test_real_oversized_financial_row_preserves_provenance(
    provider: tuple[OfflineEmbeddingProvider, pytest.MonkeyPatch],
) -> None:
    runtime, _ = provider
    long_cell = "Liquidity provision assessment for valuation and counterparty approval. " * 112
    table = Table(
        rows=(("Code", "Amount", "Description"), ("R", "(£9,250.70)", long_cell)), header_rows=1
    )
    case = fixture("model-runtime-rows", (table_block(table),))
    prepared = prepare_snapshot(case.record, case.attempt, case.selection, successors=())
    chunks = build_chunks(prepared)
    inputs = prepare_passages(chunks, runtime.model, runtime.tokenizer)
    assert len(inputs) > len(chunks.payload.chunks)
    targets = [part for item in inputs for part in item.table if part.row == 1 and part.column == 2]
    spans = [part.cell_span for part in targets]
    assert all(span is not None for span in spans)
    assert (
        "".join(long_cell[span.start : span.end] for span in spans if span is not None) == long_cell
    )
    assert any("(£9,250.70)" in item.text for item in inputs)
    assert any("Header: Description" in item.text for item in inputs)
    assert all(item.tokens <= runtime.model.input_limit for item in inputs)
    assert len(runtime.embed_many(inputs)) == len(inputs)


def test_real_dense_text_respects_context_and_no_truncation(
    provider: tuple[OfflineEmbeddingProvider, pytest.MonkeyPatch],
) -> None:
    runtime, _ = provider
    source = "€1.€2.€3.£9.£8.£7.(4.75).₹125. " * 170 + " Preserve this final sentence."
    case = fixture("model-runtime-text", (text_block(source, section=("Pricing",)),))
    chunks = build_chunks(
        prepare_snapshot(case.record, case.attempt, case.selection, successors=())
    )
    inputs = prepare_passages(chunks, runtime.model, runtime.tokenizer)
    assert len(inputs) > len(chunks.payload.chunks)
    assert any("Section: Pricing" in item.text for item in inputs)
    assert inputs[-1].text.endswith("Preserve this final sentence.")
    assert all(
        item.tokens == runtime.tokenizer.count(item.text) <= runtime.model.input_limit
        for item in inputs
    )
