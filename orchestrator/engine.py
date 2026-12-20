"""Static-DAG command handler over the append-only event store."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Sequence
from uuid import uuid4

from orchestrator.approvals import APPROVAL_BINDING_FIELDS
from orchestrator.contracts.common import ContractError, sha256_json
from orchestrator.contracts.event import create_event
from orchestrator.contracts.manifest import validate_manifest
from orchestrator.dag import Dag, default_dag
from orchestrator.event_store import EventStore
from orchestrator.input_mapping import validate_input_mapping_record
from orchestrator.reviews import normalize_annotations, normalize_agent_responses
from orchestrator.state import RunState
from orchestrator.states import StageStatus

COMMANDS = (
    "create_run",
    "start_run",
    "schedule_node",
    "start_node",
    "record_intent",
    "record_result",
    "skip_node",
    "open_gate",
    "submit_review",
    "cancel_run",
    "invalidate_node",
    "change_revision",
)


class Orchestrator:
    def __init__(
        self,
        store: EventStore,
        dag: Dag | None = None,
        clock: Any | None = None,
    ):
        self.store = store
        self.dag = dag or default_dag()
        self._clock = clock

    def _now(self) -> str:
        if self._clock is not None:
            value = self._clock() if callable(self._clock) else self._clock
            if not isinstance(value, str):
                raise ContractError(
                    "INVALID_CLOCK",
                    "Clock must provide an RFC 3339 UTC string",
                    {"fix": "Return a UTC timestamp string"},
                )
            return value
        return (
            datetime.now(timezone.utc)
            .isoformat(timespec="microseconds")
            .replace("+00:00", "Z")
        )

    def handle(
        self,
        command: str,
        *,
        run_id: str,
        payload: Mapping[str, Any] | None = None,
        idempotency_key: str,
        actor: str = "system",
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        if command not in COMMANDS:
            raise ContractError(
                "UNKNOWN_COMMAND",
                f"Unknown Orchestrator command: {command}",
                {"field": "command", "fix": f"Use one of {COMMANDS}"},
            )
        if not isinstance(run_id, str) or not run_id:
            raise ContractError(
                "INVALID_RUN_ID",
                "run_id must be a non-empty string",
                {"field": "run_id", "fix": "Provide a Run ID"},
            )
        command_payload = dict(payload or {})
        ts = timestamp or self._now()
        fingerprint = sha256_json(
            {"command": command, "run_id": run_id, "payload": command_payload}
        )

        def build_events(start_seq: int) -> Sequence[Mapping[str, Any]]:
            state = self.replay(run_id)
            builder = getattr(self, f"_build_{command}")
            return builder(
                state,
                run_id,
                command_payload,
                actor,
                ts,
                start_seq,
            )

        events, created = self.store.append_command_idempotent(
            idempotency_key, run_id, fingerprint, build_events
        )
        return {
            "events": events,
            "created": created,
            "state": self.replay(run_id),
        }

    def replay(self, run_id: str) -> RunState:
        state = RunState(self.dag, run_id)
        for event in self.store.list_events(run_id):
            state.apply(event)
        return state

    def _events(
        self,
        start_seq: int,
        run_id: str,
        node_id: str | None,
        items: Sequence[tuple[str, Mapping[str, Any]]],
        *,
        actor: str,
        ts: str,
    ) -> list[dict[str, Any]]:
        events = []
        for offset, (event_type, payload) in enumerate(items):
            events.append(
                create_event(
                    event_id=f"evt-{uuid4().hex}",
                    run_id=run_id,
                    run_seq=start_seq + offset,
                    node_id=node_id,
                    ts=ts,
                    actor=actor,
                    event_type=event_type,
                    payload=payload,
                    trace_id=f"trace-{run_id}",
                )
            )
        return events

    def _require_created(self, state: RunState) -> None:
        if not state.created:
            raise ContractError(
                "RUN_NOT_FOUND",
                "Run has not been created",
                {"run_id": state.run_id, "fix": "Issue create_run first"},
            )

    def _require_active(self, state: RunState) -> None:
        self._require_created(state)
        if not state.started:
            raise ContractError(
                "RUN_NOT_STARTED",
                "Run has not been started",
                {"fix": "Issue start_run first"},
            )
        if state.cancel_requested:
            raise ContractError(
                "RUN_CANCELLED",
                "Run has a cooperative cancellation request",
                {"fix": "Do not schedule new work after cancellation"},
            )

    def _node_id(self, payload: Mapping[str, Any]) -> str:
        node_id = payload.get("node_id")
        if not isinstance(node_id, str) or not node_id:
            raise ContractError(
                "INVALID_NODE",
                "node_id is required",
                {"field": "node_id", "fix": "Provide a DAG node ID"},
            )
        self.dag.node(node_id)
        return node_id

    def _binding(self, payload: Mapping[str, Any]) -> dict[str, str]:
        binding: dict[str, str] = {}
        for key in APPROVAL_BINDING_FIELDS:
            value = payload.get(key)
            if not isinstance(value, str) or not value:
                raise ContractError(
                    "INVALID_APPROVAL_BINDING",
                    f"Missing approval binding field: {key}",
                    {"field": key, "fix": "Provide all three revision fields"},
                )
            binding[key] = value
        return binding

    def _affected_nodes(self, node_id: str) -> set[str]:
        return {node_id, *self.dag.downstream_closure(node_id)}

    def _reject_active(self, state: RunState, affected: set[str]) -> None:
        active = sorted(
            node_id
            for node_id in affected
            if state.nodes[node_id].status == StageStatus.RUNNING
        )
        if active:
            raise ContractError(
                "ACTIVE_EXECUTION",
                "Cannot invalidate nodes with active execution",
                {
                    "nodes": active,
                    "fix": "Reconcile or cancel active execution before invalidating",
                },
            )

    def _build_create_run(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        if state.created:
            raise ContractError(
                "RUN_ALREADY_EXISTS",
                "Run already exists",
                {"run_id": run_id, "fix": "Use a new run_id"},
            )
        manifest = payload.get("manifest")
        if not isinstance(manifest, Mapping):
            raise ContractError(
                "INVALID_MANIFEST",
                "create_run requires a manifest object",
                {"field": "manifest", "fix": "Provide a validated RunManifest"},
            )
        validate_manifest(manifest)
        if manifest["run_id"] != run_id:
            raise ContractError(
                "MANIFEST_RUN_MISMATCH",
                "Manifest run_id does not match the command run_id",
                {"field": "manifest.run_id", "fix": "Use the same run_id"},
            )
        input_mapping = payload.get("input_mapping")
        if input_mapping is not None:
            validate_input_mapping_record(input_mapping)
        skipped_nodes = payload.get("skipped_nodes")
        if skipped_nodes is None and input_mapping is not None:
            skipped_nodes = list(input_mapping.get("skipped_nodes", []))
        if skipped_nodes is None:
            skipped_nodes = []
        if not isinstance(skipped_nodes, list):
            raise ContractError(
                "INVALID_SKIPPED_NODES",
                "skipped_nodes must be a list",
                {"field": "skipped_nodes", "fix": "Use a list of node/reason objects"},
            )
        seen_skips: set[str] = set()
        for skipped in skipped_nodes:
            node_id = skipped.get("node_id") if isinstance(skipped, Mapping) else None
            reason = skipped.get("reason") if isinstance(skipped, Mapping) else None
            spec = self.dag.node(node_id) if isinstance(node_id, str) else None
            if spec is None or not spec.skippable:
                raise ContractError(
                    "NODE_NOT_SKIPPABLE",
                    f"Node cannot be skipped: {node_id}",
                    {"field": "skipped_nodes", "fix": "Skip only skippable nodes"},
                )
            if node_id in seen_skips:
                raise ContractError(
                    "DUPLICATE_SKIP",
                    f"Node appears more than once: {node_id}",
                    {"field": "skipped_nodes", "fix": "List each node once"},
                )
            if not isinstance(reason, str) or not reason.strip():
                raise ContractError(
                    "MISSING_SKIP_REASON",
                    "Skipped node requires a reason",
                    {"field": "skipped_nodes.reason", "fix": "Explain why the node is skipped"},
                )
            seen_skips.add(node_id)
        snapshot = manifest["input_snapshot"]
        binding = {
            "revision_digest": manifest["manifest_digest"],
            "dag_revision": snapshot["dag_revision"],
            "policy_revision": snapshot["policy_revision"],
        }
        request_payload: dict[str, Any] = {
            "manifest_digest": manifest["manifest_digest"],
            "manifest": manifest,
            "parent_run_id": manifest["parent_run_id"],
            "retry_of": manifest["retry_of"],
            "binding": binding,
            "skipped_nodes": skipped_nodes,
        }
        if input_mapping is not None:
            request_payload["input_mapping"] = input_mapping
        return self._events(
            start_seq,
            run_id,
            None,
            [("RunRequested", request_payload)],
            actor=actor,
            ts=ts,
        )

    def _build_start_run(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_created(state)
        if state.started:
            raise ContractError(
                "RUN_ALREADY_STARTED",
                "Run already started",
                {"fix": "Do not start the same Run twice"},
            )
        if state.cancel_requested:
            raise ContractError(
                "RUN_CANCELLED",
                "Run cannot start after cancellation",
                {"fix": "Create a new Run"},
            )
        return self._events(
            start_seq, run_id, None, [("RunStarted", {})], actor=actor, ts=ts
        )

    def _build_schedule_node(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_active(state)
        node_id = self._node_id(payload)
        spec = self.dag.node(node_id)
        node = state.node_state(node_id)
        if spec.kind != "stage":
            raise ContractError(
                "NOT_A_STAGE",
                "Gates are opened with open_gate",
                {"field": "node_id", "fix": "Use open_gate for gates"},
            )
        if not state.dependencies_satisfied(node_id):
            raise ContractError(
                "DEPENDENCIES_NOT_READY",
                f"Node {node_id} has incomplete dependencies",
                {"node_id": node_id, "fix": "Complete upstream nodes first"},
            )
        if node.status not in (StageStatus.PENDING, StageStatus.STALE):
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Node {node_id} cannot be scheduled from {node.status.value}",
                {"field": "status", "fix": "Only PENDING or STALE nodes can be scheduled"},
            )
        if node.scheduled:
            raise ContractError(
                "ALREADY_SCHEDULED",
                f"Node {node_id} is already scheduled",
                {"fix": "Start the scheduled node"},
            )
        return self._events(
            start_seq,
            run_id,
            node_id,
            [
                (
                    "NodeScheduled",
                    {"attempt": node.attempt + 1, "previous_status": node.status.value},
                )
            ],
            actor=actor,
            ts=ts,
        )

    def _build_start_node(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_active(state)
        node_id = self._node_id(payload)
        node = state.node_state(node_id)
        if self.dag.node(node_id).kind != "stage":
            raise ContractError(
                "NOT_A_STAGE",
                "Only stages can start execution",
                {"field": "node_id", "fix": "Use open_gate/submit_review for gates"},
            )
        if node.status != StageStatus.PENDING or not node.scheduled:
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Node {node_id} must be scheduled and PENDING",
                {"field": "status", "fix": "Schedule the node first"},
            )
        return self._events(
            start_seq,
            run_id,
            node_id,
            [("NodeStarted", {"attempt": node.attempt + 1})],
            actor=actor,
            ts=ts,
        )

    def _build_record_intent(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_created(state)
        node_id = self._node_id(payload)
        node = state.node_state(node_id)
        if node.status != StageStatus.RUNNING:
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Node {node_id} is not RUNNING",
                {"field": "status", "fix": "Start the node before writing intent"},
            )
        if node.intent_event_id is not None:
            raise ContractError(
                "INTENT_ALREADY_PENDING",
                f"Node {node_id} already has a pending intent",
                {"fix": "Reconcile the pending intent before retrying"},
            )
        intent = payload.get("intent", {})
        if not isinstance(intent, Mapping):
            raise ContractError(
                "INVALID_INTENT",
                "intent must be an object",
                {"field": "intent", "fix": "Provide the execution plan as an object"},
            )
        return self._events(
            start_seq,
            run_id,
            node_id,
            [("StageExecutionIntent", {"attempt": node.attempt, "intent": dict(intent)})],
            actor=actor,
            ts=ts,
        )

    def _build_record_result(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_created(state)
        node_id = self._node_id(payload)
        node = state.node_state(node_id)
        if node.status != StageStatus.RUNNING:
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Node {node_id} is not RUNNING",
                {"field": "status", "fix": "Start the node before recording a result"},
            )
        if node.intent_event_id is None:
            raise ContractError(
                "MISSING_INTENT",
                f"Node {node_id} has no pending intent",
                {"fix": "Write intent before executing"},
            )
        intent_ref = payload.get("intent_event_id", node.intent_event_id)
        if intent_ref != node.intent_event_id:
            raise ContractError(
                "STALE_INTENT",
                "Result references a different intent",
                {"field": "intent_event_id", "fix": "Reference the active intent event"},
            )
        result_status = payload.get("status")
        if result_status not in ("SUCCEEDED", "FAILED", "INCONCLUSIVE"):
            raise ContractError(
                "INVALID_RESULT_STATUS",
                "Result status must be SUCCEEDED, FAILED, or INCONCLUSIVE",
                {"field": "status", "fix": "Use a terminal execution result"},
            )
        result = payload.get("result", {})
        if not isinstance(result, Mapping):
            raise ContractError(
                "INVALID_RESULT",
                "result must be an object",
                {"field": "result", "fix": "Provide structured execution results"},
            )
        return self._events(
            start_seq,
            run_id,
            node_id,
            [
                (
                    "StageExecutionResult",
                    {
                        "attempt": node.attempt,
                        "intent_event_id": node.intent_event_id,
                        "status": result_status,
                        "result": dict(result),
                        "error": payload.get("error"),
                    },
                )
            ],
            actor=actor,
            ts=ts,
        )

    def _build_skip_node(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_active(state)
        node_id = self._node_id(payload)
        spec = self.dag.node(node_id)
        node = state.node_state(node_id)
        if not spec.skippable:
            raise ContractError(
                "NODE_NOT_SKIPPABLE",
                f"Node {node_id} cannot be skipped",
                {"fix": "Only S0, S1, S2', and S5b may be skipped"},
            )
        if not state.dependencies_satisfied(node_id):
            raise ContractError(
                "DEPENDENCIES_NOT_READY",
                f"Node {node_id} has incomplete dependencies",
                {"fix": "Complete upstream nodes first"},
            )
        if node.status not in (StageStatus.PENDING, StageStatus.STALE):
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Node {node_id} cannot be skipped from {node.status.value}",
                {"fix": "Skip only PENDING or STALE nodes"},
            )
        reason = payload.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ContractError(
                "MISSING_SKIP_REASON",
                "Skipping requires a reason",
                {"field": "reason", "fix": "Explain why this node is skipped"},
            )
        return self._events(
            start_seq,
            run_id,
            node_id,
            [("NodeFinished", {"attempt": node.attempt, "status": "SKIPPED", "reason": reason})],
            actor=actor,
            ts=ts,
        )

    def _build_open_gate(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_active(state)
        node_id = self._node_id(payload)
        spec = self.dag.node(node_id)
        gate = state.node_state(node_id)
        if spec.kind != "gate":
            raise ContractError(
                "NOT_A_GATE",
                f"Node {node_id} is not a gate",
                {"field": "node_id", "fix": "Use G1-G5"},
            )
        if not state.dependencies_satisfied(node_id):
            raise ContractError(
                "DEPENDENCIES_NOT_READY",
                f"Gate {node_id} predecessors are not complete",
                {"fix": "Finish upstream stages first"},
            )
        if gate.status not in (StageStatus.PENDING, StageStatus.STALE):
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Gate {node_id} cannot open from {gate.status.value}",
                {"fix": "Open only PENDING or STALE gates"},
            )
        return self._events(
            start_seq,
            run_id,
            node_id,
            [("GateOpened", {"gate": node_id})],
            actor=actor,
            ts=ts,
        )

    def _build_submit_review(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_active(state)
        gate_id = payload.get("gate", payload.get("node_id"))
        if not isinstance(gate_id, str) or gate_id not in self.dag.nodes:
            raise ContractError(
                "UNKNOWN_NODE",
                "submit_review requires a valid gate",
                {"field": "gate", "fix": "Use G1-G5"},
            )
        spec = self.dag.node(gate_id)
        gate = state.node_state(gate_id)
        if spec.kind != "gate":
            raise ContractError(
                "NOT_A_GATE",
                f"Node {gate_id} is not a gate",
                {"field": "gate", "fix": "Use G1-G5"},
            )
        if gate.status not in (
            StageStatus.WAITING_REVIEW,
            StageStatus.IN_REVIEW,
            StageStatus.CHANGES_REQUESTED,
        ):
            raise ContractError(
                "INVALID_NODE_STATE",
                f"Gate {gate_id} is not awaiting review",
                {"fix": "Open the gate before submitting a review"},
            )
        binding = self._binding(payload)
        if binding != state.binding:
            raise ContractError(
                "APPROVAL_BINDING_MISMATCH",
                "Review binding does not match the Run revision",
                {"field": "binding", "current": state.binding, "fix": "Use the current revision binding"},
            )
        decision = payload.get("decision")
        comment = payload.get("comment", "")
        review_payload = {
            "gate": gate_id,
            "decision": decision,
            "actor": actor,
            "comment": comment,
            **binding,
        }
        if decision in ("approve", "approve_with_concern"):
            event_type = "ApprovalGranted"
        elif decision == "request_changes":
            event_type = "ChangesRequested"
        elif decision == "comment":
            event_type = "ReviewCommented"
        else:
            raise ContractError(
                "INVALID_DECISION",
                f"Unsupported review decision: {decision}",
                {"field": "decision", "fix": "Use approve, approve_with_concern, request_changes, or comment"},
            )
        annotations = normalize_annotations(payload.get("annotations"), dag=self.dag)
        agent_responses = normalize_agent_responses(payload.get("agent_responses"))
        items: list[tuple[str, Mapping[str, Any]]] = []
        for annotation in annotations:
            items.append(
                (
                    "ReviewCommented",
                    {
                        "gate": gate_id,
                        "decision": "comment",
                        "actor": actor,
                        "comment": annotation["comment"],
                        **binding,
                        "annotation": annotation,
                    },
                )
            )
        for response in agent_responses:
            items.append(
                (
                    "ReviewCommented",
                    {
                        "gate": gate_id,
                        "decision": "comment",
                        "actor": actor,
                        "comment": response["response"],
                        **binding,
                        "agent_response": response,
                    },
                )
            )
        items.append((event_type, review_payload))
        return self._events(
            start_seq,
            run_id,
            gate_id,
            items,
            actor=actor,
            ts=ts,
        )

    def _build_cancel_run(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_created(state)
        if state.cancel_requested:
            raise ContractError(
                "RUN_ALREADY_CANCELLED",
                "Run cancellation was already requested",
                {"fix": "Do not issue a second cancellation"},
            )
        reason = payload.get("reason", "requested")
        return self._events(
            start_seq,
            run_id,
            None,
            [("RunCancelled", {"cooperative": True, "reason": reason})],
            actor=actor,
            ts=ts,
        )

    def _build_invalidate_node(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_created(state)
        node_id = self._node_id(payload)
        reason = payload.get("reason", "explicit invalidation")
        affected = self._affected_nodes(node_id)
        self._reject_active(state, affected)
        items: list[tuple[str, Mapping[str, Any]]] = [
            ("NodeStaled", {"reason": reason, "trigger": "invalidate"})
        ]
        for gate_id in self.dag.topological_order:
            if gate_id not in affected:
                continue
            approval = state.nodes[gate_id].approval
            if approval is not None:
                old_binding = {key: approval[key] for key in APPROVAL_BINDING_FIELDS}
                items.append(
                    (
                        "ApprovalExpired",
                        {
                            "gate": gate_id,
                            "old_binding": old_binding,
                            "reason": reason,
                        },
                    )
                )
        return self._events(
            start_seq, run_id, node_id, items, actor=actor, ts=ts
        )

    def _build_change_revision(
        self, state, run_id, payload, actor, ts, start_seq
    ) -> list[dict[str, Any]]:
        self._require_created(state)
        new_binding = self._binding(payload)
        if new_binding == state.binding:
            raise ContractError(
                "NO_BINDING_CHANGE",
                "Revision binding did not change",
                {"fix": "Provide a changed revision, DAG, or policy value"},
            )
        node_id = payload.get("node_id")
        if node_id is not None:
            node_id = self._node_id(payload)
            self._reject_active(state, self._affected_nodes(node_id))
        reason = payload.get("reason", "revision changed")
        items: list[tuple[str, Mapping[str, Any]]] = [
            (
                "NodeStaled",
                {"reason": reason, "trigger": "revision_change", "new_binding": new_binding},
            )
        ]
        for gate_id in self.dag.topological_order:
            approval = state.nodes[gate_id].approval
            if approval is not None:
                old_binding = {key: approval[key] for key in APPROVAL_BINDING_FIELDS}
                items.append(
                    (
                        "ApprovalExpired",
                        {
                            "gate": gate_id,
                            "old_binding": old_binding,
                            "reason": reason,
                        },
                    )
                )
        return self._events(
            start_seq, run_id, node_id, items, actor=actor, ts=ts
        )
