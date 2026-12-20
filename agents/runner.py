"""Agent execution lifecycle: context, schema validation, tools, and audit events."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import uuid
from typing import Any, Mapping, Sequence

from orchestrator.contracts import ContractError, create_event
from orchestrator.event_store import EventStore
from osw.degradation import choose_execution_mode

from agents.context import (
    ContextItem,
    build_context,
    render_context_text,
)
from agents.contracts import (
    AGENT_NAMES,
    TOOL_SCHEMA_VERSION,
    create_agent_invocation,
    load_agent_schema,
    output_digest,
    validate_agent_invocation,
    validate_agent_output,
)
from agents.prompts import load_prompt
from agents.providers import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderUnavailable,
    extract_json_object,
)
from agents.tool_boundary import ToolBoundary


def _utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def append_agent_event(
    store: EventStore,
    *,
    run_id: str,
    node_id: str | None,
    actor: str,
    event_type: str,
    payload: Mapping[str, Any],
    timestamp: str | None = None,
) -> dict[str, Any]:
    seq = store.latest_seq(run_id) + 1
    event = create_event(
        event_id=f"evt-{uuid.uuid4().hex}",
        run_id=run_id,
        run_seq=seq,
        node_id=node_id,
        ts=timestamp or _utc_now(),
        actor=actor,
        event_type=event_type,
        payload=payload,
        trace_id=f"trace-{run_id}",
    )
    store.append_event(event)
    return event


def _normalize_directives(directives: Sequence[Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(directives):
        if isinstance(item, str) and item:
            normalized.append({"annotation_id": item})
        elif isinstance(item, Mapping):
            annotation_id = item.get("annotation_id") or item.get("id")
            if isinstance(annotation_id, str) and annotation_id:
                normalized.append(dict(item))
                normalized[-1]["annotation_id"] = annotation_id
            else:
                raise ContractError(
                    "INVALID_FEEDBACK_DIRECTIVE",
                    f"Feedback directive {index} is missing annotation_id",
                    {
                        "field": f"feedback_directives[{index}]",
                        "fix": "Provide annotation_id and anchor details",
                    },
                )
        else:
            raise ContractError(
                "INVALID_FEEDBACK_DIRECTIVE",
                f"Feedback directive {index} must be an object or annotation_id",
                {
                    "field": f"feedback_directives[{index}]",
                    "fix": "Provide annotation_id and anchor details",
                },
            )
    return normalized


def _default_context_layers(inputs: Mapping[str, Any]) -> dict[str, list[ContextItem]]:
    core: list[ContextItem] = []
    for key, value in inputs.items():
        if key == "mode" or value is None or value == "":
            continue
        core.append(ContextItem(id=str(key), content=value, key=True))
    return {"core": core}


def _prompt_values(
    package: Mapping[str, Any],
    inputs: Mapping[str, Any],
    directives: Sequence[Mapping[str, Any]],
    agent_name: str,
) -> dict[str, str]:
    def text(key: str) -> str:
        value = inputs.get(key, "")
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    return {
        "mode": str(inputs.get("mode", "")),
        "requirements": text("requirements"),
        "spec": text("spec"),
        "rtl": text("rtl"),
        "tests": text("tests"),
        "context": render_context_text(package),
        "feedback": json.dumps(
            list(directives), ensure_ascii=False, sort_keys=True, default=str
        ),
        "schema_json": json.dumps(
            load_agent_schema(agent_name), ensure_ascii=False, sort_keys=True
        ),
    }


def run_agent(
    agent_name: str,
    *,
    store: EventStore,
    run_id: str,
    stage: str,
    provider: LLMProvider,
    inputs: Mapping[str, Any],
    context_layers: Mapping[str, Sequence[Any]] | None = None,
    budgets: Mapping[str, int] | None = None,
    run_options: Mapping[str, Any] | None = None,
    workspace: Path | str | None = None,
    feedback_directives: Sequence[Any] = (),
    feedback_round: int = 1,
    prompt_override_dir: Path | str | None = None,
    tool_calls: Sequence[Mapping[str, Any]] = (),
    actor: str | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Run one agent invocation with budget, schema, tool and audit boundaries."""

    if agent_name not in AGENT_NAMES:
        raise ContractError(
            "UNKNOWN_AGENT",
            f"Unknown agent: {agent_name}",
            {"field": "agent", "fix": f"Use one of {sorted(AGENT_NAMES)}"},
        )
    prompt = load_prompt(agent_name, override_dir=prompt_override_dir)
    if not isinstance(feedback_round, int) or isinstance(feedback_round, bool) or feedback_round < 1:
        raise ContractError(
            "INVALID_FEEDBACK_ROUND",
            "feedback_round must be a positive integer",
            {"field": "feedback_round", "fix": "Start at 1 and increment per round"},
        )
    if feedback_round > prompt.max_feedback_rounds:
        raise ContractError(
            "FEEDBACK_ROUND_LIMIT",
            "Agent feedback round limit exceeded",
            {
                "agent": prompt.agent,
                "feedback_round": feedback_round,
                "max_feedback_rounds": prompt.max_feedback_rounds,
                "fix": "Hand off to manual operator when feedback rounds are exhausted",
            },
        )
    directives = _normalize_directives(feedback_directives)

    layers = context_layers if context_layers is not None else _default_context_layers(inputs)
    package = build_context(layers, budgets)

    invocation_id = f"inv-{uuid.uuid4().hex}"
    options = dict(run_options or {})
    model = str(options.get("model", getattr(provider, "model", "")) or "unknown")
    temperature = options.get("temperature", prompt.temperature)
    seed = options.get("seed", prompt.seed)
    if not isinstance(temperature, (int, float)) or isinstance(temperature, bool) or temperature < 0:
        raise ContractError(
            "INVALID_AGENT_OPTIONS",
            "temperature must be a non-negative number",
            {"field": "temperature", "fix": "Use a number >= 0"},
        )
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ContractError(
            "INVALID_AGENT_OPTIONS",
            "seed must be an integer",
            {"field": "seed", "fix": "Use an integer seed"},
        )
    actor_name = actor or f"agent:{prompt.agent}"
    provider_name = getattr(provider, "provider_name", provider.__class__.__name__)

    append_agent_event(
        store,
        run_id=run_id,
        node_id=stage,
        actor=actor_name,
        event_type="AgentContextBuilt",
        timestamp=timestamp,
        payload={
            "invocation_id": invocation_id,
            "stage": stage,
            "agent": prompt.agent,
            "agent_key": agent_name,
            "context_digest": package["digest"],
            "tokens_by_layer": package["tokens_by_layer"],
            "budgets": package["budgets"],
            "total_tokens": package["total_tokens"],
            "prompt_version": prompt.version,
            "prompt_template_hash": prompt.prompt_template_hash,
            "tool_schema_version": TOOL_SCHEMA_VERSION,
            "provider": provider_name,
            "model": model,
            "temperature": temperature,
            "seed": seed,
            "feedback_round": feedback_round,
        },
    )
    if package["trimmed"]:
        append_agent_event(
            store,
            run_id=run_id,
            node_id=stage,
            actor=actor_name,
            event_type="ContextTrimmed",
            timestamp=timestamp,
            payload={
                "invocation_id": invocation_id,
                "stage": stage,
                "agent": prompt.agent,
                "context_digest": package["digest"],
                "trimmed": package["trimmed"],
            },
        )

    values = _prompt_values(package, inputs, directives, agent_name)
    base_user_prompt = prompt.render(**values)
    schema = load_agent_schema(agent_name)
    max_attempts = prompt.max_retries + 1
    validation_errors: list[dict[str, Any]] = []
    last_response: LLMResponse | None = None
    accepted_output: dict[str, Any] | None = None
    attempts_used = 0

    for attempt in range(1, max_attempts + 1):
        attempts_used = attempt
        user_prompt = base_user_prompt
        if validation_errors:
            user_prompt += (
                "\n\nPrevious output failed validation. Return JSON only. Errors:\n"
                + json.dumps(validation_errors, ensure_ascii=False, sort_keys=True)
            )
        request = LLMRequest(
            agent=prompt.agent,
            system_prompt=prompt.system_prompt,
            user_prompt=user_prompt,
            model=model,
            temperature=float(temperature),
            seed=seed,
            output_schema=schema,
            timeout_seconds=float(options.get("timeout_seconds", 30.0)),
            metadata={"mode": inputs.get("mode"), "feedback_directives": directives},
        )
        try:
            response = provider.generate(request)
        except ProviderUnavailable as exc:
            reason = str(exc)
            execution_mode = choose_execution_mode(
                llm_available=False, manual_available=True, reason=reason
            )
            invocation = create_agent_invocation(
                invocation_id=invocation_id,
                run_id=run_id,
                stage=stage,
                agent=prompt.agent,
                context_digest=package["digest"],
                provider=provider_name,
                model=model,
                temperature=float(temperature),
                seed=seed,
                prompt_version=prompt.version,
                prompt_template_hash=prompt.prompt_template_hash,
                tool_schema_version=TOOL_SCHEMA_VERSION,
                tool_calls=[],
                validation={
                    "schema": prompt.output_schema,
                    "valid": False,
                    "errors": validation_errors,
                    "provider_error": reason,
                },
                output_digest=None,
                prompt_tokens=None,
                completion_tokens=None,
                cost_est=None,
                status="degraded_manual",
                degraded=True,
                failure_reason=reason,
            )
            validate_agent_invocation(invocation)
            append_agent_event(
                store,
                run_id=run_id,
                node_id=stage,
                actor=actor_name,
                event_type="ModelInvoked",
                timestamp=timestamp,
                payload=invocation,
            )
            return {
                "status": "degraded_manual",
                "degraded": True,
                "requires_manual": execution_mode.requires_manual,
                "reason": reason,
                "output": None,
                "invocation": invocation,
                "context": package,
                "prompt_version": prompt.version,
                "prompt_template_hash": prompt.prompt_template_hash,
            }
        last_response = response
        parsed = (
            dict(response.parsed)
            if isinstance(response.parsed, Mapping)
            else extract_json_object(response.text)
        )
        try:
            accepted_output = validate_agent_output(
                agent_name, parsed, feedback_directives=directives
            )
        except ContractError as exc:
            validation_errors.append(
                {"attempt": attempt, "error": exc.as_dict()}
            )
            append_agent_event(
                store,
                run_id=run_id,
                node_id=stage,
                actor=actor_name,
                event_type="SchemaValidated",
                timestamp=timestamp,
                payload={
                    "invocation_id": invocation_id,
                    "stage": stage,
                    "agent": prompt.agent,
                    "attempt": attempt,
                    "schema": prompt.output_schema,
                    "valid": False,
                    "error": exc.as_dict(),
                },
            )
            continue
        append_agent_event(
            store,
            run_id=run_id,
            node_id=stage,
            actor=actor_name,
            event_type="SchemaValidated",
            timestamp=timestamp,
            payload={
                "invocation_id": invocation_id,
                "stage": stage,
                "agent": prompt.agent,
                "attempt": attempt,
                "schema": prompt.output_schema,
                "valid": True,
                "error": None,
            },
        )
        break

    response = last_response
    assert response is not None
    combined_tool_calls: list[Mapping[str, Any]] = [*tool_calls, *response.tool_calls]
    tool_records: list[dict[str, Any]] = []
    tool_denied: dict[str, Any] | None = None
    if combined_tool_calls:
        if workspace is None:
            tool_denied = {
                "allowed": False,
                "code": "TOOL_BOUNDARY_MISSING",
                "reason": "tool calls require an explicit workspace for ToolBoundary",
            }
            tool_records.append({"tool_call": dict(combined_tool_calls[0]), **tool_denied})
        else:
            boundary = ToolBoundary(agent_name, Path(workspace))
            for call in combined_tool_calls:
                call_dict = dict(call)
                if tool_denied is not None:
                    record = {
                        "tool": call_dict.get("tool"),
                        "allowed": False,
                        "code": "SKIPPED_AFTER_REJECTION",
                        "reason": "not evaluated after an earlier tool rejection",
                    }
                else:
                    record = boundary.evaluate(call_dict)
                    if not record.get("allowed"):
                        tool_denied = record
                tool_records.append({"tool_call": call_dict, "result": record})
                append_agent_event(
                    store,
                    run_id=run_id,
                    node_id=stage,
                    actor=actor_name,
                    event_type="ToolCalled",
                    timestamp=timestamp,
                    payload={
                        "invocation_id": invocation_id,
                        "stage": stage,
                        "agent": prompt.agent,
                        "tool_call": call_dict,
                        "result": record,
                    },
                )

    tokens_prompt = response.prompt_tokens
    tokens_completion = response.completion_tokens
    cost_est = response.cost_est
    if provider_name == "ollama" and cost_est is None:
        cost_est = 0.0

    validation = {
        "schema": prompt.output_schema,
        "valid": accepted_output is not None and tool_denied is None,
        "schema_valid": accepted_output is not None,
        "attempts": attempts_used,
        "errors": validation_errors,
        "tool_boundary": {
            "valid": tool_denied is None,
            "rejected": tool_denied,
            "calls": tool_records,
        },
    }

    if accepted_output is None:
        reason = (
            f"{prompt.agent} output failed schema validation after {attempts_used} attempts"
        )
        execution_mode = choose_execution_mode(
            llm_available=False, manual_available=True, reason=reason
        )
        invocation = create_agent_invocation(
            invocation_id=invocation_id,
            run_id=run_id,
            stage=stage,
            agent=prompt.agent,
            context_digest=package["digest"],
            provider=provider_name,
            model=response.model or model,
            temperature=float(temperature),
            seed=seed,
            prompt_version=prompt.version,
            prompt_template_hash=prompt.prompt_template_hash,
            tool_schema_version=TOOL_SCHEMA_VERSION,
            tool_calls=tool_records,
            validation=validation,
            output_digest=None,
            prompt_tokens=tokens_prompt,
            completion_tokens=tokens_completion,
            cost_est=cost_est,
            status="degraded_manual",
            degraded=True,
            failure_reason=reason,
        )
        validate_agent_invocation(invocation)
        append_agent_event(
            store,
            run_id=run_id,
            node_id=stage,
            actor=actor_name,
            event_type="ModelInvoked",
            timestamp=timestamp,
            payload=invocation,
        )
        return {
            "status": "degraded_manual",
            "degraded": True,
            "requires_manual": execution_mode.requires_manual,
            "reason": reason,
            "output": None,
            "invocation": invocation,
            "context": package,
            "prompt_version": prompt.version,
            "prompt_template_hash": prompt.prompt_template_hash,
        }

    if tool_denied is not None:
        reason = f"tool boundary rejected call: {tool_denied.get('reason', 'denied')}"
        execution_mode = choose_execution_mode(
            llm_available=False, manual_available=True, reason=reason
        )
        invocation = create_agent_invocation(
            invocation_id=invocation_id,
            run_id=run_id,
            stage=stage,
            agent=prompt.agent,
            context_digest=package["digest"],
            provider=provider_name,
            model=response.model or model,
            temperature=float(temperature),
            seed=seed,
            prompt_version=prompt.version,
            prompt_template_hash=prompt.prompt_template_hash,
            tool_schema_version=TOOL_SCHEMA_VERSION,
            tool_calls=tool_records,
            validation=validation,
            output_digest=None,
            prompt_tokens=tokens_prompt,
            completion_tokens=tokens_completion,
            cost_est=cost_est,
            status="degraded_manual",
            degraded=True,
            failure_reason=reason,
        )
        validate_agent_invocation(invocation)
        append_agent_event(
            store,
            run_id=run_id,
            node_id=stage,
            actor=actor_name,
            event_type="ModelInvoked",
            timestamp=timestamp,
            payload=invocation,
        )
        return {
            "status": "degraded_manual",
            "degraded": True,
            "requires_manual": execution_mode.requires_manual,
            "reason": reason,
            "output": None,
            "invocation": invocation,
            "context": package,
            "prompt_version": prompt.version,
            "prompt_template_hash": prompt.prompt_template_hash,
        }

    invocation = create_agent_invocation(
        invocation_id=invocation_id,
        run_id=run_id,
        stage=stage,
        agent=prompt.agent,
        context_digest=package["digest"],
        provider=provider_name,
        model=response.model or model,
        temperature=float(temperature),
        seed=seed,
        prompt_version=prompt.version,
        prompt_template_hash=prompt.prompt_template_hash,
        tool_schema_version=TOOL_SCHEMA_VERSION,
        tool_calls=tool_records,
        validation=validation,
        output_digest=output_digest(accepted_output),
        prompt_tokens=tokens_prompt,
        completion_tokens=tokens_completion,
        cost_est=cost_est,
        status="succeeded",
        degraded=False,
        failure_reason=None,
    )
    validate_agent_invocation(invocation)
    append_agent_event(
        store,
        run_id=run_id,
        node_id=stage,
        actor=actor_name,
        event_type="ModelInvoked",
        timestamp=timestamp,
        payload=invocation,
    )
    return {
        "status": "succeeded",
        "degraded": False,
        "requires_manual": False,
        "reason": None,
        "output": accepted_output,
        "invocation": invocation,
        "context": package,
        "prompt_version": prompt.version,
        "prompt_template_hash": prompt.prompt_template_hash,
    }
