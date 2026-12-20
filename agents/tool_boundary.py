"""Tool boundary enforcement for LLM-generated actions (M1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from adapters.sandbox import (
    SandboxViolation,
    require_hitl,
    validate_environment,
    validate_tool_command,
    validate_tool_path,
)
from agents.contracts import AGENT_NAMES

DEFAULT_TOOL_POLICIES: dict[str, dict[str, tuple[str, ...]]] = {
    "spec_review": {
        "tools": ("read_artifact", "write_artifact", "validate_schema"),
        "commands": (),
    },
    "rtl_gen": {
        "tools": ("read_artifact", "write_artifact", "validate_schema", "run_lint"),
        "commands": ("verilator", "yosys"),
    },
    "test_gen": {
        "tools": ("read_artifact", "write_artifact", "validate_schema", "run_sim"),
        "commands": ("iverilog", "vvp"),
    },
}
ALLOWED_TOOL_CALL_KEYS = frozenset(
    {"tool", "path", "command", "env", "action", "approved", "args"}
)


@dataclass
class ToolBoundary:
    agent: str
    workspace: Path
    allowed_tools: Sequence[str] | None = None
    allowed_commands: Sequence[str] | None = None
    allowed_roots: Sequence[Path] | None = None
    max_calls: int = 32
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.agent not in AGENT_NAMES:
            raise SandboxViolation("UNKNOWN_AGENT", f"unknown agent: {self.agent}")
        self.workspace = Path(self.workspace).resolve()
        policy = DEFAULT_TOOL_POLICIES[self.agent]
        self._tools = tuple(self.allowed_tools or policy["tools"])
        self._commands = tuple(self.allowed_commands or policy["commands"])
        roots = self.allowed_roots or (self.workspace,)
        self._roots = tuple(Path(root).resolve() for root in roots)

    def _validate_request_shape(self, tool_call: Mapping[str, Any]) -> None:
        if not isinstance(tool_call, Mapping):
            raise SandboxViolation("TOOL_CALL_INVALID", "tool call must be an object")
        unknown = set(tool_call) - ALLOWED_TOOL_CALL_KEYS
        if unknown:
            raise SandboxViolation(
                "TOOL_CALL_INVALID", f"unknown tool call keys: {sorted(unknown)}"
            )
        tool = tool_call.get("tool")
        if not isinstance(tool, str) or not tool:
            raise SandboxViolation("TOOL_CALL_INVALID", "tool must be a non-empty string")
        if tool not in self._tools:
            raise SandboxViolation(
                "TOOL_NOT_ALLOWED",
                f"tool {tool!r} is not allowlisted for agent {self.agent}",
            )

    def enforce(self, tool_call: Mapping[str, Any]) -> dict[str, Any]:
        """Validate one tool call or raise SandboxViolation; never executes it."""

        self._validate_request_shape(tool_call)
        if len(self.calls) >= self.max_calls:
            raise SandboxViolation(
                "TOOL_CALL_LIMIT", f"agent exceeded max tool calls ({self.max_calls})"
            )
        tool = tool_call["tool"]
        action = tool_call.get("action")
        if action is not None:
            if not isinstance(action, str) or not action:
                raise SandboxViolation(
                    "TOOL_CALL_INVALID", "action must be a non-empty string"
                )
            require_hitl(action, approved=bool(tool_call.get("approved", False)))

        normalized: dict[str, Any] = {"tool": tool}
        if "path" in tool_call:
            raw_path = tool_call["path"]
            if not isinstance(raw_path, str) or not raw_path:
                raise SandboxViolation(
                    "TOOL_CALL_INVALID", "path must be a non-empty string"
                )
            candidate = Path(raw_path)
            if not candidate.is_absolute():
                candidate = self.workspace / candidate
            resolved = validate_tool_path(candidate, self._roots)
            normalized["path"] = resolved.relative_to(self.workspace).as_posix()

        requires_command = tool in ("run_lint", "run_sim")
        if requires_command or "command" in tool_call:
            command = tool_call.get("command")
            if not isinstance(command, list) or not command:
                raise SandboxViolation(
                    "TOOL_CALL_INVALID", "command must be a non-empty array"
                )
            normalized["command"] = list(
                validate_tool_command(command, self._commands)
            )

        if "env" in tool_call:
            env = tool_call["env"]
            if not isinstance(env, Mapping):
                raise SandboxViolation(
                    "TOOL_CALL_INVALID", "env must be an object"
                )
            normalized["env"] = validate_environment(env)

        if action is not None:
            normalized["action"] = action
        record = {**normalized, "allowed": True}
        self.calls.append(record)
        return record

    def evaluate(self, tool_call: Mapping[str, Any]) -> dict[str, Any]:
        """Return allowed/denied record; denied calls are recorded and not executed."""

        try:
            record = self.enforce(tool_call)
            return record
        except SandboxViolation as exc:
            record = {
                "tool": tool_call.get("tool") if isinstance(tool_call, Mapping) else None,
                "allowed": False,
                "code": exc.code,
                "reason": str(exc),
            }
            self.calls.append(record)
            return record
