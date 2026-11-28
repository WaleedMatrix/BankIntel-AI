"""Explicit CPU ONNX sequence classification using only verified local assets."""

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

from bankintel.embeddings.artifacts import read_artifact
from bankintel.embeddings.contracts import EmbeddingError, EmbeddingIssue, InferenceConfig
from bankintel.embeddings.runtime import _libraries
from bankintel.retrieval.rerank_contracts import (
    CrossEncoderSpec,
    PairInput,
    RerankError,
    RerankIssue,
)


def pair_digest(query: str, evidence: str) -> str:
    payload = json.dumps([query, evidence], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(("bankintel:pair:v1\0" + payload).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class PairTokenizer:
    engine: Any
    sha256: str

    def count_single(self, text: str) -> int:
        return len(self.engine.encode(text, add_special_tokens=False).ids)

    def count_pair(self, query: str, evidence: str) -> int:
        return len(self.engine.encode(query, evidence, add_special_tokens=True).ids)

    def encode(self, query: str, evidence: str) -> tuple[list[int], list[int]]:
        encoding = self.engine.encode(query, evidence, add_special_tokens=True)
        return list(encoding.ids), list(encoding.type_ids)


class OfflineReranker:
    def __init__(
        self,
        model: CrossEncoderSpec,
        config: InferenceConfig,
        tokenizer: PairTokenizer,
        session: Any,
        np: Any,
        pad: int,
    ) -> None:
        self.model = model
        self.config = config
        self.tokenizer = tokenizer
        self._session = session
        self._np = np
        self._pad = pad
        self._lock = Lock()

    @classmethod
    def load(
        cls, model: CrossEncoderSpec, root: Path, *, threads: int = 2, batch_size: int = 8
    ) -> "OfflineReranker":
        if not 1 <= threads <= 8 or not 1 <= batch_size <= 32:
            raise RerankError(RerankIssue.INVALID_CONFIGURATION)
        try:
            files = {
                artifact.path: read_artifact(root, model, artifact) for artifact in model.artifacts
            }
            ort, tokenizers, np = _libraries()
        except EmbeddingError as error:
            raise RerankError(
                {
                    EmbeddingIssue.ARTIFACT_MISSING: RerankIssue.ARTIFACT_MISSING,
                    EmbeddingIssue.ARTIFACT_INTEGRITY: RerankIssue.ARTIFACT_INTEGRITY,
                    EmbeddingIssue.RUNTIME_UNAVAILABLE: RerankIssue.MODEL_UNAVAILABLE,
                }.get(error.issue, RerankIssue.MODEL_LOAD)
            ) from None
        try:
            ort.disable_telemetry_events()
            tokenizer = tokenizers.Tokenizer.from_str(files["tokenizer.json"].decode("utf-8"))
            tokenizer.no_truncation()
            tokenizer.no_padding()
            pad = tokenizer.token_to_id("[PAD]")
            options = ort.SessionOptions()
            options.intra_op_num_threads = threads
            options.inter_op_num_threads = 1
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            options.enable_mem_pattern = False
            session = ort.InferenceSession(
                files["onnx/model.onnx"], sess_options=options, providers=["CPUExecutionProvider"]
            )
            inputs = {item.name for item in session.get_inputs() if item.type == "tensor(int64)"}
            outputs = session.get_outputs()
            if (
                pad is None
                or inputs != {"input_ids", "attention_mask", "token_type_ids"}
                or len(session.get_inputs()) != 3
                or len(outputs) != 1
                or outputs[0].name != "logits"
                or outputs[0].type != "tensor(float)"
                or session.get_providers() != ["CPUExecutionProvider"]
                or tokenizer.num_special_tokens_to_add(True) != 3
            ):
                raise RerankError(RerankIssue.MODEL_LOAD)
            config = InferenceConfig(
                runtime_version=ort.__version__,
                tokenizer_version=tokenizers.__version__,
                numeric_version=np.__version__,
                threads=threads,
                batch_size=batch_size,
            )
            return cls(
                model, config, PairTokenizer(tokenizer, model.tokenizer_id), session, np, pad
            )
        except Exception:
            raise RerankError(RerankIssue.MODEL_LOAD) from None

    def _batch(self, pairs: tuple[PairInput, ...]) -> tuple[float, ...]:
        ids, types = [], []
        for pair in pairs:
            ref = pair.reference
            values, segments = self.tokenizer.encode(pair.query, pair.evidence)
            if len(values) > self.model.pair_limit:
                raise RerankError(RerankIssue.PAIR_LIMIT)
            if (
                ref.model_id != self.model.model_id
                or ref.token_count != len(values)
                or ref.input_sha256 != pair_digest(pair.query, pair.evidence)
                or ref.query_tokens != self.tokenizer.count_single(pair.query)
                or ref.evidence_tokens != self.tokenizer.count_single(pair.evidence)
                or ref.special_tokens != 3
                or len(segments) != len(values)
            ):
                raise RerankError(RerankIssue.INVALID_CONFIGURATION)
            ids.append(values)
            types.append(segments)
        width = max(map(len, ids))
        np = self._np
        feed = {
            "input_ids": np.array(
                [row + [self._pad] * (width - len(row)) for row in ids], dtype=np.int64
            ),
            "attention_mask": np.array(
                [[1] * len(row) + [0] * (width - len(row)) for row in ids], dtype=np.int64
            ),
            "token_type_ids": np.array(
                [row + [0] * (width - len(row)) for row in types], dtype=np.int64
            ),
        }
        try:
            scores = self._session.run(["logits"], feed)[0]
            if scores.shape != (len(pairs), 1) or not np.isfinite(scores).all():
                raise RerankError(RerankIssue.INVALID_SCORE)
            return tuple(float(value) for value in scores[:, 0])
        except RerankError:
            raise
        except Exception:
            raise RerankError(RerankIssue.INFERENCE_FAILED) from None

    def score(self, pairs: tuple[PairInput, ...]) -> tuple[float, ...]:
        if len(pairs) > 256:
            raise RerankError(RerankIssue.PAIR_LIMIT)
        with self._lock:
            if self._session is None:
                raise RerankError(RerankIssue.MODEL_UNAVAILABLE)
            size = self.config.batch_size
            return tuple(
                score
                for offset in range(0, len(pairs), size)
                for score in self._batch(pairs[offset : offset + size])
            )

    def close(self) -> None:
        with self._lock:
            self._session = None


@contextmanager
def open_reranker(
    model: CrossEncoderSpec, root: Path, *, threads: int = 2, batch_size: int = 8
) -> Iterator[OfflineReranker]:
    provider = OfflineReranker.load(model, root, threads=threads, batch_size=batch_size)
    try:
        yield provider
    finally:
        provider.close()
