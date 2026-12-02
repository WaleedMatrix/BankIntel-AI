"""Pinned CPU llama.cpp child process with a bounded, proxy-free loopback gateway."""

import hashlib
import http.client
import json
import os
import secrets
import socket
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic, perf_counter, sleep
from typing import Any

from pydantic import ValidationError

from .artifacts import ModelPin, RuntimePin, model_path, unpack_runtime
from .contracts import (
    MAX_CONTEXT,
    ChatMessage,
    Completion,
    GenerationConfig,
    GenerationError,
    GenerationIssue,
    ModelIdentity,
    PreparedPrompt,
)

_GRAMMAR = r"""
root ::= "{" "\"status\":" (answer | abstain) "}"
answer ::= "\"answer\",\"claims\":[" claim ("," claim){0,3} "]"
abstain ::= "\"abstain\",\"claims\":[]"
claim ::= "{\"source\":\"S" [1-9] [0-9]? "\",\"value\":" string "}"
string ::= "\"" character{1,160} "\""
character ::= [^"\\\x00-\x1f] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4})
""".strip()
_ROUTING_GRAMMAR = r'root ::= "{\"priority\":\"" ("research" | "financial" | "compliance") "\"}"'


class LlamaLocal:
    def __init__(
        self, model: ModelIdentity, process: subprocess.Popen[bytes], port: int, key: str
    ) -> None:
        self.model = model
        self._process = process
        self._port = port
        self._key = key
        self._generation = Lock()
        self.template_sha256 = ""

    @property
    def pid(self) -> int:
        return self._process.pid

    @property
    def alive(self) -> bool:
        return self._process.poll() is None

    def _call(self, route: str, body: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
        if timeout <= 0:
            raise GenerationError(GenerationIssue.TIMEOUT)
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=timeout)
        try:
            conn.request(
                "POST" if body is not None else "GET",
                route,
                body=json.dumps(body) if body is not None else None,
                headers={
                    "Authorization": "Bearer " + self._key,
                    "Content-Type": "application/json",
                    "Connection": "close",
                },
            )
            result = conn.getresponse()
            data = result.read(1_048_577)
            if result.status != 200 or len(data) > 1_048_576:
                raise GenerationError(GenerationIssue.RUNTIME_FAILURE)
            value = json.loads(data)
            if not isinstance(value, dict):
                raise GenerationError(GenerationIssue.RUNTIME_FAILURE)
            return value
        except TimeoutError:
            raise GenerationError(GenerationIssue.TIMEOUT) from None
        except (OSError, ValueError, http.client.HTTPException):
            raise GenerationError(GenerationIssue.RUNTIME_FAILURE) from None
        finally:
            conn.close()

    def await_ready(self) -> None:
        deadline = monotonic() + 45
        while monotonic() < deadline and self._process.poll() is None:
            try:
                self._call("/health", None, 1)
            except GenerationError:
                sleep(0.15)
                continue
            props = self._call("/props", None, 2)
            template = props.get("chat_template")
            if not isinstance(template, str) or not template:
                raise GenerationError(GenerationIssue.RUNTIME_START)
            self.template_sha256 = hashlib.sha256(template.encode("utf-8")).hexdigest()
            return
        raise GenerationError(GenerationIssue.RUNTIME_START)

    def prepare(self, messages: tuple[ChatMessage, ...], timeout: float) -> PreparedPrompt:
        start = monotonic()
        formatted = self._call(
            "/apply-template",
            {
                "messages": [message.model_dump() for message in messages],
                "add_generation_prompt": True,
            },
            min(timeout, 5),
        ).get("prompt")
        if not isinstance(formatted, str):
            raise GenerationError(GenerationIssue.RUNTIME_FAILURE)
        raw = self._call(
            "/tokenize",
            {
                "content": formatted,
                "add_special": True,
                "parse_special": True,
            },
            min(timeout - (monotonic() - start), 5),
        ).get("tokens")
        if not isinstance(raw, list):
            raise GenerationError(GenerationIssue.RUNTIME_FAILURE)
        if len(raw) > MAX_CONTEXT:
            raise GenerationError(GenerationIssue.CONTEXT_LIMIT)
        try:
            return PreparedPrompt(template_sha256=self.template_sha256, tokens=tuple(raw))
        except ValidationError:
            raise GenerationError(GenerationIssue.RUNTIME_FAILURE) from None

    def complete(self, prompt: PreparedPrompt, config: GenerationConfig) -> Completion:
        return self._complete(prompt, config, _GRAMMAR)

    def complete_route(self, prompt: PreparedPrompt) -> Completion:
        return self._complete(
            prompt,
            GenerationConfig(input_tokens=512, output_tokens=32, timeout_seconds=15.0),
            _ROUTING_GRAMMAR,
        )

    def _complete(
        self, prompt: PreparedPrompt, config: GenerationConfig, grammar: str
    ) -> Completion:
        if prompt.template_sha256 != self.template_sha256:
            raise GenerationError(GenerationIssue.INVALID_CONFIGURATION)
        count = len(prompt.tokens)
        if count > config.input_tokens or count + config.output_tokens > config.context_window:
            raise GenerationError(GenerationIssue.CONTEXT_LIMIT)
        if not self._generation.acquire(blocking=False):
            raise GenerationError(GenerationIssue.BUSY)
        started = perf_counter()
        try:
            data = self._call(
                "/completion",
                {
                    "prompt": list(prompt.tokens),
                    "n_predict": config.output_tokens,
                    "temperature": config.temperature,
                    "seed": config.seed,
                    "stream": False,
                    "cache_prompt": False,
                    "grammar": grammar,
                },
                config.timeout_seconds,
            )
            timings = data.get("timings", {})
            if (
                not isinstance(timings, dict)
                or data.get("truncated") is not False
                or data.get("tokens_evaluated") != count
                or data.get("stopped_eos") is None
                and data.get("stop_type") is None
            ):
                raise GenerationError(GenerationIssue.RUNTIME_FAILURE)
            result = Completion.model_validate(
                {
                    "raw": data.get("content"),
                    "input_tokens": data.get("tokens_evaluated"),
                    "output_tokens": data.get("tokens_predicted"),
                    "prompt_ms": timings.get("prompt_ms"),
                    "inference_ms": (perf_counter() - started) * 1000,
                    "truncated": data.get("stop_type") == "limit"
                    or data.get("stopped_limit") is True,
                }
            )
            if result.output_tokens > config.output_tokens:
                raise GenerationError(GenerationIssue.OUTPUT_LIMIT)
            return result
        except GenerationError as error:
            if error.issue is GenerationIssue.TIMEOUT:
                self.close()
            raise
        except ValidationError:
            raise GenerationError(GenerationIssue.RUNTIME_FAILURE) from None
        finally:
            self._generation.release()

    def close(self) -> None:
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=3)


