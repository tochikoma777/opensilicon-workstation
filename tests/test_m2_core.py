"""M2 core semantics: noise discipline, FixLoop back edges, formal layer, D18 provider."""

from __future__ import annotations

from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import threading
from uuid import uuid4

import pytest

from agents.providers import (
    LLMRequest,
    OpenAICompatibleProvider,
    ProviderUnavailable,
    get_provider,
)
from ci.calibrate_noise import main as calibrate_main
from ci.evaluate_local_llm import run_evaluation as run_llm_evaluation
from ci.noise import calibrate_noise_profile
from orchestrator import EventStore, Orchestrator, StageStatus
from orchestrator.contracts import ContractError, create_manifest
from orchestrator.formal import formal_layer_projection
from orchestrator.noise import evaluate_criterion, validate_noise_profile

NOISE_PROFILE = {
    "design_id": "uart_apb",
    "pdk_id": "sky130a",
    "method": "paired>=11",
    "n_runs": 11,
    "calibrated": True,
    "profiles": [
        {"metric": "wns_ns", "T_low": -0.02, "T_high": 0.02, "seed_set_ref": "seed-1"},
        {"metric": "area_um2", "T_low": -50.0, "T_high": 50.0, "seed_set_ref": "seed-1"},
    ],
}


def make_manifest(run_id: str) -> dict:
    return create_manifest(
        {
            "run_id": run_id,
            "input_snapshot": {
                "source_digests": [{"path_or_uri": "demo/uart_apb/spec.md", "sha256": "a" * 64}],
                "resolved_config": {"pdk": "sky130a", "threads": 1},
                "dag_revision": "dag-v1",
                "policy_revision": "policy-v1",
                "pdk": {"id": "sky130a", "digest": "volare-sky130a-golden"},
                "tools": [
                    {
                        "name": "librelane",
                        "version_commit": "golden-commit",
                        "image_digest": "sha256:golden",
                    }
                ],
                "environment": {
                    "threads": 1,
                    "cpu_arch": "x86_64",
                    "build": "container",
                    "seed_set": [1, 2],
                    "env_allowlist": [],
                },
                "llm": {"mode": "disabled"},
            },
            "parent_run_id": None,
            "retry_of": None,
            "approvals": [],
            "reproduce_command": f"osw reproduce {run_id}",
            "created_at": "2026-12-21T00:00:00Z",
        }
    )


class Harness:
    def __init__(
        self,
        orch: Orchestrator,
        run_id: str = "run-1",
        *,
        skipped: set[str] | None = None,
        fix_loop_policy: dict | None = None,
    ):
        self.orch = orch
        self.run_id = run_id
        self.skipped = skipped or {"S0", "S1", "S2'", "S5b"}
        self.fixer_policy = fix_loop_policy

    def cmd(
        self,
        command: str,
        payload: dict | None = None,
        *,
        actor: str = "system",
    ) -> dict:
        return self.orch.handle(
            command,
            run_id=self.run_id,
            payload=payload or {},
            idempotency_key=f"key-{uuid4().hex}",
            actor=actor,
        )

    def create_and_start(self) -> None:
        skip_nodes = [
            {"node_id": node_id, "reason": f"skipped in M2 core test: {node_id}"}
            for node_id in sorted(self.skipped)
        ]
        payload: dict = {"manifest": make_manifest(self.run_id), "skipped_nodes": skip_nodes}
        if self.fixer_policy is not None:
            payload["fix_loop_policy"] = self.fixer_policy
        self.cmd("create_run", payload)
        self.cmd("start_run")

    def approve(self, gate: str) -> None:
        self.cmd("open_gate", {"node_id": gate})
        state = self.orch.replay(self.run_id)
        self.cmd(
            "submit_review",
            {"gate": gate, "decision": "approve", "comment": "golden approval", **state.binding},
            actor="ci-bot",
        )

    def execute_stage(self, node_id: str, status: str = "SUCCEEDED", result: dict | None = None) -> None:
        self.cmd("schedule_node", {"node_id": node_id})
        self.cmd("start_node", {"node_id": node_id})
        self.cmd("record_intent", {"node_id": node_id, "intent": {"command": "librelane"}})
        self.cmd(
            "record_result",
            {
                "node_id": node_id,
                "status": status,
                "result": result or {"exit_code": 0 if status == "SUCCEEDED" else 1},
            },
        )

    def advance_to(self, target: str, *, target_status: str = "FAILED") -> None:
        for node_id in self.orch.dag.topological_order:
            if node_id == target:
                self.execute_stage(node_id, target_status)
                return
            spec = self.orch.dag.node(node_id)
            if node_id in self.skipped:
                continue
            if spec.kind == "gate":
                self.approve(node_id)
            else:
                self.execute_stage(node_id)


