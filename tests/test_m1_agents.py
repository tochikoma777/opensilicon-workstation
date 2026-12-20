"""M1 agent contracts, tool boundary, context budget, audit and S0 pipeline tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from adapters.sandbox import SandboxViolation
from agents import (
    AGENT_NAMES,
    ContextBudgetError,
    ContextItem,
    FixtureProvider,
    LLMRequest,
    LLMResponse,
    PromptTemplate,
    ToolBoundary,
    build_context,
    load_agent_schema,
    load_prompt,
    run_agent,
    run_s0_pipeline,
    validate_agent_output,
)
from agents.contracts import output_digest
from orchestrator.contracts import ContractError
from orchestrator.event_store import EventStore


def valid_output(agent: str = "spec_review") -> dict[str, Any]:
    if agent == "spec_review":
        return {
            "schema_version": "1.0",
            "agent": "SpecReview",
            "mode": "validate",
            "summary": "spec reviewed",
            "completeness_score": 0.9,
            "ambiguities": [],
            "missing": [],
            "contradictions": [],
            "functional_assertions": [
                {"id": "FA-1", "expression": "assert property (p);"}
            ],
            "trace_matrix": [],
            "responses": [],
            "user_source_modified": False,
        }
    if agent == "rtl_gen":
        return {
            "schema_version": "1.0",
            "agent": "RTLGen",
            "summary": "rtl generated",
            "files": [{"path": "rtl/unit.v", "content": "module unit; endmodule"}],
            "responses": [],
            "user_source_modified": False,
        }
    return {
        "schema_version": "1.0",
        "agent": "TestGen",
        "summary": "tests generated",
        "tests": [
            {"name": "smoke", "file": "tb/unit_tb.v", "content": "module tb; endmodule"}
        ],
        "responses": [],
        "user_source_modified": False,
    }


def test_prompt_templates_are_externalized_versioned_and_overridable(tmp_path):
    prompts = {name: load_prompt(name) for name in AGENT_NAMES}
    for name, prompt in prompts.items():
        assert prompt.version == "0.1.0"
        assert len(prompt.prompt_template_hash) == 64
        assert prompt.max_feedback_rounds == 2
        assert prompt.source_path.endswith(f"{name}.yaml")
    override_dir = tmp_path / "prompts"
    override_dir.mkdir()
    (override_dir / "spec_review.yaml").write_text(
        "version: '9.9.9'\nsystem_prompt: 'override system'\n",
        encoding="utf-8",
    )
    overridden = load_prompt("spec_review", override_dir=override_dir)
    assert overridden.version == "9.9.9"
    assert overridden.system_prompt == "override system"
    assert overridden.prompt_template_hash != prompts["spec_review"].prompt_template_hash
    with pytest.raises(ContractError) as caught:
        load_prompt("not_an_agent")
    assert caught.value.code == "UNKNOWN_PROMPT"


@pytest.mark.parametrize("agent", sorted(AGENT_NAMES))
def test_agent_output_schemas_accept_valid_and_reject_negative_cases(agent):
    output = valid_output(agent)
    assert validate_agent_output(agent, output)["agent"] == output["agent"]
    assert load_agent_schema(agent)["title"]

    modified = dict(output)
    modified["user_source_modified"] = True
    with pytest.raises(ContractError) as caught:
        validate_agent_output(agent, modified)
    assert caught.value.code == "AGENT_SCHEMA_INVALID"

    extra = dict(output, unexpected="field")
    with pytest.raises(ContractError) as caught:
        validate_agent_output(agent, extra)
    assert caught.value.code == "AGENT_SCHEMA_INVALID"

    if agent == "rtl_gen":
        unsafe = dict(output, files=[{"path": "../escape.v", "content": "x"}])
        with pytest.raises(ContractError) as caught:
            validate_agent_output(agent, unsafe)
        assert caught.value.code == "AGENT_PATH_UNSAFE"
    if agent == "test_gen":
        unsafe = dict(output, tests=[{"name": "x", "file": "/abs/tb.v", "content": "x"}])
        with pytest.raises(ContractError) as caught:
            validate_agent_output(agent, unsafe)
        assert caught.value.code == "AGENT_PATH_UNSAFE"


def test_feedback_response_pairing_rejects_missing_and_duplicate_answers():
    output = valid_output("rtl_gen")
    directives = [{"annotation_id": "cmt-1"}, {"annotation_id": "cmt-2"}]
    with pytest.raises(ContractError) as caught:
        validate_agent_output("rtl_gen", output, feedback_directives=directives)
    assert caught.value.code == "MISSING_AGENT_RESPONSE"
    assert set(caught.value.detail["missing"]) == {"cmt-1", "cmt-2"}

    output["responses"] = [
        {"annotation_id": "cmt-1", "status": "fixed", "response": "done"},
        {"annotation_id": "cmt-2", "status": "needs_human", "response": "needs decision"},
    ]
    validate_agent_output("rtl_gen", output, feedback_directives=directives)

    output["responses"].append(
        {"annotation_id": "cmt-1", "status": "unable", "response": "duplicate"}
    )
    with pytest.raises(ContractError) as caught:
        validate_agent_output("rtl_gen", output, feedback_directives=directives)
    assert caught.value.code == "DUPLICATE_AGENT_RESPONSE"


def test_tool_boundary_allowlist_path_command_env_and_hitl(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "rtl").mkdir()
    boundary = ToolBoundary("test_gen", workspace)
    allowed = boundary.enforce(
        {
            "tool": "run_sim",
            "command": ["iverilog", "-o", "sim.out", "rtl/a.v"],
            "path": "rtl/a.v",
            "env": {"HOME": "/tmp"},
        }
    )
    assert allowed["allowed"] is True
    assert allowed["path"] == "rtl/a.v"

    cases = [
        ({"tool": "shell", "command": ["sh", "-c", "id"]}, "TOOL_NOT_ALLOWED"),
        ({"tool": "run_sim", "command": ["rm", "-rf", "/"]}, "COMMAND_NOT_ALLOWED"),
        (
            {"tool": "run_sim", "command": ["iverilog", "; rm -rf /"]},
            "SHELL_METACHARACTER",
        ),
        ({"tool": "read_artifact", "path": "../outside.txt"}, "PATH_TRAVERSAL"),
        ({"tool": "read_artifact", "path": str(tmp_path / "outside.txt")}, "PATH_OUTSIDE_ALLOWLIST"),
        (
            {"tool": "read_artifact", "env": {"API_KEY": "secret"}},
            "ENV_NOT_ALLOWED",
        ),
        (
            {"tool": "read_artifact", "env": {"HOME": "token=abc"}},
            "SECRET_IN_ENV",
        ),
        ({"tool": "read_artifact", "action": "delete"}, "HITL_REQUIRED"),
        ({"tool": "read_artifact", "action": "network"}, "HITL_REQUIRED"),
        ({"tool": "read_artifact", "unexpected": 1}, "TOOL_CALL_INVALID"),
    ]
    for call, code in cases:
        with pytest.raises(SandboxViolation) as caught:
            boundary.enforce(call)
        assert caught.value.code == code, call

    approved = boundary.enforce(
        {"tool": "read_artifact", "action": "delete", "approved": True}
    )
    assert approved["allowed"] is True

    denied = boundary.evaluate({"tool": "run_sim", "command": ["sh", "-c", "id"]})
    assert denied["allowed"] is False
    assert denied["code"] == "COMMAND_NOT_ALLOWED"


def test_context_budget_trimming_order_and_hard_limits():
    package = build_context(
        {
            "core": [
                ContextItem("key-spec", "k" * 20, key=True),
                ContextItem("core-extra", "c" * 40, key=False),
            ],
            "reference": [ContextItem("ref-1", "r" * 40)],
            "history": [
                ContextItem("hist-1", "h" * 40),
                ContextItem("hist-2", "h" * 40),
            ],
            "feedback": [ContextItem("fb-1", "f" * 20, key=True)],
        },
        budgets={"core": 10, "reference": 5, "history": 5, "feedback": 100},
    )
    trimmed_ids = [item["id"] for item in package["trimmed"]]
    assert trimmed_ids[:3] == ["hist-2", "hist-1", "ref-1"]
    assert trimmed_ids[3:] == ["core-extra"]
    assert [item["id"] for item in package["layers"]["core"]] == ["key-spec"]
    assert package["layers"]["feedback"][0]["id"] == "fb-1"
    assert package["digest"] == build_context(
        {
            "core": [ContextItem("key-spec", "k" * 20, key=True)],
            "reference": [],
            "history": [],
            "feedback": [ContextItem("fb-1", "f" * 20, key=True)],
        },
        budgets={"core": 10, "reference": 5, "history": 5, "feedback": 100},
    )["digest"]

    with pytest.raises(ContextBudgetError) as caught:
        build_context(
            {"core": [ContextItem("big", "x" * 100, key=True)]},
            budgets={"core": 5},
        )
    assert caught.value.code == "CORE_CONTEXT_OVER_BUDGET"

    with pytest.raises(ContextBudgetError) as caught:
        build_context(
            {"feedback": [ContextItem("fb", "x" * 100, key=True)]},
            budgets={"feedback": 5},
        )
    assert caught.value.code == "CONTEXT_BUDGET_EXCEEDED"


def test_agent_runner_records_audit_events_context_trim_and_tokens(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        result = run_agent(
            "spec_review",
            store=store,
            run_id="run-agent-1",
            stage="S0",
            provider=FixtureProvider(),
            inputs={"mode": "validate", "requirements": "R" * 80, "spec": "S" * 80},
            context_layers={
                "core": [ContextItem("spec", "S" * 80, key=True)],
                "reference": [ContextItem("old-ref", "r" * 800)],
                "history": [ContextItem("old-history", "h" * 800)],
                "feedback": [],
            },
            budgets={"core": 50, "reference": 20, "history": 10, "feedback": 100},
            run_options={"temperature": 0.0, "seed": 7},
            timestamp="2026-12-20T01:02:03Z",
        )
        events = store.list_events("run-agent-1")
    assert result["status"] == "succeeded"
    assert result["degraded"] is False
    assert result["output"]["agent"] == "SpecReview"
    invocation = result["invocation"]
    assert invocation["provider"] == "fixture"
    assert invocation["model"] == "fixture-v1"
    assert invocation["temperature"] == 0.0
    assert invocation["seed"] == 7
    assert invocation["prompt_tokens"] > 0
    assert invocation["completion_tokens"] > 0
    assert invocation["cost_est"] == 0.0
    assert invocation["output_digest"] == output_digest(result["output"])
    assert [event["run_seq"] for event in events] == list(range(1, len(events) + 1))
    types = [event["type"] for event in events]
    assert types[:2] == ["AgentContextBuilt", "ContextTrimmed"]
    assert "SchemaValidated" in types
    assert types[-1] == "ModelInvoked"
    trim_event = next(event for event in events if event["type"] == "ContextTrimmed")
    assert {item["id"] for item in trim_event["payload"]["trimmed"]} == {
        "old-history",
        "old-ref",
    }
    context_event = next(
        event for event in events if event["type"] == "AgentContextBuilt"
    )
    assert context_event["payload"]["prompt_template_hash"] == result["prompt_template_hash"]
    assert context_event["payload"]["context_digest"] == result["context"]["digest"]


class _CountingProvider(FixtureProvider):
    def __init__(self, responses: list[LLMResponse]):
        super().__init__()
        self._responses = list(responses)
        self.calls = 0

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        return self._responses.pop(0)


def test_agent_runner_degrades_manual_on_unavailable_provider(tmp_path):
    class UnavailableProvider:
        provider_name = "ollama"
        model = "missing-model"

        def probe(self) -> dict[str, Any]:
            return {"available": False}

        def generate(self, request: LLMRequest) -> LLMResponse:
            raise RuntimeError("never used")

    from agents.providers import ProviderUnavailable

    class RealUnavailable(UnavailableProvider):
        def generate(self, request: LLMRequest) -> LLMResponse:
            raise ProviderUnavailable("ollama endpoint unreachable")

    with EventStore(tmp_path / "events.sqlite3") as store:
        result = run_agent(
            "spec_review",
            store=store,
            run_id="run-down",
            stage="S0",
            provider=RealUnavailable(),
            inputs={"mode": "validate", "requirements": "req", "spec": "spec"},
        )
        events = store.list_events("run-down")
    assert result["status"] == "degraded_manual"
    assert result["degraded"] is True
    assert result["requires_manual"] is True
    assert "unreachable" in result["reason"]
    assert result["output"] is None
    assert result["invocation"]["status"] == "degraded_manual"
    assert result["invocation"]["prompt_tokens"] is None
    assert result["invocation"]["cost_est"] is None
    assert [event["type"] for event in events].count("ModelInvoked") == 1
    assert events[-1]["payload"]["degraded"] is True


def test_agent_runner_retries_once_then_degrades_on_schema_failures(tmp_path):
    bad = FixtureProvider().generate(
        LLMRequest(
            agent="SpecReview",
            system_prompt="",
            user_prompt="",
            model="fixture-v1",
            temperature=0.0,
            seed=0,
            output_schema={},
        )
    )
    bad_output = dict(bad.parsed or {})
    bad_output.pop("summary")
    bad_response = LLMResponse(
        provider="fixture",
        model="fixture-v1",
        text=json.dumps(bad_output),
        parsed=bad_output,
        prompt_tokens=10,
        completion_tokens=5,
        cost_est=0.0,
        latency_ms=1,
    )
    provider = _CountingProvider([bad_response, bad_response])
    with EventStore(tmp_path / "events.sqlite3") as store:
        result = run_agent(
            "spec_review",
            store=store,
            run_id="run-bad",
            stage="S0",
            provider=provider,
            inputs={"mode": "validate", "requirements": "req", "spec": "spec"},
        )
        events = store.list_events("run-bad")
    assert provider.calls == 2
    assert result["status"] == "degraded_manual"
    assert result["output"] is None
    assert result["invocation"]["validation"]["valid"] is False
    schema_events = [event for event in events if event["type"] == "SchemaValidated"]
    assert len(schema_events) == 2
    assert all(event["payload"]["valid"] is False for event in schema_events)


def test_agent_runner_pairs_feedback_and_enforces_round_limit(tmp_path):
    with EventStore(tmp_path / "events.sqlite3") as store:
        result = run_agent(
            "rtl_gen",
            store=store,
            run_id="run-feedback",
            stage="S1",
            provider=FixtureProvider(),
            inputs={"requirements": "req", "spec": "spec", "rtl": ""},
            feedback_directives=[
                {"annotation_id": "cmt-1", "comment": "@agent fix reset"}
            ],
            feedback_round=1,
        )
        assert result["status"] == "succeeded"
        assert result["output"]["responses"] == [
            {
                "annotation_id": "cmt-1",
                "status": "fixed",
                "response": "Deterministic fixture response (not an LLM).",
            }
        ]
        with pytest.raises(ContractError) as caught:
            run_agent(
                "rtl_gen",
                store=store,
                run_id="run-feedback",
                stage="S1",
                provider=FixtureProvider(),
                inputs={"requirements": "req", "spec": "spec"},
                feedback_round=3,
            )
        assert caught.value.code == "FEEDBACK_ROUND_LIMIT"


class _ToolCallProvider(FixtureProvider):
    def __init__(self, tool_calls: tuple[dict[str, Any], ...]):
        super().__init__()
        self._tool_calls = tool_calls

    def generate(self, request: LLMRequest) -> LLMResponse:
        response = super().generate(request)
        return LLMResponse(
            provider=response.provider,
            model=response.model,
            text=response.text,
            parsed=response.parsed,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            cost_est=response.cost_est,
            latency_ms=response.latency_ms,
            tool_calls=self._tool_calls,
        )


def test_agent_runner_rejects_out_of_boundary_tool_call(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    provider = _ToolCallProvider(
        ({"tool": "read_artifact", "path": "../outside.txt"},)
    )
    with EventStore(tmp_path / "events.sqlite3") as store:
        result = run_agent(
            "rtl_gen",
            store=store,
            run_id="run-tool",
            stage="S1",
            provider=provider,
            inputs={"requirements": "req", "spec": "spec"},
            workspace=workspace,
        )
        events = store.list_events("run-tool")
    assert result["status"] == "degraded_manual"
    assert result["output"] is None
    assert result["degraded"] is True
    tool_events = [event for event in events if event["type"] == "ToolCalled"]
    assert len(tool_events) == 1
    assert tool_events[0]["payload"]["result"]["allowed"] is False
    assert tool_events[0]["payload"]["result"]["code"] == "PATH_TRAVERSAL"


def test_s0_pipeline_preserves_user_source_and_separates_analysis_output(tmp_path):
    workspace = tmp_path / "workspace"
    requirement = "UART 115200 baud APB 50MHz\n§1 接口必须包含 psel/penable\n"
    spec = "## spec\n- baud divisor 434\n- APB 32-bit\n"
    with EventStore(tmp_path / "events.sqlite3") as store:
        result = run_s0_pipeline(
            store=store,
            run_id="run-s0",
            provider=FixtureProvider(),
            workspace=workspace,
            requirement_text=requirement,
            spec_text=spec,
            has_rtl=False,
        )
        events = store.list_events("run-s0")
    assert result["input_mapping"]["s0_mode"] == "validate"
    assert result["input_mapping"]["user_source_readonly"] is True
    assert result["source_readonly"] is True
    assert result["source_unchanged"] is True
    assert result["agent_result"]["status"] == "succeeded"
    assert result["agent_result"]["output"]["user_source_modified"] is False
    req_file = workspace / "inputs/source/requirement.md"
    spec_file = workspace / "inputs/source/spec.md"
    assert req_file.read_text(encoding="utf-8") == requirement
    assert spec_file.read_text(encoding="utf-8") == spec
    output_file = Path(result["output_path"])
    assert output_file.is_file()
    assert "analysis" in output_file.parts
    assert "inputs" not in output_file.parts
    assert json.loads(output_file.read_text(encoding="utf-8"))["agent"] == "SpecReview"
    assert any(event["type"] == "ModelInvoked" for event in events)

    degraded = tmp_path / "workspace-degraded"
    with EventStore(tmp_path / "events-2.sqlite3") as store:
        only_spec = run_s0_pipeline(
            store=store,
            run_id="run-spec-only",
            provider=FixtureProvider(),
            workspace=degraded,
            spec_text=spec,
            has_rtl=False,
        )
    assert only_spec["input_mapping"]["s0_mode"] == "validate_degraded"
    assert only_spec["input_mapping"]["validate_degraded"] is True
    assert only_spec["agent_result"]["output"]["mode"] == "validate_degraded"

    with EventStore(tmp_path / "events-3.sqlite3") as store:
        with pytest.raises(ContractError) as caught:
            run_s0_pipeline(
                store=store,
                run_id="run-overwrite",
                provider=FixtureProvider(),
                workspace=workspace,
                requirement_text="different source",
                spec_text=spec,
            )
    assert caught.value.code == "SOURCE_OVERWRITE_FORBIDDEN"


def test_s0_pipeline_skipped_mode_does_not_invoke_agent(tmp_path):
    workspace = tmp_path / "workspace"
    with EventStore(tmp_path / "events.sqlite3") as store:
        result = run_s0_pipeline(
            store=store,
            run_id="run-skip",
            provider=FixtureProvider(),
            workspace=workspace,
            spec_text="spec",
            has_rtl=True,
            skip_s0=True,
            skip_s0_reason="user provided reviewed spec",
        )
        events = store.list_events("run-skip")
    assert result["input_mapping"]["s0_mode"] == "SKIPPED"
    assert result["agent_result"] is None
    assert result["output_path"] is None
    assert events == []