@contextmanager
def open_local(
    model: ModelPin, runtime: RuntimePin, root: Path, *, threads: int = 4
) -> Iterator[LlamaLocal]:
    if not 1 <= threads <= 4:
        raise GenerationError(GenerationIssue.INVALID_CONFIGURATION)
    weights = model_path(root, model)
    with TemporaryDirectory(prefix="bankintel-llama-") as scratch:
        directory = Path(scratch)
        exe = unpack_runtime(root / "runtime", runtime, directory)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reserve:
            reserve.bind(("127.0.0.1", 0))
            port = reserve.getsockname()[1]
        key = secrets.token_urlsafe(24)
        authentication = directory / "api-key"
        authentication.write_text(key + "\n", encoding="ascii")
        env = {
            name: os.environ[name] for name in ("SystemRoot", "TEMP", "TMP") if name in os.environ
        }
        env.update({"HOME": scratch, "LD_LIBRARY_PATH": str(exe.parent), "LC_ALL": "C.UTF-8"})
        try:
            process = subprocess.Popen(
                [
                    str(exe),
                    "--model",
                    str(weights),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--api-key-file",
                    str(authentication),
                    "--offline",
                    "--no-webui",
                    "--no-context-shift",
                    "--no-warmup",
                    "--ctx-size",
                    str(MAX_CONTEXT),
                    "--threads",
                    str(threads),
                    "--threads-batch",
                    str(threads),
                    "--parallel",
                    "1",
                    "--n-gpu-layers",
                    "0",
                ],
                cwd=exe.parent,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            raise GenerationError(GenerationIssue.RUNTIME_START) from None
        local = LlamaLocal(model.identity, process, port, key)
        try:
            local.await_ready()
            yield local
        finally:
            local.close()
