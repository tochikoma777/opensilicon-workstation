"""Common Adapter lifecycle contract."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence


class AdapterError(RuntimeError):
    """Adapter lifecycle or configuration failure."""


@dataclass(frozen=True)
class AdapterContext:
    workspace: Path
    config_file: str
    pdk_root: Path
    run_tag: str
    baseline: Mapping[str, float] = field(default_factory=dict)
    noise_profiles: Mapping[str, Any] = field(default_factory=dict)
    threads: int | None = None


@dataclass(frozen=True)
class PreparedExecution:
    command: tuple[str, ...]
    cwd: Path
    workspace: Path
    run_tag: str
    run_dir: Path


@dataclass(frozen=True)
class ExecutionOutcome:
    returncode: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False


class Adapter(ABC):
    @abstractmethod
    def prepare(self, ctx: AdapterContext) -> PreparedExecution:
        raise NotImplementedError

    @abstractmethod
    def run(self) -> ExecutionOutcome:
        raise NotImplementedError

    @abstractmethod
    def collect(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def metrics(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def evidence(self) -> dict[str, Any]:
        raise NotImplementedError


Executor = Any
Command = Sequence[str]
