"""Pure hold rules: lifetime and allowed transitions (docs/state-model.md §2)."""

from __future__ import annotations

from datetime import datetime, timedelta

HOLD_TRANSITIONS: dict[str, frozenset[str]] = {
    "ACTIVE": frozenset({"CONFIRMED", "RELEASED", "EXPIRED"}),
    "CONFIRMED": frozenset(),
    "RELEASED": frozenset(),
    "EXPIRED": frozenset(),
}


def expires_at(now: datetime, ttl_seconds: int) -> datetime:
    return now + timedelta(seconds=ttl_seconds)


def is_expired(hold_expires_at: datetime, now: datetime) -> bool:
    return hold_expires_at <= now


def can_transition(current: str, target: str) -> bool:
    return target in HOLD_TRANSITIONS.get(current, frozenset())
