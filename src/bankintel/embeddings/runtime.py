"""CPU-only ONNX inference from verified bytes. Imported only by embedding callers."""

import importlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from bankintel.embeddings.artifacts import read_artifact
from bankintel.embeddings.contracts import (
    EmbeddingError,
    EmbeddingIssue,
    EmbeddingVector,
    InferenceConfig,
    ModelInput,
    ModelSpec,
    Pooling,
)
from bankintel.embeddings.inputs import ModelTokenCounter, query_input

_ALLOWED_INPUTS = {"input_ids", "attention_mask", "token_type_ids"}


def _libraries() -> tuple[Any, Any, Any]:
    try:
        return (
            importlib.import_module("onnxruntime"),
            importlib.import_module("tokenizers"),
            importlib.import_module("numpy"),
        )
    except (ImportError, OSError):
        raise EmbeddingError(EmbeddingIssue.RUNTIME_UNAVAILABLE) from None


@dataclass(frozen=True)
class LocalTokenizer:
    _engine: Any
    method: str
    kind: Literal["exact"] = "exact"

    def count(self, text: str) -> int:
        return len(self._engine.encode(text, add_special_tokens=True).ids)

    def unknown_count(self, text: str) -> int:
        unknown = self._engine.token_to_id("[UNK]")
        return int(self._engine.encode(text, add_special_tokens=True).ids.count(unknown))

    def encode(self, text: str) -> tuple[list[int], list[int]]:
        encoded = self._engine.encode(text, add_special_tokens=True)
        return list(encoded.ids), list(encoded.type_ids)


class OfflineEmbeddingProvider:
    def __init__(
        self,
        model: ModelSpec,
        config: InferenceConfig,
        tokenizer: LocalTokenizer,
        session: Any,
        numpy: Any,
        input_names: set[str],
        output_name: str,
        pad_id: int,
    ) -> None:
        self.model = model
        self.config = config
        self.tokenizer = tokenizer
        self._session = session
        self._np = numpy
        self._input_names = input_names
        self._output_name = output_name
        self._pad_id = pad_id

    @classmethod
    def load(
        cls, model: ModelSpec, root: Path, *, threads: int = 2, batch_size: int = 8
    ) -> "OfflineEmbeddingProvider":
        data = {artifact.path: read_artifact(root, model, artifact) for artifact in model.artifacts}
        graph = next(raw for name, raw in data.items() if name.endswith(".onnx"))
        ort, tokenizers, numpy = _libraries()
        config = InferenceConfig(
            runtime_version=ort.__version__,
            tokenizer_version=tokenizers.__version__,
            numeric_version=numpy.__version__,
            threads=threads,
            batch_size=batch_size,
        )
        try:
            ort.disable_telemetry_events()
            engine = tokenizers.Tokenizer.from_str(data["tokenizer.json"].decode("utf-8"))
            engine.no_truncation()
            engine.no_padding()
            pad = engine.token_to_id("[PAD]")
            options = ort.SessionOptions()
            options.intra_op_num_threads = threads
            options.inter_op_num_threads = 1
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            options.enable_mem_pattern = False
            session = ort.InferenceSession(
                graph, sess_options=options, providers=["CPUExecutionProvider"]
            )
            names = {entry.name for entry in session.get_inputs()}
            outputs = [entry for entry in session.get_outputs() if len(entry.shape) == 3]
            if (
                pad is None
                or not {"input_ids", "attention_mask"}.issubset(names)
                or not names.issubset(_ALLOWED_INPUTS)
                or len(outputs) != 1
                or session.get_providers() != ["CPUExecutionProvider"]
            ):
                raise EmbeddingError(EmbeddingIssue.MODEL_LOAD)
            tokenizer = LocalTokenizer(
                engine, f"wp-{model.tokenizer_id[:20]}-{tokenizers.__version__.replace('.', '-')}"
            )
            return cls(model, config, tokenizer, session, numpy, names, outputs[0].name, pad)
        except EmbeddingError:
            raise
        except Exception:
            raise EmbeddingError(EmbeddingIssue.MODEL_LOAD) from None

    def counter(self, role: Literal["query", "passage"]) -> ModelTokenCounter:
        return ModelTokenCounter(self.tokenizer, self.model, role)

    def embed_query(self, text: str) -> EmbeddingVector:
        return self.embed((query_input(self.model, self.tokenizer, text),))[0]

    def embed(self, inputs: tuple[ModelInput, ...]) -> tuple[EmbeddingVector, ...]:
        if self._session is None:
            raise EmbeddingError(EmbeddingIssue.RUNTIME_UNAVAILABLE)
        if len(inputs) > self.config.batch_size:
            raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
        if not inputs:
            return ()
        items = []
        masks = []
        type_ids = []
        for item in inputs:
            prefix = self.model.query_prefix if item.kind == "query" else self.model.passage_prefix
            if item.model_id != self.model.model_id or not item.text.startswith(prefix):
                raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
            ids, types = self.tokenizer.encode(item.text)
            if len(ids) > self.model.input_limit:
                raise EmbeddingError(EmbeddingIssue.INPUT_LIMIT)
            if len(ids) != item.tokens:
                raise EmbeddingError(EmbeddingIssue.INVALID_INPUT)
            items.append(ids)
            masks.append([1] * len(ids))
            type_ids.append(types)
        width = max(map(len, items))
        np = self._np
        feed = {
            "input_ids": np.array(
                [row + [self._pad_id] * (width - len(row)) for row in items], dtype=np.int64
            ),
            "attention_mask": np.array(
                [row + [0] * (width - len(row)) for row in masks], dtype=np.int64
            ),
        }
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.array(
                [row + [0] * (width - len(row)) for row in type_ids], dtype=np.int64
            )
        try:
            hidden = self._session.run([self._output_name], feed)[0]
            if hidden.shape != (len(inputs), width, self.model.dimensions):
                raise EmbeddingError(EmbeddingIssue.INVALID_VECTOR)
            if self.model.pooling is Pooling.CLS:
                pooled = hidden[:, 0, :]
            else:
                mask = feed["attention_mask"][..., None]
                pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
            norms = np.linalg.norm(pooled, axis=1)
            if not np.isfinite(norms).all() or (norms <= 0).any():
                raise EmbeddingError(EmbeddingIssue.INVALID_VECTOR)
            rows = (pooled / norms[:, None]).astype(np.float32)
            return tuple(
                EmbeddingVector(
                    model_id=self.model.model_id,
                    segment_id=item.segment_id,
                    dimensions=self.model.dimensions,
                    values=tuple(row.tolist()),
                )
                for item, row in zip(inputs, rows, strict=True)
            )
        except EmbeddingError:
            raise
        except ValidationError:
            raise EmbeddingError(EmbeddingIssue.INVALID_VECTOR) from None
        except Exception:
            raise EmbeddingError(EmbeddingIssue.INFERENCE_FAILED) from None

    def embed_many(self, inputs: tuple[ModelInput, ...]) -> tuple[EmbeddingVector, ...]:
        size = self.config.batch_size
        return tuple(
            vector
            for start in range(0, len(inputs), size)
            for vector in self.embed(inputs[start : start + size])
        )

    def close(self) -> None:
        self._session = None


@contextmanager
def open_model(
    model: ModelSpec, root: Path, *, threads: int = 2, batch_size: int = 8
) -> Iterator[OfflineEmbeddingProvider]:
    provider = OfflineEmbeddingProvider.load(model, root, threads=threads, batch_size=batch_size)
    try:
        yield provider
    finally:
        provider.close()
