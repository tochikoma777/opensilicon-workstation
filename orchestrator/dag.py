"""Static S0-S15 and G1-G5 DAG compilation."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from typing import Iterable, Mapping

from orchestrator.contracts.common import ContractError


@dataclass(frozen=True)
class NodeSpec:
    node_id: str
    title: str
    kind: str
    depends_on: tuple[str, ...] = ()
    skippable: bool = False


class Dag:
    def __init__(self, nodes: Iterable[NodeSpec]):
        node_list = tuple(nodes)
        by_id: dict[str, NodeSpec] = {}
        for node in node_list:
            if not node.node_id or node.node_id in by_id:
                raise ContractError(
                    "INVALID_DAG",
                    f"Duplicate or empty node_id: {node.node_id!r}",
                    {"field": "node_id", "fix": "Give every DAG node a unique ID"},
                )
            if node.kind not in ("stage", "gate"):
                raise ContractError(
                    "INVALID_DAG",
                    f"Unsupported node kind: {node.kind}",
                    {"field": "kind", "fix": "Use 'stage' or 'gate'"},
                )
            by_id[node.node_id] = node
        for node in node_list:
            missing = [dep for dep in node.depends_on if dep not in by_id]
            if missing:
                raise ContractError(
                    "INVALID_DAG",
                    f"Node {node.node_id} has unknown dependencies",
                    {"field": "depends_on", "missing": missing, "fix": "Add the nodes or fix dependencies"},
                )
            if node.node_id in node.depends_on:
                raise ContractError(
                    "DAG_CYCLE",
                    f"Node {node.node_id} depends on itself",
                    {"field": "depends_on", "fix": "Remove the self-dependency"},
                )

        indegree = {node.node_id: len(node.depends_on) for node in node_list}
        dependents: dict[str, list[str]] = {node.node_id: [] for node in node_list}
        for node in node_list:
            for dep in node.depends_on:
                dependents[dep].append(node.node_id)
        queue = deque(node.node_id for node in node_list if indegree[node.node_id] == 0)
        order: list[str] = []
        while queue:
            current = queue.popleft()
            order.append(current)
            for child in dependents[current]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        if len(order) != len(node_list):
            raise ContractError(
                "DAG_CYCLE",
                "Static DAG contains a cycle",
                {"fix": "Remove cyclic dependencies; M0 has no controlled back edges"},
            )

        self.nodes: Mapping[str, NodeSpec] = by_id
        self.topological_order: tuple[str, ...] = tuple(order)
        self._dependents = {key: tuple(value) for key, value in dependents.items()}

    def node(self, node_id: str) -> NodeSpec:
        if node_id not in self.nodes:
            raise ContractError(
                "UNKNOWN_NODE",
                f"Unknown DAG node: {node_id}",
                {"field": "node_id", "fix": "Use a node from the compiled DAG"},
            )
        return self.nodes[node_id]

    def downstream_closure(self, node_id: str) -> frozenset[str]:
        self.node(node_id)
        found: set[str] = set()
        pending = list(self._dependents[node_id])
        while pending:
            current = pending.pop()
            if current in found:
                continue
            found.add(current)
            pending.extend(self._dependents[current])
        return frozenset(found)


@lru_cache(maxsize=1)
def default_dag() -> Dag:
    specs: list[NodeSpec] = []
    previous: str | None = None

    def add(
        node_id: str,
        title: str,
        kind: str = "stage",
        *,
        skippable: bool = False,
    ) -> None:
        nonlocal previous
        depends = (previous,) if previous is not None else ()
        specs.append(
            NodeSpec(
                node_id=node_id,
                title=title,
                kind=kind,
                depends_on=depends,
                skippable=skippable,
            )
        )
        previous = node_id

    add("S0", "spec_review", skippable=True)
    add("G1", "spec_review_gate", "gate")
    add("S1", "rtl_gen", skippable=True)
    add("G2", "rtl_gate", "gate")
    add("S2", "lint")
    add("S2'", "formal_light", skippable=True)
    add("S3", "sim_func")
    add("S4", "sim_cov")
    add("G3", "functional_coverage_gate", "gate")
    add("S5", "synth")
    add("S5b", "equiv_check", skippable=True)
    add("G4", "netlist_gate", "gate")
    add("S6", "floorplan_pdn")
    add("G5", "layout_gate", "gate")
    add("S7", "placement")
    add("S8", "cts")
    add("S9", "route")
    add("S10", "sta_signoff")
    add("S11", "drc_signoff")
    add("S12", "lvs_signoff")
    add("S13", "finalize")
    add("S14", "gds_export")
    add("S15", "evidence")
    return Dag(specs)
