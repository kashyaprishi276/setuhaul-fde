"""The only writer of claims, holds and bookings. Every call is one BEGIN IMMEDIATE transaction
that (1) expires due holds, (2) re-checks feasibility against fresh rows, (3) writes with the
partial unique indexes as the final guard. Idempotent by key. Track A owns it."""

from __future__ import annotations

import sqlite3

from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.contracts import ConfirmResult, HoldResult, SlotOption


def hold_option(
    conn: sqlite3.Connection,
    option: SlotOption,
    *,
    key: str,
    thread_id: str | None,
    clock: Clock,
    settings: Settings,
) -> HoldResult:
    """Claim every slot in option.slot_ids for settings.hold_ttl_seconds. Releases the shipment's
    previous ACTIVE hold in the same transaction (a driver switching choice)."""
    raise NotImplementedError("Track A · P3")


def confirm_hold(
    conn: sqlite3.Connection, hold_id: str, *, key: str, clock: Clock, settings: Settings
) -> ConfirmResult:
    """Re-check, then write the appointment (DRIVER_CHAT, CONFIRMED), turn HOLD claims into
    BOOKING claims, and cancel + unclaim the shipment's previous appointment, atomically."""
    raise NotImplementedError("Track A · P3")


def release_hold(conn: sqlite3.Connection, hold_id: str, *, key: str, clock: Clock) -> bool:
    raise NotImplementedError("Track A · P3")


def expire_due_holds(conn: sqlite3.Connection, clock: Clock) -> int:
    """Lazy expiry, also called at the start of hold_option/confirm_hold. Returns rows expired."""
    raise NotImplementedError("Track A · P3")
