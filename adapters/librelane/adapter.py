"""Thin Dockerized LibreLane CLI adapter."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
from typing import Any, Callable, Mapping

from adapters.base import (
    Adapter,
    AdapterContext,
    AdapterError,
    ExecutionOutcome,
    PreparedExecution,
)
from adapters.config import AdapterConfig, load_adapter_config
from adapters.expr import evaluate_exit_criteria
from adapters.librelane.parser import (
    collect_artifacts,
    find_primary_gds,
    parse_run_metrics,
    scan_log_files,
)
from adapters.sandbox import SandboxPolicy, build_sandbox_command

PLACEHOLDER = re.compile(r"\$\{([A-Z_]+)\}")
RUN_TAG_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")
DEFAULT_ADAPTER_CONFIG = Path(__file__).with_name("adapter.yaml")


def default_executor(prepared: PreparedExecution, timeout_seconds: float) -> ExecutionOutcome:
    try:
        completed = subprocess.run(
            list(prepared.command),
            cwd=prepared.cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout_seconds,
        )
        return ExecutionOutcome(completed.returncode, completed.stdout, completed.stderr)
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return ExecutionOutcome(-1, stdout, stderr, timed_out=True)
    except OSError as exc:
        raise AdapterError(f"Cannot execute LibreLane container: {exc}") from exc


class LibreLaneAdapter(Adapter):
    def __init__(
        self,
        adapter_config_path: Path | str = DEFAULT_ADAPTER_CONFIG,
        *,
        executor: Callable[[PreparedExecution], ExecutionOutcome] | None = None,
        require_locked: bool = True,
    ):
        self.config_path = Path(adapter_config_path)
        self.config: AdapterConfig = load_adapter_config(
            self.config_path, require_locked=require_locked
        )
        if executor is None:
            timeout_seconds = self.config.timeout_min * 60
            self._executor = lambda prepared: default_executor(prepared, timeout_seconds)
        else:
            self._executor = executor
        self._ctx: AdapterContext | None = None
        self._prepared: PreparedExecution | None = None
        self._outcome: ExecutionOutcome | None = None
        self._collected: dict[str, Any] | None = None
        self._metrics: dict[str, Any] | None = None

    def _substitute(self, token: str, mapping: Mapping[str, str]) -> str:
        def replace(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in mapping:
                raise AdapterError(f"Unknown run placeholder: {key}")
            return mapping[key]

        return PLACEHOLDER.sub(replace, token)

    def prepare(self, ctx: AdapterContext) -> PreparedExecution:
        if self.config.version_pin is None or self.config.image_digest is None:
            raise AdapterError(
                "ADAPTER_NOT_LOCKED: version_pin and image_digest must be measured and filled before execution"
            )
        workspace = ctx.workspace.resolve()
        pdk_root = ctx.pdk_root.resolve()
        config_file = Path(ctx.config_file)
        if config_file.is_absolute() or ".." in config_file.parts:
            raise AdapterError("config_file must be a relative path inside the workspace")
        config_path = workspace / config_file
        if not config_path.is_file():
            raise AdapterError(f"LibreLane config does not exist: {config_path}")
        if not pdk_root.is_dir():
            raise AdapterError(f"PDK root does not exist: {pdk_root}")
        if not RUN_TAG_PATTERN.fullmatch(ctx.run_tag):
            raise AdapterError("run_tag contains unsupported characters")
        container = self.config.container
        workdir = container["workdir"]
        pdk_mount = container["pdk_root"]
        mapping = {
            "WORKSPACE": workdir,
            "PDK_ROOT": pdk_mount,
            "RUN_TAG": ctx.run_tag,
            "CONFIG": f"{workdir}/{config_file.as_posix()}",
            "THREADS": str(ctx.threads or 4),
        }
        run_args = [self._substitute(part, mapping) for part in self.config.run]
        policy = SandboxPolicy.from_adapter_config(
            self.config, workspace=workspace, pdk_root=pdk_root
        )
        command = list(build_sandbox_command(policy, run_args))
        prepared = PreparedExecution(
            command=tuple(command),
            cwd=workspace,
            workspace=workspace,
            run_tag=ctx.run_tag,
            run_dir=workspace / "runs" / ctx.run_tag,
        )
        self._ctx = ctx
        self._prepared = prepared
        return prepared

    def run(self) -> ExecutionOutcome:
        if self._prepared is None or self._ctx is None:
            raise AdapterError("prepare must be called before run")
        outcome = self._executor(self._prepared)
        self._outcome = outcome
        workspace = self._prepared.workspace
        (workspace / f"adapter-{self._prepared.run_tag}.stdout.log").write_text(
            outcome.stdout, encoding="utf-8"
        )
        (workspace / f"adapter-{self._prepared.run_tag}.stderr.log").write_text(
            outcome.stderr, encoding="utf-8"
        )
        return outcome

    def collect(self) -> dict[str, Any]:
        if self._prepared is None or self._outcome is None:
            raise AdapterError("run must be called before collect")
        run_dir = self._prepared.run_dir
        if not run_dir.is_dir():
            raw_metrics: dict[str, Any] = {}
            normalized = {metric: None for metric in self.config.metrics}
        else:
            raw_metrics, normalized = parse_run_metrics(run_dir)
        log_files = sorted(run_dir.rglob("*.log")) if run_dir.is_dir() else []
        progress = scan_log_files(
            log_files,
            text_chunks=(self._outcome.stdout, self._outcome.stderr),
            anchors=self.config.progress_anchors,
        )
        gds_path = find_primary_gds(run_dir) if run_dir.is_dir() else None
        collected = {
            "run_dir": str(run_dir),
            "raw_metrics": raw_metrics,
            "metric_values": normalized,
            "progress": progress,
            "primary_gds": str(gds_path) if gds_path else None,
            "artifacts": collect_artifacts(self._prepared.workspace),
        }
        self._collected = collected
        return collected

    def _metric_verdict(self, metric: str, value: Any) -> str:
        schema = self.config.metric_schema[metric]
        threshold = schema["threshold"]
        if value is None or threshold is None:
            return "INCONCLUSIVE"
        direction = schema["direction"]
        try:
            if direction == "higher_is_better":
                passed = value >= threshold
            elif direction == "lower_is_better":
                passed = value <= threshold
            else:
                passed = value == threshold
        except TypeError:
            return "ERROR"
        return "PASS" if passed else "FAIL"

    def metrics(self) -> dict[str, Any]:
        if self._collected is None or self._ctx is None:
            raise AdapterError("collect must be called before metrics")
        result: dict[str, Any] = {}
        values = self._collected["metric_values"]
        for metric in self.config.metrics:
            schema = self.config.metric_schema[metric]
            value = values.get(metric)
            baseline = self._ctx.baseline.get(metric)
            delta = None
            if (
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and isinstance(baseline, (int, float))
                and not isinstance(baseline, bool)
            ):
                delta = value - baseline
            profile = self._ctx.noise_profiles.get(metric)
            comparison = "available" if profile is not None else "unevaluated"
            result[metric] = {
                "value": value,
                "unit": schema["unit"],
                "direction": schema["direction"],
                "threshold": schema["threshold"],
                "baseline": baseline,
                "delta": delta,
                "verdict": self._metric_verdict(metric, value),
                "noise_profile": profile,
                "comparison": comparison,
            }
        self._metrics = result
        return result

    def evidence(self) -> dict[str, Any]:
        if self._collected is None or self._metrics is None or self._prepared is None:
            raise AdapterError("collect and metrics must be called before evidence")
        metric_values = {
            metric: data["value"] for metric, data in self._metrics.items()
        }
        return {
            "adapter": self.config.name,
            "run_tag": self._prepared.run_tag,
            "returncode": self._outcome.returncode if self._outcome else -1,
            "timed_out": bool(self._outcome.timed_out) if self._outcome else False,
            "progress": self._collected["progress"],
            "primary_gds": self._collected["primary_gds"],
            "metrics": self._metrics,
            "exit_criteria": evaluate_exit_criteria(
                self.config.exit_criteria, metric_values
            ),
            "artifacts": self._collected["artifacts"],
        }
