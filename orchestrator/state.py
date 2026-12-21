"""Event-sourced Run read model."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from orchestrator.approvals import APPROVAL_BINDING_FIELDS
from orchestrator.contracts.common import ContractError
from orchestrator.dag import Dag, NodeSpec
from orchestrator.states import StageStatus, can_transition


@dataclass
class NodeState:
    node_id: str
    status: StageStatus = StageStatus.PENDING
    attempt: int = 0
    scheduled: bool = False
    stale_reason: str | None = None
    intent_event_id: str | None = None
    intent_attempt: int | None = None
    last_result_event_id: str | None = None
    last_error: str | None = None
    approval: dict[str, Any] | None = None
    approval_expired: bool = False
    results: dict[int, str] = field(default_factory=dict)


class RunState:
    def __init__(self, dag: Dag, run_id: str):
        self.dag = dag
        self.run_id = run_id
        self.created = False
        self.started = False
        self.cancel_requested = False
        self.cancel_reason: str | None = None
        self.manifest_digest: str | None = None
        self.binding: dict[str, str] = {}
        self.input_mapping: dict[str, Any] | None = None
        self.fix_loop_policy: dict[str, int] = {
            "auto_rounds": 1,
            "manual_rounds": 2,
        }
        self.noise_profiles: list[dict[str, Any]] = []
        self.criteria: list[dict[str, Any]] = []
        self.fix_loop_iterations: list[dict[str, Any]] = []
        self.back_edges: list[dict[str, Any]] = []
        self.noise_suppressed: list[dict[str, Any]] = []
        self.diagnoses: list[dict[str, Any]] = []
        self.last_seq = 0
        self.nodes: dict[str, NodeState] = {
            node_id: NodeState(node_id=node_id) for node_id in dag.nodes
        }

    @property
    def complete_succeeded(self) -> bool:
        return self.created and all(
            node.status in (StageStatus.SUCCEEDED, StageStatus.SKIPPED)
            for node in self.nodes.values()
        )

    def node_state(self, node_id: str) -> NodeState:
        self.dag.node(node_id)
        return self.nodes[node_id]

    def dependencies_satisfied(self, node_id: str) -> bool:
        spec = self.dag.node(node_id)

        def satisfied(dep_id: str) -> bool:
            dependency = self.nodes[dep_id]
            if dependency.status == StageStatus.SUCCEEDED:
                return True
            if dependency.status == StageStatus.SKIPPED:
                return all(satisfied(parent) for parent in self.dag.node(dep_id).depends_on)
            return False

        return all(satisfied(dep) for dep in spec.depends_on)

    def ready_nodes(self) -> list[str]:
        if not self.started or self.cancel_requested:
            return []
        ready: list[str] = []
        for node_id in self.dag.topological_order:
            node = self.nodes[node_id]
            if node.status in (StageStatus.PENDING, StageStatus.STALE) and self.dependencies_satisfied(node_id):
                ready.append(node_id)
        return ready

    def pending_intents(self) -> list[NodeState]:
        return [
            node
            for node in self.nodes.values()
            if node.status == StageStatus.RUNNING and node.intent_event_id is not None
        ]

    def latest_noise_profile(
        self, design_id: str | None = None, pdk_id: str | None = None
    ) -> dict[str, Any] | None:
        for profile in reversed(self.noise_profiles):
            if design_id is not None and profile.get("design_id") != design_id:
                continue
            if pdk_id is not None and profile.get("pdk_id") != pdk_id:
                continue
            return profile
        return None

    def fix_loop_budget_used(self) -> dict[str, int]:
        return {
            "auto": sum(
                1
                for item in self.fix_loop_iterations
                if item.get("mode") == "auto"
            ),
            "manual": sum(
                1
                for item in self.fix_loop_iterations
                if item.get("mode") == "manual"
            ),
        }

    def apply(self, event: Mapping[str, Any]) -> None:
        if event["run_id"] != self.run_id:
            raise ContractError(
                "EVENT_RUN_MISMATCH",
                "Replayed event belongs to a different Run",
                {"field": "run_id", "fix": "Replay only events for this run_id"},
            )
        if event["run_seq"] != self.last_seq + 1:
            raise ContractError(
                "EVENT_SEQUENCE_MISMATCH",
                "Replay observed a sequence gap",
                {"field": "run_seq", "fix": "Replay complete append-only events in order"},
            )
        self.last_seq = event["run_seq"]
        event_type = event["type"]
        handler = getattr(self, f"_apply_{event_type}", None)
        if handler is not None:
            handler(event)

    def _transition(self, node: NodeState, target: StageStatus) -> None:
        if not can_transition(node.status, target):
            raise ContractError(
                "INVALID_TRANSITION",
                f"Cannot transition {node.node_id} from {node.status.value} to {target.value}",
                {
                    "field": "status",
                    "node_id": node.node_id,
                    "from": node.status.value,
                    "to": target.value,
                    "fix": "Follow the allowed 13-state transition table",
                },
            )
        node.status = target

    def _apply_RunRequested(self, event: Mapping[str, Any]) -> None:
        if self.created:
            raise ContractError(
                "RUN_ALREADY_EXISTS",
                "RunRequested already exists for this Run",
                {"field": "run_id", "fix": "Use one RunRequested event per Run"},
            )
        payload = event["payload"]
        self.created = True
        self.manifest_digest = payload["manifest_digest"]
        self.binding = dict(payload["binding"])
        mapping = payload.get("input_mapping")
        self.input_mapping = dict(mapping) if isinstance(mapping, Mapping) else None
        policy = payload.get("fix_loop_policy")
        if isinstance(policy, Mapping):
            self.fix_loop_policy = {
                "auto_rounds": int(policy.get("auto_rounds", 1)),
                "manual_rounds": int(policy.get("manual_rounds", 2)),
            }
        self.nodes = {
            node_id: NodeState(node_id=node_id) for node_id in self.dag.nodes
        }
        for skipped in payload.get("skipped_nodes", []):
            node = self.node_state(skipped["node_id"])
            node.status = StageStatus.SKIPPED
            node.stale_reason = skipped["reason"]

    def _apply_RunStarted(self, _event: Mapping[str, Any]) -> None:
        if not self.created or self.cancel_requested:
            raise ContractError(
                "INVALID_RUN_STATE",
                "Run cannot start",
                {"fix": "Create the Run before starting it"},
            )
        self.started = True

    def _apply_RunCancelled(self, event: Mapping[str, Any]) -> None:
        self.cancel_requested = True
        self.cancel_reason = event["payload"].get("reason")

    def _apply_NodeScheduled(self, event: Mapping[str, Any]) -> None:
        node = self.node_state(event["node_id"])
        self._transition(node, StageStatus.PENDING)
        node.scheduled = True
        node.stale_reason = None

    def _apply_NodeStarted(self, event: Mapping[str, Any]) -> None:
        node = self.node_state(event["node_id"])
        if node.status != StageStatus.PENDING or not node.scheduled:
            raise ContractError(
                "INVALID_NODE_STATE",
                "Node must be scheduled before it can start",
                {"field": "node_id", "fix": "Issue NodeScheduled first"},
            )
        attempt = event["payload"]["attempt"]
        if attempt != node.attempt + 1:
            raise ContractError(
                "INVALID_ATTEMPT",
                "Attempt numbers must increase by one",
                {"field": "attempt", "fix": "Increment the previous attempt"},
            )
        self._transition(node, StageStatus.RUNNING)
        node.attempt = attempt
        node.scheduled = False
        node.stale_reason = None
        node.intent_event_id = None
        node.intent_attempt = None

    def _apply_StageExecutionIntent(self, event: Mapping[str, Any]) -> None:
        node = self.node_state(event["node_id"])
        if node.status != StageStatus.RUNNING:
            raise ContractError(
                "INVALID_NODE_STATE",
                "Execution intent requires a RUNNING node",
                {"field": "node_id", "fix": "Start the node first"},
            )
        if event["payload"]["attempt"] != node.attempt:
            raise ContractError(
                "STALE_INTENT",
                "Execution intent does not match the active attempt",
                {"field": "attempt", "fix": "Use the current attempt"},
            )
        if node.intent_event_id is not None:
            raise ContractError(
                "INTENT_ALREADY_PENDING",
                "A pending intent already exists for this attempt",
                {"field": "node_id", "fix": "Reconcile the existing intent before retrying"},
            )
        node.intent_event_id = event["event_id"]
        node.intent_attempt = node.attempt

    def _apply_StageExecutionResult(self, event: Mapping[str, Any]) -> None:
        node = self.node_state(event["node_id"])
        payload = event["payload"]
        if node.status != StageStatus.RUNNING:
            raise ContractError(
                "INVALID_NODE_STATE",
                "Execution result requires a RUNNING node",
                {"field": "node_id", "fix": "Start the node before recording a result"},
            )
        if payload["attempt"] != node.attempt:
            raise ContractError(
                "STALE_INTENT",
                "Execution result does not match the active attempt",
                {"field": "attempt", "fix": "Use the current attempt"},
            )
        if node.intent_event_id is None or payload["intent_event_id"] != node.intent_event_id:
            raise ContractError(
                "MISSING_INTENT",
                "Execution result must reference the pending intent",
                {"field": "intent_event_id", "fix": "Write an intent before executing"},
            )
        target = StageStatus(payload["status"])
        self._transition(node, target)
        node.results[node.attempt] = event["event_id"]
        node.last_result_event_id = event["event_id"]
        node.last_error = payload.get("error")
        node.intent_event_id = None
        node.intent_attempt = None

    def _apply_NodeFinished(self, event: Mapping[str, Any]) -> None:
        node = self.node_state(event["node_id"])
        target = (
            StageStatus.SKIPPED
            if event["payload"].get("status") == "SKIPPED"
            else StageStatus.SUCCEEDED
        )
        if target == StageStatus.SKIPPED and not self.dag.node(node.node_id).skippable:
            raise ContractError(
                "NODE_NOT_SKIPPABLE",
                f"Node {node.node_id} cannot be skipped",
                {"field": "node_id", "fix": "Run or fail the node instead"},
            )
        self._transition(node, target)
        node.scheduled = False
        node.stale_reason = event["payload"].get("reason") if target == StageStatus.SKIPPED else None
        node.intent_event_id = None
        node.intent_attempt = None

    def _apply_NodeFailed(self, event: Mapping[str, Any]) -> None:
        node = self.node_state(event["node_id"])
        target = (
            StageStatus.BLOCKED
            if event["payload"].get("status") == "BLOCKED"
            else StageStatus.FAILED
        )
        self._transition(node, target)
        node.last_error = event["payload"].get("error")
        node.intent_event_id = None
        node.intent_attempt = None

    def _apply_NodeStaled(self, event: Mapping[str, Any]) -> None:
        payload = event["payload"]
        if "new_binding" in payload:
            self.binding = dict(payload["new_binding"])
        node_id = event["node_id"]
        if node_id is not None:
            self._mark_stale_from(node_id, payload.get("reason", "upstream changed"))

    def _apply_ApprovalExpired(self, event: Mapping[str, Any]) -> None:
        gate = self.node_state(event["payload"]["gate"])
        gate.approval = None
        gate.approval_expired = True
        self._mark_stale_from(gate.node_id, event["payload"].get("reason", "approval expired"))

    def _apply_CriterionEvaluated(self, event: Mapping[str, Any]) -> None:
        self.criteria.append(
            {
                **dict(event["payload"]),
                "event_id": event["event_id"],
                "run_seq": event["run_seq"],
                "node_id": event["node_id"],
            }
        )

    def _apply_NoiseProfileUpdated(self, event: Mapping[str, Any]) -> None:
        payload = event["payload"]
        profile = payload.get("noise_profile", payload)
        if isinstance(profile, Mapping):
            self.noise_profiles.append(dict(profile))

    def _apply_FixLoopIterationStarted(self, event: Mapping[str, Any]) -> None:
        self.fix_loop_iterations.append(
            {
                **dict(event["payload"]),
                "event_id": event["event_id"],
                "run_seq": event["run_seq"],
            }
        )

    def _apply_BackEdgeTriggered(self, event: Mapping[str, Any]) -> None:
        self.back_edges.append(
            {
                **dict(event["payload"]),
                "event_id": event["event_id"],
                "run_seq": event["run_seq"],
            }
        )

    def _apply_DiagnosisCompleted(self, event: Mapping[str, Any]) -> None:
        self.diagnoses.append(
            {
                **dict(event["payload"]),
                "event_id": event["event_id"],
                "run_seq": event["run_seq"],
            }
        )

    def _apply_NoiseSuppressed(self, event: Mapping[str, Any]) -> None:
        self.noise_suppressed.append(
            {
                **dict(event["payload"]),
                "event_id": event["event_id"],
                "run_seq": event["run_seq"],
            }
        )

    def _apply_GateOpened(self, event: Mapping[str, Any]) -> None:
        gate = self.node_state(event["node_id"])
        if self.dag.node(gate.node_id).kind != "gate":
            raise ContractError(
                "NOT_A_GATE",
                "GateOpened requires a gate node",
                {"field": "node_id", "fix": "Use G1-G5"},
            )
        self._transition(gate, StageStatus.WAITING_REVIEW)
        gate.scheduled = False
        gate.stale_reason = None

    def _apply_ApprovalGranted(self, event: Mapping[str, Any]) -> None:
        gate = self.node_state(event["payload"]["gate"])
        payload = event["payload"]
        self._transition(gate, StageStatus.SUCCEEDED)
        gate.approval = {
            **{key: payload[key] for key in APPROVAL_BINDING_FIELDS},
            "decision": payload["decision"],
            "actor": payload["actor"],
            "event_id": event["event_id"],
        }
        gate.approval_expired = False
        gate.stale_reason = None

    def _apply_ChangesRequested(self, event: Mapping[str, Any]) -> None:
        gate = self.node_state(event["payload"]["gate"])
        self._transition(gate, StageStatus.CHANGES_REQUESTED)
        gate.approval = None

    def _apply_ReviewCommented(self, event: Mapping[str, Any]) -> None:
        gate = self.node_state(event["payload"]["gate"])
        self._transition(gate, StageStatus.IN_REVIEW)

    def _mark_stale_from(self, node_id: str, reason: str) -> None:
        affected = {node_id, *self.dag.downstream_closure(node_id)}
        for affected_id in affected:
            node = self.nodes[affected_id]
            if node.status == StageStatus.SKIPPED:
                continue
            if node.status == StageStatus.RUNNING and node.intent_event_id is not None:
                raise ContractError(
                    "ACTIVE_EXECUTION",
                    f"Cannot invalidate node with pending intent: {affected_id}",
                    {"field": "node_id", "fix": "Reconcile the active intent first"},
                )
            if node.approval is not None:
                node.approval_expired = True
            node.approval = None
            self._transition(node, StageStatus.STALE)
            node.scheduled = False
            node.stale_reason = reason


def node_specs_by_id(state: RunState) -> Mapping[str, NodeSpec]:
    return state.dag.nodes