def new_store(tmp_path: Path) -> EventStore:
    tmp_path.mkdir(parents=True, exist_ok=True)
    return EventStore(tmp_path / "events.sqlite3")


def test_noise_profile_calibration_requires_eleven_runs_and_uses_measured_deltas(tmp_path):
    metrics = {
        "effective_clock_period_ns": 1.25,
        "wns_ns": 0.1,
        "area_um2": 1000.0,
        "power_proxy_mw": 10.0,
        "wire_length_um": 4000.0,
    }
    few = calibrate_noise_profile(
        [metrics, metrics], design_id="uart_apb", pdk_id="sky130a"
    )
    assert few["calibrated"] is False
    assert few["profiles"] == []
    assert validate_noise_profile(few)["calibrated"] is False

    runs = [
        {**metrics, "wns_ns": 0.1 + index * 0.002} for index in range(11)
    ]
    calibrated = calibrate_noise_profile(
        runs, design_id="uart_apb", pdk_id="sky130a", seed_set_ref="seed-1"
    )
    normalized = validate_noise_profile(calibrated)
    assert normalized["calibrated"] is True
    assert normalized["n_runs"] == 11
    wns = next(item for item in normalized["profiles"] if item["metric"] == "wns_ns")
    assert wns["T_low"] == pytest.approx(0.0)
    assert wns["T_high"] == pytest.approx(0.02)

    input_files = []
    for index, run in enumerate(runs):
        path = tmp_path / f"run-{index}.json"
        path.write_text(json.dumps(run), encoding="utf-8")
        input_files.append(str(path))
    profile_output = tmp_path / "profile.json"
    assert (
        calibrate_main(
            [
                "--design",
                "uart_apb",
                "--pdk",
                "sky130a",
                "--profile-output",
                str(profile_output),
                *input_files,
            ]
        )
        == 0
    )
    written = json.loads(profile_output.read_text(encoding="utf-8"))
    assert written["calibrated"] is True


def test_noise_profile_validation_and_uncalibrated_never_claims_better_or_worse():
    with pytest.raises(ContractError):
        validate_noise_profile({**NOISE_PROFILE, "n_runs": 2})
    bad_interval = deepcopy(NOISE_PROFILE)
    bad_interval["profiles"][0]["T_low"] = 1.0
    bad_interval["profiles"][0]["T_high"] = 0.5
    with pytest.raises(ContractError):
        validate_noise_profile(bad_interval)
    normalized = validate_noise_profile(NOISE_PROFILE)
    assert normalized["calibrated"] is True
    assert normalized["n_runs"] == 11

    uncalibrated = evaluate_criterion(
        metric="wns_ns",
        baseline=-0.1,
        current=-0.2,
        threshold=0.0,
        profile=None,
    )
    assert uncalibrated["result"] == "unevaluated"
    assert uncalibrated["class"] == "unevaluated"
    assert uncalibrated["comparison_allowed"] is False
    assert uncalibrated["display_verdict"] == "unevaluated"

    within = evaluate_criterion(
        metric="wns_ns",
        baseline=-0.1,
        current=-0.11,
        threshold=0.0,
        profile=normalized,
    )
    assert within["result"] == "within_noise"
    assert within["class"] == "noise"
    assert within["display_verdict"] == "noise"
    assert within["comparison_allowed"] is False

    outside = evaluate_criterion(
        metric="wns_ns",
        baseline=-0.1,
        current=-0.2,
        threshold=0.0,
        profile=normalized,
    )
    assert outside["result"] == "fail"
    assert outside["class"] == "clear"
    assert outside["comparison_allowed"] is True
    assert outside["display_verdict"] == "degraded"


