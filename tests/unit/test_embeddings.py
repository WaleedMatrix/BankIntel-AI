import hashlib
import math
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Literal
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from bankintel.documents.extraction import Table
from bankintel.embeddings import artifacts, runtime
from bankintel.embeddings.artifacts import ModelRegistry, bundle_directory, provision, read_artifact
from bankintel.embeddings.contracts import (
    Artifact,
    EmbeddingError,
    EmbeddingIssue,
    EmbeddingVector,
    ModelSpec,
    Pooling,
    TableLocation,
)
from bankintel.embeddings.inputs import ModelTokenCounter, prepare_passages, query_input
from bankintel.embeddings.runtime import OfflineEmbeddingProvider
from bankintel.retrieval.chunking import build_chunks
from bankintel.retrieval.contracts import ChunkSet, Span
from bankintel.retrieval.evidence import prepare_snapshot
from scripts.chunking_fixtures import fixture, table_block, text_block
from scripts.evaluate_embeddings import metrics
from scripts.provision_embedding import models


class Counter:
    method = "test-counter"
    kind: Literal["exact"] = "exact"

    def count(self, text: str) -> int:
        return len(text) + 2


def _test_model() -> ModelSpec:
    return models().resolve("e5").model_copy(update={"input_limit": 96})


def _test_chunks(text: str) -> ChunkSet:
    case = fixture("synthetic-input", (text_block(text, section=("Limits",)),))
    return build_chunks(prepare_snapshot(case.record, case.attempt, case.selection, successors=()))


def test_registry_metadata_and_artifact_verification(tmp_path: Path) -> None:
    original = models()
    assert len({model.model_id for model in original.models}) == 3
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.MODEL_NOT_REGISTERED):
        original.resolve("unknown")
    bge, e5, minilm = original.models
    assert bge.tokenizer_id == e5.tokenizer_id != minilm.tokenizer_id
    assert bge.artifact_manifest_sha256 != e5.artifact_manifest_sha256
    assert [model.input_limit for model in original.models] == [512, 512, 256]
    assert e5.passage_prefix == "passage: " and minilm.query_prefix == ""
    content = b"synthetic verified contents"
    artifacts = tuple(
        Artifact(path=name, sha256=hashlib.sha256(content).hexdigest(), size=len(content))
        for name in ("tokenizer.json", "model.onnx", "README.md")
    )
    model = e5.model_copy(update={"artifacts": artifacts})
    duplicate = ModelRegistry(models=(model, model))
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.MODEL_NOT_REGISTERED):
        duplicate.resolve(model.key)
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.ARTIFACT_MISSING):
        OfflineEmbeddingProvider.load(model, tmp_path)
    directory = bundle_directory(tmp_path, model)
    directory.mkdir(parents=True)
    for artifact in artifacts:
        (directory / artifact.path).write_bytes(content)
        assert read_artifact(tmp_path, model, artifact) == content
    # The replay verifies all existing assets without creating a network request.
    provision(tmp_path, model)
    (directory / "model.onnx").write_bytes(content + b"x")
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.ARTIFACT_INTEGRITY):
        provision(tmp_path, model)
    with pytest.raises(ValidationError):
        Artifact(path="../graph.onnx", sha256="a" * 64, size=5)
    with pytest.raises(ValidationError):
        ModelSpec.model_validate_json(
            model.model_copy(update={"artifacts": artifacts[:1]}).model_dump_json()
        )


def test_role_prefix_count_and_inputs_are_reproducible() -> None:
    model = _test_model()
    counter = Counter()
    assert ModelTokenCounter(counter, model, "query").count("") == 0
    assert ModelTokenCounter(counter, model, "query").kind == "exact"
    query = query_input(model, counter, "Validate the amount")
    assert query.text == "query: Validate the amount"
    assert ModelTokenCounter(counter, model, "query").count("Validate the amount") == query.tokens
    assert (
        ModelTokenCounter(counter, model, "query").method
        != ModelTokenCounter(counter, model, "passage").method
    )
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.INVALID_INPUT):
        query_input(model, counter, " ")
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.INPUT_LIMIT):
        query_input(model, counter, "long " * 80)
    text = "Record the due-date amount and threshold (₹15.25). " * 8 + "This suffix remains."
    chunks = _test_chunks(text)
    segments = prepare_passages(chunks, model, counter)
    assert all(item.text.startswith("passage: Section: Limits") for item in segments)
    assert segments[-1].text.endswith("This suffix remains.")
    assert all(item.tokens == len(item.text) + 2 <= 96 for item in segments)
    assert {item.parent_chunk_id for item in segments} == {chunks.payload.chunks[0].chunk_id}
    assert [(item.sequence, item.input_sha256, item.segment_id) for item in segments] == [
        (item.sequence, item.input_sha256, item.segment_id)
        for item in prepare_passages(chunks, model, counter)
    ]
    assert (
        "".join(
            text[loc.span.start : loc.span.end] for item in segments for loc in item.original_text
        )
        == text
    )
    changed = model.model_copy(update={"revision": "9" * 40})
    assert changed.model_id != model.model_id
    assert prepare_passages(chunks, changed, counter)[0].segment_id != segments[0].segment_id


