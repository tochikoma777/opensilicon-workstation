"""Structured review annotations, @agent directives, and response pairing."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from orchestrator.contracts.common import ContractError
from orchestrator.dag import Dag

ANNOTATION_KINDS = ("error", "suggestion", "question")
RESPONSE_STATUSES = ("fixed", "unable", "needs_human")
ANCHOR_TYPES = ("line_range", "node")


def _safe_artifact_ref(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(
            "INVALID_ANNOTATION",
            f"{field} must be a non-empty string",
            {"field": field, "fix": "Use a relative artifact reference"},
        )
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ContractError(
            "INVALID_ANNOTATION_ANCHOR",
            "artifact_ref must stay inside the run artifact namespace",
            {
                "field": field,
                "fix": "Use a relative artifact reference without '..'",
            },
        )
    return value


def _normalize_anchor(anchor: Any, dag: Dag | None) -> dict[str, Any]:
    if not isinstance(anchor, Mapping):
        raise ContractError(
            "INVALID_ANNOTATION_ANCHOR",
            "annotation anchor must be an object",
            {"field": "anchor", "fix": "Use line_range or node anchor"},
        )
    anchor_type = anchor.get("type")
    if anchor_type not in ANCHOR_TYPES:
        raise ContractError(
            "INVALID_ANNOTATION_ANCHOR",
            f"Unsupported anchor type: {anchor_type!r}",
            {"field": "anchor.type", "fix": f"Use one of {ANCHOR_TYPES}"},
        )
    if anchor_type == "line_range":
        if set(anchor) - {"type", "start", "end"}:
            raise ContractError(
                "INVALID_ANNOTATION_ANCHOR",
                "line_range anchor only accepts type/start/end",
                {"field": "anchor", "fix": "Remove unexpected anchor fields"},
            )
        start = anchor.get("start")
        end = anchor.get("end")
        if (
            not isinstance(start, int)
            or isinstance(start, bool)
            or not isinstance(end, int)
            or isinstance(end, bool)
            or start < 1
            or end < start
        ):
            raise ContractError(
                "INVALID_ANNOTATION_ANCHOR",
                "line_range requires integer 1 <= start <= end",
                {
                    "field": "anchor",
                    "fix": "Provide 1-based start/end lines with end >= start",
                },
            )
        return {"type": "line_range", "start": start, "end": end}
    if set(anchor) - {"type", "node_id"}:
        raise ContractError(
            "INVALID_ANNOTATION_ANCHOR",
            "node anchor only accepts type/node_id",
            {"field": "anchor", "fix": "Remove unexpected anchor fields"},
        )
    node_id = anchor.get("node_id")
    if not isinstance(node_id, str) or not node_id:
        raise ContractError(
            "INVALID_ANNOTATION_ANCHOR",
            "node anchor requires a non-empty node_id",
            {"field": "anchor.node_id", "fix": "Provide a DAG node ID"},
        )
    if dag is not None:
        dag.node(node_id)
    return {"type": "node", "node_id": node_id}


def normalize_annotation(raw: Any, dag: Dag | None = None) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ContractError(
            "INVALID_ANNOTATION",
            "annotation must be an object",
            {"field": "annotations", "fix": "Provide structured annotation objects"},
        )
    annotation_id = raw.get("id")
    if not isinstance(annotation_id, str) or not annotation_id.strip():
        raise ContractError(
            "INVALID_ANNOTATION",
            "annotation id must be a non-empty string",
            {"field": "annotations.id", "fix": "Give every annotation a unique id"},
        )
    artifact_ref = _safe_artifact_ref(raw.get("artifact_ref"), "artifact_ref")
    selected_text = raw.get("selected_text", "")
    if not isinstance(selected_text, str):
        raise ContractError(
            "INVALID_ANNOTATION",
            "selected_text must be a string",
            {"field": "selected_text", "fix": "Pass the selected text as a string"},
        )
    comment = raw.get("comment")
    if not isinstance(comment, str) or not comment.strip():
        raise ContractError(
            "INVALID_ANNOTATION",
            "annotation comment must be non-empty",
            {"field": "comment", "fix": "Provide the review comment"},
        )
    kind = raw.get("kind", "error")
    if kind not in ANNOTATION_KINDS:
        raise ContractError(
            "INVALID_ANNOTATION",
            f"Unsupported annotation kind: {kind!r}",
            {"field": "kind", "fix": f"Use one of {ANNOTATION_KINDS}"},
        )
    created_by = raw.get("created_by", "human")
    if not isinstance(created_by, str) or not created_by.strip():
        raise ContractError(
            "INVALID_ANNOTATION",
            "created_by must be a non-empty string",
            {"field": "created_by", "fix": "Use human or an auditable actor id"},
        )
    return {
        "id": annotation_id,
        "artifact_ref": artifact_ref,
        "anchor": _normalize_anchor(raw.get("anchor"), dag),
        "selected_text": selected_text,
        "comment": comment,
        "kind": kind,
        "is_agent_directive": comment.lstrip().startswith("@agent"),
        "created_by": created_by,
    }


def normalize_annotations(
    raw_items: Sequence[Any] | None, *, dag: Dag | None = None
) -> list[dict[str, Any]]:
    if raw_items is None:
        return []
    if not isinstance(raw_items, list):
        raise ContractError(
            "INVALID_ANNOTATION",
            "annotations must be a list",
            {"field": "annotations", "fix": "Use a list of annotation objects"},
        )
    normalized = [normalize_annotation(item, dag=dag) for item in raw_items]
    seen: set[str] = set()
    for item in normalized:
        if item["id"] in seen:
            raise ContractError(
                "DUPLICATE_ANNOTATION",
                f"Duplicate annotation id: {item['id']}",
                {"field": "annotations.id", "fix": "Use unique annotation ids"},
            )
        seen.add(item["id"])
    return normalized


def normalize_agent_response(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ContractError(
            "INVALID_AGENT_RESPONSE",
            "agent response must be an object",
            {"field": "agent_responses", "fix": "Provide annotation_id/status/response"},
        )
    annotation_id = raw.get("annotation_id")
    if not isinstance(annotation_id, str) or not annotation_id.strip():
        raise ContractError(
            "INVALID_AGENT_RESPONSE",
            "annotation_id must be a non-empty string",
            {"field": "agent_responses.annotation_id", "fix": "Reference a directive"},
        )
    status = raw.get("status")
    if status not in RESPONSE_STATUSES:
        raise ContractError(
            "INVALID_AGENT_RESPONSE",
            f"Unsupported agent response status: {status!r}",
            {"field": "agent_responses.status", "fix": f"Use one of {RESPONSE_STATUSES}"},
        )
    response = raw.get("response")
    if not isinstance(response, str) or not response.strip():
        raise ContractError(
            "INVALID_AGENT_RESPONSE",
            "response text must be non-empty",
            {"field": "agent_responses.response", "fix": "Provide response text"},
        )
    normalized = {
        "annotation_id": annotation_id,
        "status": status,
        "response": response,
    }
    if isinstance(raw.get("created_by"), str) and raw["created_by"]:
        normalized["created_by"] = raw["created_by"]
    return normalized


def normalize_agent_responses(
    raw_items: Sequence[Any] | None,
) -> list[dict[str, Any]]:
    if raw_items is None:
        return []
    if not isinstance(raw_items, list):
        raise ContractError(
            "INVALID_AGENT_RESPONSE",
            "agent_responses must be a list",
            {"field": "agent_responses", "fix": "Use a list of response objects"},
        )
    normalized = [normalize_agent_response(item) for item in raw_items]
    seen: set[str] = set()
    for item in normalized:
        if item["annotation_id"] in seen:
            raise ContractError(
                "DUPLICATE_AGENT_RESPONSE",
                "Duplicate response for annotation",
                {
                    "field": "agent_responses.annotation_id",
                    "annotation_id": item["annotation_id"],
                    "fix": "Return exactly one response per annotation",
                },
            )
        seen.add(item["annotation_id"])
    return normalized


def _anchor_sort_key(annotation: Mapping[str, Any]) -> tuple[Any, ...]:
    anchor = annotation["anchor"]
    if anchor["type"] == "line_range":
        return (0, anchor["start"], anchor["end"])
    return (1, anchor["node_id"], 0)


def extract_agent_directives(
    annotations: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    directives: list[dict[str, Any]] = []
    for annotation in annotations:
        if not annotation.get("is_agent_directive"):
            continue
        anchor = annotation["anchor"]
        lines = (
            [anchor["start"], anchor["end"]]
            if anchor["type"] == "line_range"
            else None
        )
        directives.append(
            {
                "annotation_id": annotation["id"],
                "file": annotation["artifact_ref"],
                "lines": lines,
                "node_id": anchor["node_id"] if anchor["type"] == "node" else None,
                "anchor": dict(anchor),
                "selected_text": annotation.get("selected_text", ""),
                "comment": annotation["comment"],
            }
        )
    directives.sort(
        key=lambda item: (
            item["file"],
            0 if item["lines"] else 1,
            item["lines"][0] if item["lines"] else 0,
            item["node_id"] or "",
            item["annotation_id"],
        )
    )
    return directives


def pair_agent_responses(
    directives: Sequence[Mapping[str, Any]],
    responses: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    by_annotation = {item["annotation_id"]: dict(item) for item in responses}
    used: set[str] = set()
    pairs: list[dict[str, Any]] = []
    unanswered: list[str] = []
    for directive in directives:
        annotation_id = directive["annotation_id"]
        matched = by_annotation.get(annotation_id)
        if matched is not None:
            used.add(annotation_id)
            pairs.append(
                {
                    "directive": dict(directive),
                    "response": dict(matched),
                    "answered": True,
                }
            )
        else:
            unanswered.append(annotation_id)
            pairs.append(
                {
                    "directive": dict(directive),
                    "response": None,
                    "answered": False,
                }
            )
    orphan_responses = [
        dict(item)
        for item in responses
        if item["annotation_id"] not in used
        and item["annotation_id"] not in {d["annotation_id"] for d in directives}
    ]
    return {
        "pairs": pairs,
        "unanswered": unanswered,
        "orphan_responses": orphan_responses,
    }