def test_fix_loop_auto_then_manual_confirmation_noise_suppression_and_stale(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-fixloop")
        h.create_and_start()
        h.cmd("record_noise_profile", {"noise_profile": NOISE_PROFILE})
        h.advance_to("S9", target_status="FAILED")

        # T 未标定以外的：先验证噪声内被抑制，不改状态
        before = orch.replay("run-fixloop")
        assert before.nodes["S9"].status == StageStatus.FAILED
        suppressed = h.cmd(
            "request_back_edge",
            {
                "from_node": "S9",
                "to_node": "S5",
                "reason": "WNS noise-level drift",
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.1,
                        "current": -0.11,
                        "threshold": 0.0,
                        "direction": "higher_is_better",
                    }
                ],
            },
        )
        types = [event["type"] for event in suppressed["events"]]
        assert "NoiseSuppressed" in types
        assert "BackEdgeTriggered" not in types
        state = orch.replay("run-fixloop")
        assert state.nodes["S9"].status == StageStatus.FAILED
        assert len(state.noise_suppressed) == 1
        assert state.noise_suppressed[0]["reason"] == "within_noise"

        # 差异在 T 外：首轮自动回边，STALE 级联与旧批准失效
        first = h.cmd(
            "request_back_edge",
            {
                "from_node": "S9",
                "to_node": "S5",
                "reason": "WNS -0.1ns outside measured T",
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.1,
                        "current": -0.2,
                        "threshold": 0.0,
                        "direction": "higher_is_better",
                    }
                ],
            },
        )
        types = [event["type"] for event in first["events"]]
        assert "FixLoopIterationStarted" in types
        assert "BackEdgeTriggered" in types
        assert "NodeStaled" in types
        assert "ApprovalExpired" in types
        iteration = next(
            event for event in first["events"] if event["type"] == "FixLoopIterationStarted"
        )
        assert iteration["payload"]["mode"] == "auto"
        assert iteration["payload"]["iteration"] == 1
        assert iteration["payload"]["budget"]["auto_used"] == 1
        assert iteration["payload"]["budget"]["manual_used"] == 0
        state = orch.replay("run-fixloop")
        assert state.nodes["S5"].status == StageStatus.STALE
        assert state.nodes["G5"].status == StageStatus.STALE
        assert state.nodes["G5"].approval is None
        assert state.nodes["G5"].approval_expired is True
        assert len(state.fix_loop_iterations) == 1
        assert len(state.back_edges) == 1

        # 第二轮需要人工确认；未确认拒绝，确认后以 manual 模式执行
        for node_id in ("S5", "S6", "S7", "S8", "S9"):
            h.execute_stage(node_id, "FAILED" if node_id == "S9" else "SUCCEEDED")
            if node_id == "S5":
                h.approve("G4")
            if node_id == "S6":
                h.approve("G5")
        with pytest.raises(ContractError) as excinfo:
            h.cmd(
                "request_back_edge",
                {
                    "from_node": "S9",
                    "to_node": "S5",
                    "reason": "second round without confirmation",
                    "metrics": [
                        {
                            "metric": "wns_ns",
                            "baseline": -0.2,
                            "current": -0.3,
                            "threshold": 0.0,
                            "direction": "higher_is_better",
                        }
                    ],
                },
            )
        assert excinfo.value.code == "HUMAN_CONFIRMATION_REQUIRED"
        second = h.cmd(
            "request_back_edge",
            {
                "from_node": "S9",
                "to_node": "S5",
                "reason": "second round human confirmed",
                "human_confirmed": True,
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.2,
                        "current": -0.3,
                        "threshold": 0.0,
                        "direction": "higher_is_better",
                    }
                ],
            },
            actor="human",
        )
        iteration = next(
            event for event in second["events"] if event["type"] == "FixLoopIterationStarted"
        )
        assert iteration["payload"]["mode"] == "manual"
        assert iteration["payload"]["human_confirmed"] is True
        assert iteration["payload"]["budget"]["manual_used"] == 1
        assert iteration["payload"]["iteration"] == 2
        state = orch.replay("run-fixloop")
        assert sum(1 for event in store.list_events("run-fixloop") if event["type"] == "BackEdgeTriggered") == 2


