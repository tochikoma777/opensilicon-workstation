"""The 13-stage status model and allowed transitions."""

from __future__ import annotations

from enum import Enum


class StageStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    WAITING_REVIEW = "WAITING_REVIEW"
    SKIPPED = "SKIPPED"
    STALE = "STALE"
    INCONCLUSIVE = "INCONCLUSIVE"
    EXPIRED = "EXPIRED"
    PROPOSED = "PROPOSED"
    IN_REVIEW = "IN_REVIEW"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"


ALLOWED_TRANSITIONS: dict[StageStatus, frozenset[StageStatus]] = {
    StageStatus.PENDING: frozenset(
        {
            StageStatus.RUNNING,
            StageStatus.SUCCEEDED,
            StageStatus.FAILED,
            StageStatus.BLOCKED,
            StageStatus.WAITING_REVIEW,
            StageStatus.SKIPPED,
            StageStatus.STALE,
            StageStatus.PROPOSED,
        }
    ),
    StageStatus.RUNNING: frozenset(
        {
            StageStatus.SUCCEEDED,
            StageStatus.FAILED,
            StageStatus.BLOCKED,
            StageStatus.INCONCLUSIVE,
            StageStatus.STALE,
        }
    ),
    StageStatus.SUCCEEDED: frozenset({StageStatus.STALE}),
    StageStatus.FAILED: frozenset(
        {StageStatus.STALE, StageStatus.PENDING, StageStatus.RUNNING, StageStatus.BLOCKED}
    ),
    StageStatus.BLOCKED: frozenset(
        {StageStatus.STALE, StageStatus.PENDING, StageStatus.FAILED}
    ),
    StageStatus.WAITING_REVIEW: frozenset(
        {
            StageStatus.IN_REVIEW,
            StageStatus.SUCCEEDED,
            StageStatus.CHANGES_REQUESTED,
            StageStatus.EXPIRED,
            StageStatus.STALE,
        }
    ),
    StageStatus.SKIPPED: frozenset(),
    StageStatus.STALE: frozenset(
        {
            StageStatus.PENDING,
            StageStatus.RUNNING,
            StageStatus.WAITING_REVIEW,
            StageStatus.SKIPPED,
        }
    ),
    StageStatus.INCONCLUSIVE: frozenset(
        {StageStatus.RUNNING, StageStatus.STALE, StageStatus.BLOCKED}
    ),
    StageStatus.EXPIRED: frozenset(
        {StageStatus.WAITING_REVIEW, StageStatus.STALE, StageStatus.PENDING}
    ),
    StageStatus.PROPOSED: frozenset(
        {
            StageStatus.WAITING_REVIEW,
            StageStatus.IN_REVIEW,
            StageStatus.SKIPPED,
            StageStatus.STALE,
        }
    ),
    StageStatus.IN_REVIEW: frozenset(
        {
            StageStatus.SUCCEEDED,
            StageStatus.CHANGES_REQUESTED,
            StageStatus.EXPIRED,
            StageStatus.STALE,
        }
    ),
    StageStatus.CHANGES_REQUESTED: frozenset(
        {
            StageStatus.IN_REVIEW,
            StageStatus.SUCCEEDED,
            StageStatus.PENDING,
            StageStatus.STALE,
        }
    ),
}


def can_transition(current: StageStatus, target: StageStatus) -> bool:
    return current == target or target in ALLOWED_TRANSITIONS[current]
