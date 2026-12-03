"""Model gateway regressions using controlled HTTP and child-process boundaries."""

import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from bankintel.generation import runtime
from bankintel.generation.contracts import (
    MAX_CONTEXT,
    ChatMessage,
    GenerationConfig,
    GenerationError,
    GenerationIssue,
    PreparedPrompt,
)
from scripts.provision_generation import registry


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> tuple[runtime.LlamaLocal, Mock, Mock]:
    process = Mock(spec=subprocess.Popen, pid=431)
    process.poll.return_value = None
    client = Mock()
    monkeypatch.setattr(runtime.http.client, "HTTPConnection", Mock(return_value=client))
    local = runtime.LlamaLocal(registry().model("qwen").identity, process, 9988, "synthetic")
    local.template_sha256 = "a" * 64
    return local, process, client


@pytest.mark.parametrize(
    ("status", "body", "issue"),
    [
        (503, b"{}", GenerationIssue.RUNTIME_FAILURE),
        (200, b"x" * 1_048_577, GenerationIssue.RUNTIME_FAILURE),
        (200, b"[]", GenerationIssue.RUNTIME_FAILURE),
        (200, b"private unstructured reply", GenerationIssue.RUNTIME_FAILURE),
    ],
)
def test_gateway_rejects_untrusted_or_unbounded_http_replies(
    gateway: tuple[runtime.LlamaLocal, Mock, Mock],
    status: int,
    body: bytes,
    issue: GenerationIssue,
) -> None:
    local, _, client = gateway
    client.getresponse.return_value = Mock(status=status, **{"read.return_value": body})
    with pytest.raises(GenerationError, match=f"^{issue.value}$"):
        local.prepare((), 1)
    client.getresponse.return_value.read.assert_called_once_with(1_048_577)
    client.close.assert_called_once()


def test_gateway_does_not_start_http_after_deadline(
    gateway: tuple[runtime.LlamaLocal, Mock, Mock],
) -> None:
    local, _, client = gateway
    with pytest.raises(GenerationError, match="timeout"):
        local.prepare((), 0)
    client.request.assert_not_called()


@pytest.mark.parametrize(
    ("payloads", "issue"),
    [
        ([{}], "runtime_failure"),
        ([{"prompt": "p"}, {"tokens": "untrusted"}], "runtime_failure"),
        ([{"prompt": "p"}, {"tokens": [1] * (MAX_CONTEXT + 1)}], "context_limit"),
        ([{"prompt": "p"}, {"tokens": [None]}], "runtime_failure"),
    ],
)
def test_gateway_requires_authoritative_tokenizer_output(
    gateway: tuple[runtime.LlamaLocal, Mock, Mock],
    monkeypatch: pytest.MonkeyPatch,
    payloads: list[dict[str, object]],
    issue: str,
) -> None:
    local, _, _ = gateway
    request = Mock(side_effect=payloads)
    monkeypatch.setattr(local, "_call", request)
    with pytest.raises(GenerationError, match=issue):
        local.prepare((ChatMessage(role="user", content="Synthetic lookup"),), 1)
    assert request.call_args_list[0].args[0] == "/apply-template"
    if len(payloads) == 2:
        assert request.call_args_list[1].args[:2] == (
            "/tokenize",
            {"content": "p", "add_special": True, "parse_special": True},
        )