def test_back_edge_without_noise_profile_is_suppressed_unevaluated(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-unevaluated")
        h.create_and_start()
        h.advance_to("S9", target_status="FAILED")
        result = h.cmd(
            "request_back_edge",
            {
                "from_node": "S9",
                "to_node": "S5",
                "reason": "no noise profile recorded",
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": -0.1,
                        "current": -0.2,
                        "threshold": 0.0,
                    }
                ],
            },
        )
        types = [event["type"] for event in result["events"]]
        assert types == ["CriterionEvaluated", "NoiseSuppressed"]
        assert result["events"][1]["payload"]["reason"] == "noise_unevaluated"
        state = orch.replay("run-unevaluated")
        assert state.nodes["S9"].status == StageStatus.FAILED
        assert state.nodes["S5"].status == StageStatus.SUCCEEDED


def test_rtl_back_edge_requires_human_and_budget_exhaustion_blocks_source(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(
            orch,
            "run-rtl",
            skipped={"S0", "S2'", "S5b"},
            fix_loop_policy={"auto_rounds": 1, "manual_rounds": 1},
        )
        h.create_and_start()
        h.cmd("record_noise_profile", {"noise_profile": NOISE_PROFILE})
        # S0 skipped; G1 -> S1 -> G2 -> S2 FAILED
        h.approve("G1")
        h.execute_stage("S1")
        h.approve("G2")
        h.execute_stage("S2", "FAILED")
        payload = {
            "from_node": "S2",
            "to_node": "S1",
            "reason": "RTL compile error outside T",
            "metrics": [
                {
                    "metric": "wns_ns",
                    "baseline": 0.1,
                    "current": -0.1,
                    "threshold": 0.0,
                    "direction": "higher_is_better",
                }
            ],
        }
        with pytest.raises(ContractError) as excinfo:
            h.cmd("request_back_edge", payload)
        assert excinfo.value.code == "HUMAN_CONFIRMATION_REQUIRED"
        accepted = h.cmd(
            "request_back_edge", {**payload, "human_confirmed": True}, actor="human"
        )
        iteration = next(
            event for event in accepted["events"] if event["type"] == "FixLoopIterationStarted"
        )
        assert iteration["payload"]["mode"] == "manual"
        assert iteration["payload"]["to_node"] == "S1"
        state = orch.replay("run-rtl")
        assert state.nodes["S1"].status == StageStatus.STALE
        assert state.nodes["G2"].status == StageStatus.STALE
        assert state.nodes["G2"].approval is None
        with pytest.raises(ContractError) as excinfo:
            h.cmd(
                "request_back_edge",
                {
                    "from_node": "S9",
                    "to_node": "S6",
                    "reason": "wrong class",
                    "metrics": [{"metric": "wns_ns", "baseline": 0.1, "current": -0.1}],
                },
            )
        # 恢复后再次触发 S2->S1，manual 预算耗尽 -> source BLOCKED
        h.execute_stage("S1", "SUCCEEDED")
        h.approve("G2")
        h.execute_stage("S2", "FAILED")
        blocked = h.cmd(
            "request_back_edge",
            {**payload, "reason": "budget exhausted", "human_confirmed": True},
            actor="human",
        )
        types = [event["type"] for event in blocked["events"]]
        assert "NodeFailed" in types
        failed_event = next(event for event in blocked["events"] if event["type"] == "NodeFailed")
        assert failed_event["payload"]["status"] == "BLOCKED"
        state = orch.replay("run-rtl")
        assert state.nodes["S2"].status == StageStatus.BLOCKED

    # 无人工确认预算为 0 时同样 BLOCKED
    with new_store(tmp_path / "no-manual") as store:
        orch = Orchestrator(store)
        h = Harness(
            orch,
            "run-blocked",
            skipped={"S0", "S2'", "S5b"},
            fix_loop_policy={"auto_rounds": 1, "manual_rounds": 0},
        )
        h.create_and_start()
        h.cmd("record_noise_profile", {"noise_profile": NOISE_PROFILE})
        h.approve("G1")
        h.execute_stage("S1")
        h.approve("G2")
        h.execute_stage("S2", "FAILED")
        blocked = h.cmd(
            "request_back_edge",
            {
                "from_node": "S2",
                "to_node": "S1",
                "reason": "RTL error",
                "human_confirmed": True,
                "metrics": [
                    {
                        "metric": "wns_ns",
                        "baseline": 0.1,
                        "current": -0.1,
                        "threshold": 0.0,
                    }
                ],
            },
            actor="human",
        )
        event = next(event for event in blocked["events"] if event["type"] == "NodeFailed")
        assert event["payload"]["status"] == "BLOCKED"
        assert orch.replay("run-blocked").nodes["S2"].status == StageStatus.BLOCKED


def test_formal_checkpoints_are_independently_encoded_and_never_pass(tmp_path):
    with new_store(tmp_path) as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-formal", skipped={"S0", "S1", "S2'", "S5b"})
        h.create_and_start()
        events = store.list_events("run-formal")
        state = orch.replay("run-formal")
        projection = formal_layer_projection(events, state)
        assert projection["hard_acceptance"] is False
        assert projection["tools"]["kepler-formal"]["decision"] == "not_adopted"
        assert projection["tools"]["sby"]["admission"] == "not_installed"
        for node_id in ("S2'", "S5b"):
            checkpoint = projection["checkpoints"][node_id]
            assert checkpoint["formal_status"] == "SKIPPED"
            assert checkpoint["independent_encoding"] is True
            assert checkpoint["display_as_pass"] is False
            assert "skipped in M2 core test" in checkpoint["reason"]

    with new_store(tmp_path / "ran") as store:
        orch = Orchestrator(store)
        h = Harness(orch, "run-formal-ran", skipped={"S0", "S5b"})
        h.create_and_start()
        h.approve("G1")
        h.execute_stage("S1")
        h.approve("G2")
        h.execute_stage("S2")
        h.execute_stage("S2'", "SUCCEEDED")
        events = store.list_events("run-formal-ran")
        state = orch.replay("run-formal-ran")
        projection = formal_layer_projection(events, state)
        checkpoint = projection["checkpoints"]["S2'"]
        assert checkpoint["formal_status"] == "inconclusive"
        assert checkpoint["display_as_pass"] is False
        assert checkpoint["independent_encoding"] is True


class _FakeOpenAIHandler(BaseHTTPRequestHandler):
    secret = "test-secret-not-in-report"

    def log_message(self, *_args) -> None:
        return

    def _send(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/v1/models":
            self._send({"data": [{"id": "test-model"}]})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(length).decode("utf-8"))
        if self.headers.get("Authorization") != f"Bearer {self.secret}":
            self._send({"error": "unauthorized"}, status=401)
            return
        self._send(
            {
                "choices": [
                    {"message": {"content": '{"ok": true, "model": "' + request["model"] + '"}'}}
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            }
        )


def test_openai_compatible_provider_reads_key_from_env_and_never_leaks(tmp_path, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), _FakeOpenAIHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}/v1"
    try:
        monkeypatch.setenv("OSW_TEST_OPENAI_KEY", "test-secret-not-in-report")
        provider = get_provider(
            "openai_compatible",
            model="test-model",
            base_url=base_url,
            api_key_env="OSW_TEST_OPENAI_KEY",
        )
        assert isinstance(provider, OpenAICompatibleProvider)
        probe = provider.probe()
        assert probe["available"] is True
        assert probe["api_key_present"] is True
        assert probe["model_present"] is True
        assert "test-secret-not-in-report" not in json.dumps(probe)

        request = LLMRequest(
            agent="SpecReview",
            system_prompt="system",
            user_prompt="user",
            model="test-model",
            temperature=0.0,
            seed=0,
            output_schema={},
        )
        response = provider.generate(request)
        assert response.provider == "openai_compatible"
        assert response.parsed == {"ok": True, "model": "test-model"}
        assert response.prompt_tokens == 12
        assert response.completion_tokens == 5
        assert response.cost_est is None

        report_path = tmp_path / "report.json"
        report = run_llm_evaluation(
            provider_name="openai_compatible",
            model="test-model",
            host="",
            base_url="http://127.0.0.1:9/unreachable",
            api_key_env="OSW_TEST_OPENAI_KEY",
            temperature=0.0,
            seed=0,
            output=report_path,
        )
        assert report["provider"] == "openai_compatible"
        assert report["provider_kind"] == "openai_compatible_endpoint"
        assert report["status"] == "unavailable"
        assert report["api_key_present"] is True
        assert "未获得 + 原因：" in report["boundary"]
        assert "test-secret-not-in-report" not in json.dumps(report)
        assert "test-secret-not-in-report" not in report_path.read_text(encoding="utf-8")
    finally:
        server.shutdown()
        server.server_close()

    with pytest.raises(ProviderUnavailable):
        get_provider("not-a-provider")
