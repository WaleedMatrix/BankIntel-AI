"""Mandatory genuine CPU inference on a separately provisioned runner."""

import os
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from bankintel.generation.context import messages
from bankintel.generation.contracts import GenerationConfig, GenerationError, GenerationIssue
from bankintel.generation.evidence import collect, question_slots
from bankintel.generation.runtime import LlamaLocal, open_local
from bankintel.generation.verification import parse
from scripts.provision_generation import registry
from tests.unit.test_grounded_generation import BODY, QUERY
from tests.unit.test_rerank import candidate


@pytest.fixture(scope="module")
def local_model() -> Iterator[LlamaLocal]:
    root = os.environ.get("BANKINTEL_GENERATION_ROOT")
    key = os.environ.get("BANKINTEL_GENERATION_MODEL")
    assert root and key, "Provision verified artifacts and set the two validation variables"
    original = socket.socket.connect

    def loopback_only(sock: socket.socket, address: Any) -> None:
        assert isinstance(address, tuple) and address[0] == "127.0.0.1"
        original(sock, address)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(socket.socket, "connect", loopback_only)
        pins = registry()
        with open_local(pins.model(key), pins.runtime(), Path(root)) as model:
            yield model


def test_genuine_structured_cpu_completion_and_token_budget(local_model: LlamaLocal) -> None:
    slots = question_slots(QUERY)
    fact = collect((candidate(BODY),), slots).facts[0]
    prompt = local_model.prepare(messages(QUERY, slots, {"S1": fact}), 5)
    smaller = local_model.prepare(messages(QUERY, slots, {}), 5)
    assert 40 < len(prompt.tokens) and len(smaller.tokens) < len(prompt.tokens)
    completion = local_model.complete(prompt, GenerationConfig())
    assert completion.input_tokens == len(prompt.tokens)
    assert 0 < completion.output_tokens <= 96 and not completion.truncated
    assert parse(completion.raw).status in {"answer", "abstain"}
    blocked = prompt.model_copy(update={"tokens": (1,) * 2049})
    with pytest.raises(GenerationError, match=GenerationIssue.CONTEXT_LIMIT):
        local_model.complete(blocked, GenerationConfig())
