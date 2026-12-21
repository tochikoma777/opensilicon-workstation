"""Local LLM provider adapters: Ollama (real local path) and offline fixture."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
import re
import time
from typing import Any, Mapping, Protocol
from urllib import error as url_error
from urllib import request as url_request

from agents.context import estimate_tokens


class ProviderUnavailable(RuntimeError):
    """Raised when a local LLM provider cannot serve a request."""


@dataclass(frozen=True)
class LLMRequest:
    agent: str
    system_prompt: str
    user_prompt: str
    model: str
    temperature: float
    seed: int
    output_schema: Mapping[str, Any]
    timeout_seconds: float = 30.0
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMResponse:
    provider: str
    model: str
    text: str
    parsed: dict[str, Any] | None
    prompt_tokens: int | None
    completion_tokens: int | None
    cost_est: float | None
    latency_ms: int
    tool_calls: tuple[dict[str, Any], ...] = ()


class LLMProvider(Protocol):
    provider_name: str
    model: str

    def probe(self) -> dict[str, Any]: ...

    def generate(self, request: LLMRequest) -> LLMResponse: ...


def extract_json_object(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", stripped, re.DOTALL)
    if fenced:
        stripped = fenced.group(1).strip()
    try:
        value = json.loads(stripped)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end <= start:
            return None
        try:
            value = json.loads(stripped[start : end + 1])
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None


class OllamaProvider:
    """Minimal 100% local Ollama chat adapter (no paid API, no cloud)."""

    provider_name = "ollama"

    def __init__(
        self,
        model: str = "qwen2.5:0.5b-instruct",
        *,
        host: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 30.0,
    ):
        self.model = model
        self.host = host.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def probe(self) -> dict[str, Any]:
        url = f"{self.host}/api/tags"
        try:
            with url_request.urlopen(url, timeout=min(2.0, self.timeout_seconds)) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (url_error.URLError, OSError, json.JSONDecodeError) as exc:
            return {
                "available": False,
                "provider": self.provider_name,
                "endpoint": self.host,
                "reason": f"ollama endpoint unreachable: {exc}",
            }
        models = []
        for item in payload.get("models", []) if isinstance(payload, dict) else []:
            name = item.get("name") if isinstance(item, Mapping) else None
            if name:
                models.append(name)
        return {
            "available": True,
            "provider": self.provider_name,
            "endpoint": self.host,
            "models": models,
            "requested_model": self.model,
            "model_present": self.model in models or not models,
        }

    def generate(self, request: LLMRequest) -> LLMResponse:
        url = f"{self.host}/api/chat"
        body = {
            "model": request.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "options": {
                "temperature": request.temperature,
                "seed": request.seed,
            },
        }
        http_request = url_request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        started = time.monotonic()
        try:
            with url_request.urlopen(
                http_request, timeout=request.timeout_seconds
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (url_error.URLError, url_error.HTTPError, OSError, json.JSONDecodeError) as exc:
            raise ProviderUnavailable(f"ollama generate failed: {exc}") from exc
        latency_ms = int((time.monotonic() - started) * 1000)
        if not isinstance(payload, Mapping):
            raise ProviderUnavailable("ollama returned a non-object response")
        message = payload.get("message")
        text = ""
        if isinstance(message, Mapping):
            content = message.get("content")
            if isinstance(content, str):
                text = content
        prompt_tokens = payload.get("prompt_eval_count")
        completion_tokens = payload.get("eval_count")
        return LLMResponse(
            provider=self.provider_name,
            model=request.model,
            text=text,
            parsed=extract_json_object(text),
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=(
                completion_tokens if isinstance(completion_tokens, int) else None
            ),
            cost_est=0.0,
            latency_ms=latency_ms,
        )


class OpenAICompatibleProvider:
    """OpenAI-compatible chat completions endpoint (D18 provider abstraction).

    Supports local vLLM / Ollama / LM Studio and a user-supplied API endpoint.
    The API key is read only from an environment variable and is never stored,
    logged, or embedded in reports.
    """

    provider_name = "openai_compatible"

    def __init__(
        self,
        model: str = "local-model",
        *,
        base_url: str = "http://127.0.0.1:8000/v1",
        api_key_env: str = "OSW_OPENAI_API_KEY",
        timeout_seconds: float = 30.0,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = os.environ.get(self.api_key_env)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def probe(self) -> dict[str, Any]:
        url = f"{self.base_url}/models"
        api_key_present = bool(os.environ.get(self.api_key_env))
        http_request = url_request.Request(url, headers=self._headers(), method="GET")
        try:
            with url_request.urlopen(
                http_request, timeout=min(2.0, self.timeout_seconds)
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (url_error.URLError, url_error.HTTPError, OSError, json.JSONDecodeError) as exc:
            return {
                "available": False,
                "provider": self.provider_name,
                "endpoint": self.base_url,
                "api_key_env": self.api_key_env,
                "api_key_present": api_key_present,
                "reason": f"openai-compatible endpoint unreachable: {exc}",
            }
        models = []
        data = payload.get("data", []) if isinstance(payload, Mapping) else []
        for item in data:
            name = item.get("id") if isinstance(item, Mapping) else None
            if isinstance(name, str) and name:
                models.append(name)
        return {
            "available": True,
            "provider": self.provider_name,
            "endpoint": self.base_url,
            "api_key_env": self.api_key_env,
            "api_key_present": api_key_present,
            "models": models,
            "requested_model": self.model,
            "model_present": self.model in models or not models,
            "is_llm": True,
            "boundary": (
                "OpenAI-compatible 端点需由负责人配置；密钥仅经环境变量读取、不入库、不写入报告；"
                "自备远端 API 时数据会发往该端点"
            ),
        }

    def generate(self, request: LLMRequest) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"
        body = {
            "model": request.model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": request.temperature,
            "seed": request.seed,
            "stream": False,
        }
        http_request = url_request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        started = time.monotonic()
        try:
            with url_request.urlopen(
                http_request, timeout=request.timeout_seconds
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (url_error.URLError, url_error.HTTPError, OSError, json.JSONDecodeError) as exc:
            raise ProviderUnavailable(f"openai-compatible generate failed: {exc}") from exc
        latency_ms = int((time.monotonic() - started) * 1000)
        if not isinstance(payload, Mapping):
            raise ProviderUnavailable("openai-compatible returned a non-object response")
        choices = payload.get("choices")
        text = ""
        if isinstance(choices, list) and choices and isinstance(choices[0], Mapping):
            message = choices[0].get("message")
            if isinstance(message, Mapping) and isinstance(message.get("content"), str):
                text = message["content"]
        usage = payload.get("usage")
        prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, Mapping) else None
        completion_tokens = (
            usage.get("completion_tokens") if isinstance(usage, Mapping) else None
        )
        return LLMResponse(
            provider=self.provider_name,
            model=request.model,
            text=text,
            parsed=extract_json_object(text),
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=(
                completion_tokens if isinstance(completion_tokens, int) else None
            ),
            cost_est=None,
            latency_ms=latency_ms,
        )


class FixtureProvider:
    """Deterministic offline provider for CI/interface tests.

    This is explicitly NOT an LLM. It never produces model-quality claims and
    is labeled provider='fixture' in every invocation and report.
    """

    provider_name = "fixture"
    model = "fixture-v1"

    def __init__(self, model: str = "fixture-v1"):
        self.model = model

    def probe(self) -> dict[str, Any]:
        return {
            "available": True,
            "provider": self.provider_name,
            "requested_model": self.model,
            "is_llm": False,
            "reason": "deterministic offline fixture provider (not an LLM; CI interface test only)",
        }

    def _responses(self, request: LLMRequest) -> list[dict[str, str]]:
        directives = request.metadata.get("feedback_directives", []) or []
        responses = []
        for item in directives:
            if isinstance(item, Mapping):
                annotation_id = item.get("annotation_id") or item.get("id")
            else:
                annotation_id = item
            if isinstance(annotation_id, str) and annotation_id:
                responses.append(
                    {
                        "annotation_id": annotation_id,
                        "status": "fixed",
                        "response": "Deterministic fixture response (not an LLM).",
                    }
                )
        return responses

    def generate(self, request: LLMRequest) -> LLMResponse:
        started = time.monotonic()
        responses = self._responses(request)
        if request.agent == "SpecReview":
            mode = request.metadata.get("mode", "validate")
            if mode not in ("generate", "validate", "validate_degraded", "extract_minimal"):
                mode = "validate"
            output: dict[str, Any] = {
                "schema_version": "1.0",
                "agent": "SpecReview",
                "mode": mode,
                "summary": "Deterministic fixture SpecReview output (not an LLM).",
                "completeness_score": 0.75,
                "ambiguities": [],
                "missing": [],
                "contradictions": [],
                "functional_assertions": [
                    {
                        "id": "FA-1",
                        "expression": "assert property (@(posedge clk) reset_req |=> !busy);",
                        "description": "fixture assertion",
                    }
                ],
                "trace_matrix": [],
                "responses": responses,
                "user_source_modified": False,
            }
        elif request.agent == "RTLGen":
            output = {
                "schema_version": "1.0",
                "agent": "RTLGen",
                "summary": "Deterministic fixture RTLGen output (not an LLM).",
                "files": [
                    {
                        "path": "rtl/fixture_unit.v",
                        "content": "module fixture_unit(input wire clk, input wire rst_n);\nendmodule\n",
                        "language": "verilog",
                    }
                ],
                "responses": responses,
                "user_source_modified": False,
            }
        elif request.agent == "TestGen":
            output = {
                "schema_version": "1.0",
                "agent": "TestGen",
                "summary": "Deterministic fixture TestGen output (not an LLM).",
                "tests": [
                    {
                        "name": "fixture_smoke",
                        "file": "tb/fixture_tb.v",
                        "content": "module fixture_tb;\ninitial begin $finish; end\nendmodule\n",
                        "covers": ["FA-1"],
                    }
                ],
                "responses": responses,
                "user_source_modified": False,
            }
        else:
            raise ProviderUnavailable(f"fixture provider does not support agent {request.agent}")
        text = json.dumps(output, ensure_ascii=False, sort_keys=True)
        latency_ms = int((time.monotonic() - started) * 1000)
        return LLMResponse(
            provider=self.provider_name,
            model=request.model or self.model,
            text=text,
            parsed=output,
            prompt_tokens=estimate_tokens(request.system_prompt + request.user_prompt),
            completion_tokens=estimate_tokens(output),
            cost_est=0.0,
            latency_ms=latency_ms,
        )


def get_provider(name: str, **kwargs: Any) -> LLMProvider:
    if name == "ollama":
        return OllamaProvider(**kwargs)
    if name == "openai_compatible":
        return OpenAICompatibleProvider(**kwargs)
    if name == "fixture":
        return FixtureProvider(**kwargs)
    raise ProviderUnavailable(
        f"Unknown provider {name!r}; supported providers are 'ollama', "
        "'openai_compatible' and 'fixture'"
    )