def test_table_cell_offsets_and_empty_amounts() -> None:
    long = "coverage " * 60
    table = Table(
        rows=(("Description", "Amount", "Details"), ("Cash", "(£20.25)", long), ("Other", "", "")),
        header_rows=1,
    )
    case = fixture("oversized-table-input", (table_block(table),))
    chunks = build_chunks(
        prepare_snapshot(case.record, case.attempt, case.selection, successors=())
    )
    inputs = prepare_passages(chunks, _test_model(), Counter())
    assert any("(£20.25)" in item.text for item in inputs)
    spans = tuple(
        ref.cell_span for item in inputs for ref in item.table if ref.row == 1 and ref.column == 2
    )
    assert all(span is not None for span in spans)
    assert "".join(long[span.start : span.end] for span in spans if span is not None) == long
    other = [item for item in inputs if any(ref.row == 2 for ref in item.table)]
    assert other and any('""' in item.text for item in other)
    with pytest.raises(ValidationError):
        TableLocation(block_index=0, row=1, cell_span=Span(start=0, end=1))


@pytest.mark.parametrize(
    "values", [(0.0, 0.0), (1.0,), (math.inf, 1.0), (math.nan, 1.0), (1.0, 1.0)]
)
def test_invalid_vectors_and_dimensions(values: tuple[float, ...]) -> None:
    with pytest.raises(ValidationError):
        EmbeddingVector(model_id="a" * 64, segment_id="b" * 64, dimensions=2, values=values)


def test_expected_metrics_and_scope_does_not_calibrate_unanswerables() -> None:
    results = metrics({"a": 2, "b": 1}, ("x", "b", "y", "a"))
    assert results["recall@1"] == 0
    assert results["recall@3"] == 0.5
    assert results["recall@10"] == 1
    assert results["precision@10"] == 0.5
    assert results["mrr@10"] == 0.5
    assert results["ndcg@10"] == pytest.approx(
        (1 / math.log2(3) + 3 / math.log2(5)) / (3 + 1 / math.log2(3))
    )
    with pytest.raises(ValueError):
        metrics({}, ())


def _stage_test_graph(tmp_path: Path) -> ModelSpec:
    content = b"synthetic graph, tokenizer and notice"
    artifacts = tuple(
        Artifact(path=name, sha256=hashlib.sha256(content).hexdigest(), size=len(content))
        for name in ("tokenizer.json", "model.onnx", "README.md")
    )
    model = _test_model().model_copy(update={"artifacts": artifacts})
    dest = bundle_directory(tmp_path, model)
    dest.mkdir(parents=True)
    for artifact in artifacts:
        (dest / artifact.path).write_bytes(content)
    return model


def _mock_cpu(monkeypatch: pytest.MonkeyPatch) -> tuple[MagicMock, MagicMock, MagicMock]:
    graph = MagicMock()
    graph.get_inputs.return_value = [
        SimpleNamespace(name=name) for name in ("input_ids", "attention_mask", "token_type_ids")
    ]
    graph.get_outputs.return_value = [SimpleNamespace(name="hidden", shape=[None, None, 384])]
    graph.get_providers.return_value = ["CPUExecutionProvider"]
    hidden = graph.run.return_value.__getitem__.return_value
    hidden.shape = (1, 15, 384)
    np = MagicMock()
    norms = np.linalg.norm.return_value
    np.isfinite.return_value.all.return_value = True
    norms.__le__.return_value = SimpleNamespace(any=lambda: False)
    row = SimpleNamespace(tolist=lambda: [1.0, *([0.0] * 383)])
    pooled_arrays = (
        hidden.__getitem__.return_value,
        hidden.__mul__.return_value.sum.return_value.__truediv__.return_value,
    )
    for pooled in pooled_arrays:
        pooled.__truediv__.return_value.astype.return_value = [row]
    tokenizer = MagicMock()
    tokenizer.token_to_id.side_effect = lambda name: 0 if name == "[PAD]" else 1
    tokenizer.encode.side_effect = lambda text, **_: SimpleNamespace(
        ids=[101, *([4] * len(text)), 102], type_ids=[0] * (len(text) + 2)
    )
    lib = MagicMock()
    lib.__version__ = "1.0"
    lib.Tokenizer.from_str.return_value = tokenizer
    ort = MagicMock()
    ort.__version__ = "1.0"
    ort.InferenceSession.return_value = graph
    np.__version__ = "1.0"
    monkeypatch.setattr(runtime, "_libraries", lambda: (ort, lib, np))
    return ort, graph, np