def test_router_completion_budget_and_failure_recovery(
    gateway: tuple[runtime.LlamaLocal, Mock, Mock], monkeypatch: pytest.MonkeyPatch
) -> None:
    local, _, _ = gateway
    prompt = PreparedPrompt(template_sha256=local.template_sha256, tokens=(1, 2))
    reply = {
        "content": '{"priority":"financial"}',
        "tokens_evaluated": 2,
        "tokens_predicted": 33,
        "truncated": False,
        "stop_type": "eos",
        "timings": {"prompt_ms": 0.5},
    }
    request = Mock(return_value=reply)
    monkeypatch.setattr(local, "_call", request)
    with pytest.raises(GenerationError, match="context_limit"):
        local.complete_route(prompt.model_copy(update={"tokens": (1,) * 513}))
    request.assert_not_called()
    with local._generation, pytest.raises(GenerationError, match="busy"):
        local.complete(prompt, GenerationConfig())
    request.assert_not_called()
    with pytest.raises(GenerationError, match="output_limit"):
        local.complete_route(prompt)
    reply["content"] = None
    with pytest.raises(GenerationError, match="runtime_failure"):
        local.complete_route(prompt)
    reply.update(content='{"priority":"financial"}', tokens_predicted=6, stop_type="limit")
    completion = local.complete_route(prompt)
    assert completion.truncated and completion.output_tokens == 6
    route, body, timeout = request.call_args.args
    assert route == "/completion" and body["n_predict"] == 32 and timeout == 15.0
    assert body["stream"] is False and body["cache_prompt"] is False
    assert "financial" in body["grammar"]


def test_runtime_retries_health_and_rejects_invalid_template(
    gateway: tuple[runtime.LlamaLocal, Mock, Mock], monkeypatch: pytest.MonkeyPatch
) -> None:
    local, process, _ = gateway
    request = Mock(side_effect=[GenerationError(GenerationIssue.RUNTIME_FAILURE), {}, {}])
    delay = Mock()
    monkeypatch.setattr(local, "_call", request)
    monkeypatch.setattr(runtime, "sleep", delay)
    with pytest.raises(GenerationError, match="runtime_start"):
        local.await_ready()
    assert [call.args[0] for call in request.call_args_list] == ["/health", "/health", "/props"]
    delay.assert_called_once_with(0.15)
    process.poll.return_value = 1
    request.reset_mock()
    with pytest.raises(GenerationError, match="runtime_start"):
        local.await_ready()
    request.assert_not_called()
    assert local.pid == 431 and not local.alive


@pytest.mark.parametrize("launch_error", [False, True])
def test_launcher_keeps_credentials_and_process_local_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, launch_error: bool
) -> None:
    pins = registry()
    model, pin = pins.model("qwen"), pins.runtime()
    weights = tmp_path / "synthetic.gguf"
    unpack = Mock(side_effect=lambda source, spec, scratch: scratch / "llama-server")
    monkeypatch.setattr(runtime, "unpack_runtime", unpack)
    monkeypatch.setattr(runtime, "model_path", Mock(return_value=weights))
    monkeypatch.setattr(runtime.LlamaLocal, "await_ready", Mock())
    process = Mock(spec=subprocess.Popen)
    process.poll.return_value = None
    process.wait.side_effect = [subprocess.TimeoutExpired("test-child", 3), 0]
    launcher = Mock(side_effect=OSError("internal startup diagnostic") if launch_error else None)
    launcher.return_value = process
    monkeypatch.setattr(runtime.subprocess, "Popen", launcher)
    with pytest.raises(GenerationError, match="invalid_configuration"):
        with runtime.open_local(model, pin, tmp_path, threads=0):
            pytest.fail("Invalid configuration must not launch")
    unpack.assert_not_called()
    if launch_error:
        with pytest.raises(GenerationError, match="^runtime_start$"):
            with runtime.open_local(model, pin, tmp_path):
                pytest.fail("A failed child launch must not yield a gateway")
        process.terminate.assert_not_called()
    else:
        with runtime.open_local(model, pin, tmp_path, threads=2) as local:
            command = launcher.call_args.args[0]
            assert command[command.index("--host") + 1] == "127.0.0.1"
            assert command[command.index("--model") + 1] == str(weights)
            assert command[command.index("--n-gpu-layers") + 1] == "0"
            assert command[command.index("--threads") + 1] == "2"
            assert "--offline" in command and "--no-webui" in command
            key_file = Path(command[command.index("--api-key-file") + 1])
            assert key_file.read_text(encoding="ascii").strip()
            assert local.alive
        process.terminate.assert_called_once()
        process.kill.assert_called_once()
        assert process.wait.call_count == 2
    assert not Path(launcher.call_args.kwargs["cwd"]).exists()
