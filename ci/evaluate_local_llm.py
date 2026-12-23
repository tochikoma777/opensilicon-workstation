"""Minimal local open-source LLM evaluation CLI (M1).

Supported providers:
- ollama: real local Ollama endpoint (100% local, zero paid API)
- openai_compatible: OpenAI-compatible endpoint (vLLM/Ollama/LM Studio/self-hosted API;
  API key only from environment variable, never stored or reported)
- fixture: deterministic offline interface-test provider (NOT an LLM)

Never fabricates model outputs or token numbers. When Ollama is unreachable or
the requested model is absent, the report records "unavailable" with a reason.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shlex
import sys
import tempfile
from typing import Any, Sequence

from agents import FixtureProvider, run_agent
from agents.providers import OllamaProvider, OpenAICompatibleProvider
from orchestrator.event_store import EventStore

ROOT = Path(__file__).resolve().parents[1]

SAMPLES: list[dict[str, Any]] = [
    {
        "id": "spec_review_uart",
        "agent": "spec_review",
        "stage": "S0",
        "inputs": {
            "mode": "validate",
            "requirements": "一个 UART，115200 波特率，APB 接口，50MHz 时钟。",
            "spec": "顶层 uart_top；APB 32-bit；波特分频 434；8N1；FIFO 深度 8。",
        },
        "feedback_directives": [],
    },
    {
        "id": "rtl_gen_feedback",
        "agent": "rtl_gen",
        "stage": "S1",
        "inputs": {
            "requirements": "一个 UART，115200 波特率，APB 接口，50MHz 时钟。",
            "spec": "TX FIFO 深度 8；溢出时置 overflow_flag 并保持计数。",
            "rtl": "",
        },
        "feedback_directives": [
            {
                "annotation_id": "cmt-eval-1",
                "file": "rtl/uart_rx.v",
                "lines": [42, 45],
                "comment": "@agent 溢出时置 overflow_flag 并保持计数值",
            }
        ],
    },
]


def _command_line() -> str:
    argv = list(getattr(sys, "orig_argv", []))
    if argv:
        return shlex.join(argv)
    return shlex.join(["python", *sys.argv])


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def run_evaluation(
    *,
    provider_name: str,
    model: str | None,
    host: str,
    temperature: float,
    seed: int,
    output: Path,
    base_url: str | None = None,
    api_key_env: str = "OSW_LLM_API_KEY",
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    if provider_name == "ollama":
        provider: Any = OllamaProvider(
            model=model or "qwen2.5:0.5b-instruct",
            host=host,
            timeout_seconds=timeout_seconds,
        )
    elif provider_name == "openai_compatible":
        provider = OpenAICompatibleProvider(
            model=model or "local-model",
            base_url=base_url or host,
            api_key_env=api_key_env,
            timeout_seconds=timeout_seconds,
        )
    elif provider_name == "fixture":
        provider = FixtureProvider(model=model or "fixture-v1")
    else:
        raise ValueError(f"unsupported provider: {provider_name}")

    probe = provider.probe()
    available = bool(probe.get("available"))
    if (
        provider_name in ("ollama", "openai_compatible")
        and available
        and probe.get("model_present") is False
    ):
        available = False
        probe = {
            **probe,
            "reason": (
                f"requested model {provider.model!r} not present at endpoint; "
                f"available models={probe.get('models', [])}"
            ),
        }
    command = _command_line()
    if provider_name == "ollama":
        provider_kind = "local_llm"
        boundary = "本地开源 LLM 路径：Ollama 端点与本地模型；零付费、零云外联。"
    elif provider_name == "openai_compatible":
        provider_kind = "openai_compatible_endpoint"
        boundary = (
            "OpenAI-compatible 端点（vLLM/Ollama/LM Studio/自备 API）；密钥仅从环境变量读取、"
            "不入库不写入报告；自备远端 API 时数据发往该端点，不代表本地零外联。"
        )
    else:
        provider_kind = "fixture_not_llm"
        boundary = (
            "fixture 是确定性离线接口测试 provider，不是 LLM；其样本输出仅证明契约/校验/事件链可运行，"
            "不代表模型质量或真实 LLM 指标。"
        )
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "kind": "local_llm_eval",
        "generated_at": _utc_now(),
        "command": command,
        "argv": list(sys.argv),
        "python": platform.python_version(),
        "provider": provider_name,
        "provider_kind": provider_kind,
        "model": provider.model,
        "temperature": temperature,
        "seed": seed,
        "host": host if provider_name == "ollama" else None,
        "base_url": (base_url or host) if provider_name == "openai_compatible" else None,
        "api_key_env": api_key_env if provider_name == "openai_compatible" else None,
        "api_key_present": bool(probe.get("api_key_present"))
        if provider_name == "openai_compatible"
        else None,
        "probe": probe,
        "status": "ok" if available else "unavailable",
        "boundary": boundary,
        "samples": [],
    }
    if not available:
        report["reason"] = probe.get("reason") or "provider unavailable"
        report["boundary"] = (
            f"未获得 + 原因：{report['reason']}。"
            + report["boundary"]
        )
        report["samples"] = [
            {
                "id": sample["id"],
                "agent": sample["agent"],
                "stage": sample["stage"],
                "status": "not_run",
                "reason": report["reason"],
                "output": None,
                "invocation": None,
            }
            for sample in SAMPLES
        ]
    else:
        with tempfile.TemporaryDirectory(prefix="osw-m1-eval-") as tmp:
            tmp_path = Path(tmp)
            workspace = tmp_path / "workspace"
            workspace.mkdir()
            with EventStore(tmp_path / "events.sqlite3") as store:
                for sample in SAMPLES:
                    result = run_agent(
                        sample["agent"],
                        store=store,
                        run_id=f"eval-{sample['id']}",
                        stage=sample["stage"],
                        provider=provider,
                        inputs=sample["inputs"],
                        run_options={
                            "model": provider.model,
                            "temperature": temperature,
                            "seed": seed,
                            "timeout_seconds": timeout_seconds,
                        },
                        workspace=workspace,
                        feedback_directives=sample["feedback_directives"],
                    )
                    report["samples"].append(
                        {
                            "id": sample["id"],
                            "agent": sample["agent"],
                            "stage": sample["stage"],
                            "status": result["status"],
                            "degraded": result["degraded"],
                            "reason": result["reason"],
                            "output": result["output"],
                            "invocation": result["invocation"],
                            "context": {
                                "digest": result["context"]["digest"],
                                "total_tokens": result["context"]["total_tokens"],
                                "tokens_by_layer": result["context"]["tokens_by_layer"],
                            },
                        }
                    )
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ci.evaluate_local_llm")
    parser.add_argument(
        "--provider",
        choices=("ollama", "openai_compatible", "fixture"),
        default="ollama",
    )
    parser.add_argument("--model")
    parser.add_argument("--host", default="http://127.0.0.1:11434")
    parser.add_argument("--base-url")
    parser.add_argument("--api-key-env", default="OSW_LLM_API_KEY")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument(
        "--output", default="evidence/m1/local-llm-eval.json"
    )
    args = parser.parse_args(argv)
    model = args.model or os.environ.get("OSW_LLM_MODEL") or None
    base_url = args.base_url
    if base_url is None and args.provider == "openai_compatible":
        base_url = os.environ.get("OSW_LLM_BASE_URL")
    report = run_evaluation(
        provider_name=args.provider,
        model=model,
        host=args.host,
        temperature=args.temperature,
        seed=args.seed,
        output=Path(args.output),
        base_url=base_url,
        api_key_env=args.api_key_env,
        timeout_seconds=args.timeout,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