@pytest.mark.parametrize("pooling", [Pooling.CLS, Pooling.MEAN])
def test_bounded_cpu_adapter_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pooling: Pooling
) -> None:
    model = _stage_test_graph(tmp_path).model_copy(update={"pooling": pooling})
    ort, graph, np = _mock_cpu(monkeypatch)
    with runtime.open_model(model, tmp_path, threads=3, batch_size=1) as provider:
        verified_graph = read_artifact(tmp_path, model, model.artifacts[1])
        assert ort.InferenceSession.call_args.args == (verified_graph,)
        assert ort.InferenceSession.call_args.kwargs["providers"] == ["CPUExecutionProvider"]
        ort.disable_telemetry_events.assert_called_once()
        q = query_input(model, provider.tokenizer, "Policy")
        assert q.tokens == 15
        assert provider.tokenizer.unknown_count(q.text) == 0
        assert provider.counter("query").count("Policy") == q.tokens
        assert provider.embed(()) == ()
        vec = provider.embed_query("Policy")
        assert vec.model_id == model.model_id and vec.segment_id == q.segment_id
        assert vec.values[0] == 1.0
        assert provider.embed_many((q, q)) == (vec, vec)
        _, feed = graph.run.call_args.args
        assert set(feed) == {"input_ids", "attention_mask", "token_type_ids"}
        assert np.array.call_count >= 3

        for invalid in (
            q.model_copy(update={"tokens": 1}),
            q.model_copy(update={"model_id": "1" * 64}),
            q.model_copy(update={"text": "No prefix"}),
        ):
            with pytest.raises(EmbeddingError, match=EmbeddingIssue.INVALID_INPUT):
                provider.embed((invalid,))
        with pytest.raises(EmbeddingError, match=EmbeddingIssue.INVALID_INPUT):
            provider.embed((q, q))
        qlong = q.model_copy(update={"text": q.text * 20})
        with pytest.raises(EmbeddingError, match=EmbeddingIssue.INPUT_LIMIT):
            provider.embed((qlong,))
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.RUNTIME_UNAVAILABLE):
        provider.embed((q,))


def test_runtime_reports_safe_loader_and_inference_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = _stage_test_graph(tmp_path)
    with monkeypatch.context() as guard:

        def unavailable(name: str) -> None:
            raise ImportError(name)

        guard.setattr(runtime.importlib, "import_module", unavailable)
        with pytest.raises(EmbeddingError, match=EmbeddingIssue.RUNTIME_UNAVAILABLE):
            runtime.OfflineEmbeddingProvider.load(model, tmp_path)
    ort, graph, np = _mock_cpu(monkeypatch)
    graph.get_providers.return_value = ["UnauthorizedExecutionProvider"]
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.MODEL_LOAD):
        runtime.OfflineEmbeddingProvider.load(model, tmp_path)
    graph.get_providers.return_value = ["CPUExecutionProvider"]
    with runtime.open_model(model, tmp_path) as loaded:
        q = query_input(model, loaded.tokenizer, "Policy")
        hidden = graph.run.return_value.__getitem__.return_value
        hidden.shape = (1, 13, 384)
        with pytest.raises(EmbeddingError, match=EmbeddingIssue.INVALID_VECTOR):
            loaded.embed((q,))
        hidden.shape = (1, 15, 384)
        np.isfinite.return_value.all.return_value = False
        with pytest.raises(EmbeddingError, match=EmbeddingIssue.INVALID_VECTOR):
            loaded.embed((q,))
        graph.run.side_effect = RuntimeError("private details")
        with pytest.raises(EmbeddingError, match=EmbeddingIssue.INFERENCE_FAILED) as rejected:
            loaded.embed((q,))
        assert "private details" not in str(rejected.value)
    ort.InferenceSession.side_effect = ValueError("private graph")
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.MODEL_LOAD):
        runtime.OfflineEmbeddingProvider.load(model, tmp_path)


def test_operator_provision_checks_expected_sizes_and_official_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert artifacts._download_url("https://cdn-lfs.hf.co/verified-artifact")
    for url in (
        "http://huggingface.co/file",
        "https://huggingface.co.invalid/file",
        "https://name@huggingface.co/file",
    ):
        assert not artifacts._download_url(url)
    base = models().resolve("e5")
    body = b"fixture download"
    files = tuple(
        Artifact(path=item.path, size=len(body), sha256=hashlib.sha256(body).hexdigest())
        for item in base.artifacts
    )
    model = base.model_copy(update={"artifacts": files})
    opener = MagicMock()
    opener.open.side_effect = lambda *args, **kwargs: BytesIO(body)
    monkeypatch.setattr(artifacts, "build_opener", lambda *handlers: opener)
    provision(tmp_path, model)
    assert opener.open.call_count == len(files)
    assert all(read_artifact(tmp_path, model, item) == body for item in files)
    assert all(
        "https://huggingface.co/intfloat/e5-small-v2/resolve/" in c.args[0].full_url
        for c in opener.open.call_args_list
    )
    opener.open.side_effect = lambda *args, **kwargs: BytesIO(body + b"unexpected")
    with pytest.raises(EmbeddingError, match=EmbeddingIssue.ARTIFACT_INTEGRITY):
        provision(tmp_path / "bad", model)
    assert not (bundle_directory(tmp_path / "bad", model) / files[0].path).exists()
