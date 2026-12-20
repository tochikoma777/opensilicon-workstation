"""Approval binding checks for revision, DAG, and policy drift."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from orchestrator.contracts.common import ContractError

APPROVAL_BINDING_FIELDS = ("revision_digest", "dag_revision", "policy_revision")


def approval_binding(approval: Mapping[str, Any]) -> dict[str, str]:
    missing = [
        field
        for field in APPROVAL_BINDING_FIELDS
        if not isinstance(approval.get(field), str) or not approval[field]
    ]
    if missing:
        raise ContractError(
            "INVALID_APPROVAL_BINDING",
            "Approval is missing its revision binding",
            {
                "field": missing[0],
                "missing": missing,
                "fix": "Bind approvals to revision_digest, dag_revision, and policy_revision",
            },
        )
    return {field: approval[field] for field in APPROVAL_BINDING_FIELDS}


def is_approval_current(
    approval: Mapping[str, Any],
    *,
    revision_digest: str,
    dag_revision: str,
    policy_revision: str,
) -> bool:
    binding = approval_binding(approval)
    return binding == {
        "revision_digest": revision_digest,
        "dag_revision": dag_revision,
        "policy_revision": policy_revision,
    }


def split_approvals_by_expiry(
    approvals: Sequence[Mapping[str, Any]],
    *,
    revision_digest: str,
    dag_revision: str,
    policy_revision: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    current: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    for approval in approvals:
        target = (
            current
            if is_approval_current(
                approval,
                revision_digest=revision_digest,
                dag_revision=dag_revision,
                policy_revision=policy_revision,
            )
            else expired
        )
        target.append(dict(approval))
    return current, expired
