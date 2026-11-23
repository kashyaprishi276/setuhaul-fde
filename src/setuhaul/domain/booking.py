"""Pure booking rules: which appointment statuses are live and which transitions are allowed."""

from __future__ import annotations

# Matches the seed's partial unique indexes (ux_active_appointment_per_slot / _per_shipment).
LIVE_APPOINTMENT_STATUSES = frozenset({"PENDING_CONFIRMATION", "CONFIRMED", "IN_PROGRESS"})

APPOINTMENT_TRANSITIONS: dict[str, frozenset[str]] = {
    "PENDING_CONFIRMATION": frozenset({"CONFIRMED", "CANCELLED", "REJECTED"}),
    "CONFIRMED": frozenset({"IN_PROGRESS", "CANCELLED", "NO_SHOW"}),
    "IN_PROGRESS": frozenset({"COMPLETED"}),
}


def can_transition(current: str, target: str) -> bool:
    return target in APPOINTMENT_TRANSITIONS.get(current, frozenset())


def can_be_replaced_by_chat(status: str) -> bool:
    """A driver chat may move a PENDING or CONFIRMED appointment, never one already unloading."""
    return status in {"PENDING_CONFIRMATION", "CONFIRMED"}
