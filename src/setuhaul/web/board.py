"""Read-only queries for the web pages: the live dock board and the demo driver list.

Display only. Nothing here decides capacity; the board shows what slot_claims, appointment_slots
and dock_status_events say right now. A HOLD whose expires_at has passed is shown as FREE even if
lazy expiry hasn't run yet, because capacity.py expires it before any new claim.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

BLOCKING_EVENTS = ("BREAKDOWN", "MAINTENANCE", "MANUAL_BLOCK")  # D10: not CAPACITY_REDUCTION

_SLOTS_SQL = f"""
SELECT sl.slot_id, sl.dock_id, sl.slot_start_ts, sl.slot_end_ts, sl.slot_status, sl.block_reason,
       c.claim_kind, c.shipment_id AS claim_shipment, h.expires_at AS hold_expires_at,
       (SELECT e.event_type || ': ' || e.reason FROM dock_status_events e
         WHERE e.dock_id = sl.dock_id
           AND e.event_type IN ({",".join("?" * len(BLOCKING_EVENTS))})
           AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
           AND (e.event_end_ts IS NULL OR julianday(e.event_end_ts) > julianday(sl.slot_start_ts))
         ORDER BY e.event_start_ts LIMIT 1) AS outage
FROM appointment_slots sl
LEFT JOIN slot_claims c ON c.slot_id = sl.slot_id AND c.claim_status = 'ACTIVE'
LEFT JOIN holds h ON h.hold_id = c.hold_id
WHERE sl.facility_id = ?
ORDER BY sl.dock_id, sl.slot_start_ts
"""


def _slot_state(row: sqlite3.Row, now: datetime) -> tuple[str, str | None]:
    kind = row["claim_kind"]
    if kind == "HOLD":
        expires = datetime.fromisoformat(row["hold_expires_at"])
        if expires > now:
            return "HELD", row["claim_shipment"]
    elif kind == "BOOKING":
        return "BOOKED", row["claim_shipment"]
    if row["slot_status"] != "OPEN":
        return "BLOCKED", None
    if row["outage"]:
        return "OUTAGE", None
    if datetime.fromisoformat(row["slot_end_ts"]) <= now:
        return "PAST", None
    return "FREE", None


def board(conn: sqlite3.Connection, facility_id: str, now: datetime) -> dict[str, Any]:
    fac = conn.execute(
        "SELECT facility_id, facility_name, open_time, close_time FROM facilities "
        "WHERE facility_id = ?",
        (facility_id,),
    ).fetchone()
    if fac is None:
        raise KeyError(facility_id)
    docks = [
        dict(r)
        for r in conn.execute(
            "SELECT dock_id, dock_code, dock_type, max_vehicle_weight_kg, dock_status "
            "FROM docks WHERE facility_id = ? ORDER BY dock_code",
            (facility_id,),
        )
    ]
    slots = []
    for r in conn.execute(_SLOTS_SQL, (*BLOCKING_EVENTS, facility_id)):
        state, shipment = _slot_state(r, now)
        slot = {
            "slot_id": r["slot_id"],
            "dock_id": r["dock_id"],
            "start": r["slot_start_ts"],
            "end": r["slot_end_ts"],
            "state": state,
            "shipment_id": shipment,
            "note": r["block_reason"] or r["outage"],
        }
        if state == "HELD":  # the UI's TTL ring (handoff.md §3.2); never frees a slot itself
            slot["hold_expires_at"] = r["hold_expires_at"]
        slots.append(slot)
    handoffs = [
        dict(r)
        for r in conn.execute(
            "SELECT handoff_id, shipment_id, reason_code, urgency, delivery_status, created_at "
            "FROM handoffs WHERE facility_id = ? ORDER BY created_at DESC LIMIT 10",
            (facility_id,),
        )
    ]
    facilities = [  # the Docks page's facility switcher
        dict(r)
        for r in conn.execute(
            "SELECT facility_id, facility_name, city FROM facilities "
            "WHERE active_flag = 1 ORDER BY facility_id"
        )
    ]
    return {
        "facility": dict(fac),
        "facilities": facilities,
        "now": now.isoformat(),
        "docks": docks,
        "slots": slots,
        "handoffs": handoffs,
    }


def demo_drivers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Seed drivers with their live shipments, for the chat page's driver picker."""
    rows = conn.execute(
        """
        SELECT d.driver_id, d.driver_name, s.shipment_id, f.facility_name, s.original_eta_ts,
               s.required_dock_type, s.current_status
        FROM drivers d
        JOIN shipments s ON s.driver_id = d.driver_id
        JOIN facilities f ON f.facility_id = s.destination_facility_id
        WHERE s.current_status NOT IN ('COMPLETED', 'CANCELLED')
        ORDER BY d.driver_id, s.original_eta_ts
        """
    ).fetchall()
    drivers: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = drivers.setdefault(
            r["driver_id"],
            {"driver_id": r["driver_id"], "name": r["driver_name"], "shipments": []},
        )
        d["shipments"].append(
            {
                "shipment_id": r["shipment_id"],
                "facility": r["facility_name"],
                "planned_eta": r["original_eta_ts"],
                "dock_type": r["required_dock_type"],
                "status": r["current_status"],
            }
        )
    return list(drivers.values())
