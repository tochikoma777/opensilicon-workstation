"""Degradation decisions for unavailable LLM or manual operator mode."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExecutionMode:
    mode: str
    degraded: bool
    reason: str
    requires_manual: bool


def choose_execution_mode(
    *,
    llm_available: bool,
    manual_available: bool = True,
    reason: str | None = None,
) -> ExecutionMode:
    if llm_available:
        return ExecutionMode(
            mode="agent",
            degraded=False,
            reason="LLM provider available",
            requires_manual=False,
        )
    if not manual_available:
        return ExecutionMode(
            mode="blocked",
            degraded=True,
            reason=reason or "LLM unavailable and manual operator fallback disabled",
            requires_manual=True,
        )
    return ExecutionMode(
        mode="manual",
        degraded=True,
        reason=reason or "LLM unavailable; degrade to operator-driven manual mode",
        requires_manual=True,
    )
