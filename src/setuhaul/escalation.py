"""Hand-off records for cases with no safe automatic outcome (decisions 10 and 12). Track B."""

from __future__ import annotations

import sqlite3

from setuhaul.clock import Clock
from setuhaul.contracts import (
    DriverFacts,
    EscalationReason,
    HandoffRecord,
    ShipmentContext,
    SlotOption,
)


def escalate(
    conn: sqlite3.Connection,
    reason: EscalationReason,
    *,
    key: str,
    clock: Clock,
    thread_id: str | None,
    ctx: ShipmentContext | None,
    facts: DriverFacts | None,
    options_tried: list[SlotOption],
    needs_approval: list[SlotOption],
) -> HandoffRecord:
    """Build, store (handoffs) and route the record. The recipient must be an active
    facility_contacts row with a phone or email; otherwise OPS_QUEUE, flagged (A22, A30).
    Perishable loads are URGENT."""
    raise NotImplementedError("Track B · P6")
