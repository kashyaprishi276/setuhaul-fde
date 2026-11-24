"""Read-only queries that turn DB rows into contract models. No decisions here. Track A owns it."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from setuhaul.contracts import (
    AppointmentView,
    Confidence,
    DockView,
    EtaUpdateView,
    FacilitySnapshot,
    OutageView,
    ShipmentContext,
    SlotView,
)

LIVE_APPOINTMENT_STATUSES = ("PENDING_CONFIRMATION", "CONFIRMED", "IN_PROGRESS")
# Dock events that make a dock unusable. CAPACITY_REDUCTION does not block (D10, U6).
BLOCKING_DOCK_EVENTS = ("BREAKDOWN", "MAINTENANCE", "MANUAL_BLOCK")
_LIVE = ",".join(f"'{s}'" for s in LIVE_APPOINTMENT_STATUSES)
_BLOCKING = ",".join(f"'{s}'" for s in BLOCKING_DOCK_EVENTS)


def ts(raw: str | None) -> datetime | None:
    """Parse a seed timestamp ('2026-08-04T10:15:00+05:30') into an aware datetime."""
    if raw is None:
        return None
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        raise ValueError(f"timestamp without offset: {raw!r}")
    return dt


def _ts(raw: str) -> datetime:
    dt = ts(raw)
    assert dt is not None
    return dt


_SHIPMENT_SQL = """
SELECT s.*, f.facility_name, c.gate_in_ts
FROM shipments s
JOIN facilities f ON f.facility_id = s.destination_facility_id
LEFT JOIN facility_checkins c ON c.shipment_id = s.shipment_id
"""


def _current_appointment(conn: sqlite3.Connection, shipment_id: str) -> AppointmentView | None:
    row = conn.execute(
        f"""
        SELECT a.appointment_id, a.slot_id, a.appointment_status, sl.dock_id, d.dock_code,
               sl.slot_start_ts, sl.slot_end_ts
        FROM appointments a
        JOIN appointment_slots sl ON sl.slot_id = a.slot_id
        JOIN docks d ON d.dock_id = sl.dock_id
        WHERE a.shipment_id = ? AND a.is_current = 1 AND a.appointment_status IN ({_LIVE})
        """,
        (shipment_id,),
    ).fetchone()
    if row is None:
        return None
    return AppointmentView(
        appointment_id=row["appointment_id"],
        slot_id=row["slot_id"],
        dock_id=row["dock_id"],
        dock_code=row["dock_code"],
        slot_start=_ts(row["slot_start_ts"]),
        slot_end=_ts(row["slot_end_ts"]),
        status=row["appointment_status"],
    )


def _context(conn: sqlite3.Connection, row: sqlite3.Row) -> ShipmentContext:
    return ShipmentContext(
        shipment_id=row["shipment_id"],
        driver_id=row["driver_id"],
        vehicle_id=row["vehicle_id"],
        facility_id=row["destination_facility_id"],
        facility_name=row["facility_name"],
        required_dock_type=row["required_dock_type"],
        temperature_control_required=bool(row["temperature_control_required"]),
        load_weight_kg=row["load_weight_kg"],
        expected_unload_min=row["expected_unload_min"],
        priority_code=row["priority_code"],
        product_category=row["product_category"],
        current_status=row["current_status"],
        original_eta=_ts(row["original_eta_ts"]),
        latest_eta=ts(row["latest_eta_ts"]),
        gate_in_ts=ts(row["gate_in_ts"]),
        current_appointment=_current_appointment(conn, row["shipment_id"]),
    )


def load_shipment_context(conn: sqlite3.Connection, shipment_id: str) -> ShipmentContext | None:
    """Shipment, facility, latest ETA, gate-in and current live appointment, or None."""
    row = conn.execute(_SHIPMENT_SQL + " WHERE s.shipment_id = ?", (shipment_id,)).fetchone()
    return None if row is None else _context(conn, row)


def live_shipments_for_driver(conn: sqlite3.Connection, driver_id: str) -> list[ShipmentContext]:
    """Shipments not COMPLETED/CANCELLED for this driver (A18: there can be two)."""
    rows = conn.execute(
        _SHIPMENT_SQL
        + " WHERE s.driver_id = ? AND s.current_status NOT IN ('COMPLETED','CANCELLED')"
        " ORDER BY julianday(s.original_eta_ts), s.shipment_id",
        (driver_id,),
    ).fetchall()
    return [_context(conn, r) for r in rows]


def live_shipments_for_facility(
    conn: sqlite3.Connection, facility_id: str
) -> list[ShipmentContext]:
    """Shipments not COMPLETED/CANCELLED bound for this facility (the scheduler's trucks)."""
    rows = conn.execute(
        _SHIPMENT_SQL + " WHERE s.destination_facility_id = ?"
        " AND s.current_status NOT IN ('COMPLETED','CANCELLED') ORDER BY s.shipment_id",
        (facility_id,),
    ).fetchall()
    return [_context(conn, r) for r in rows]


def latest_eta_update(conn: sqlite3.Connection, shipment_id: str) -> EtaUpdateView | None:
    """Newest eta_updates row by created_at. Do not use v_latest_eta (A07 misreports)."""
    row = conn.execute(
        "SELECT * FROM eta_updates WHERE shipment_id = ? "
        "ORDER BY julianday(created_at) DESC, eta_update_id DESC LIMIT 1",
        (shipment_id,),
    ).fetchone()
    if row is None:
        return None
    return EtaUpdateView(
        eta_update_id=row["eta_update_id"],
        source_type=row["source_type"],
        declared_eta=_ts(row["declared_eta_ts"]),
        confidence=Confidence(row["confidence_code"]),
        created_at=_ts(row["created_at"]),
        note=row["note"],
    )


def _rule(conn: sqlite3.Connection, facility_id: str, rule_type: str, as_of: datetime):
    row = conn.execute(
        """
        SELECT rule_value FROM facility_rules
        WHERE facility_id = ? AND rule_type = ? AND active_flag = 1
          AND (effective_from IS NULL OR effective_from <= ?)
          AND (effective_to IS NULL OR effective_to >= ?)
        ORDER BY rule_id DESC LIMIT 1
        """,
        (facility_id, rule_type, as_of.date().isoformat(), as_of.date().isoformat()),
    ).fetchone()
    return None if row is None else row[0]


def load_facility_snapshot(
    conn: sqlite3.Connection, facility_id: str, as_of: datetime
) -> FacilitySnapshot:
    """Docks, slot grid with ACTIVE claims, outages (dock_status_events) and rules at `as_of`.
    Do not build availability from v_slot_availability (A14)."""
    fac = conn.execute("SELECT * FROM facilities WHERE facility_id = ?", (facility_id,)).fetchone()
    if fac is None:
        raise KeyError(f"unknown facility {facility_id}")

    docks = tuple(
        DockView(
            dock_id=r["dock_id"],
            dock_code=r["dock_code"],
            dock_type=r["dock_type"],
            supports_refrigerated=bool(r["supports_refrigerated"]),
            max_vehicle_weight_kg=r["max_vehicle_weight_kg"],
            dock_status=r["dock_status"],
        )
        for r in conn.execute(
            "SELECT * FROM docks WHERE facility_id = ? ORDER BY dock_code", (facility_id,)
        )
    )
    slots = tuple(
        SlotView(
            slot_id=r["slot_id"],
            dock_id=r["dock_id"],
            start=_ts(r["slot_start_ts"]),
            end=_ts(r["slot_end_ts"]),
            slot_status=r["slot_status"],
            claimed_by_shipment=r["claimed_by"],
        )
        for r in conn.execute(
            """
            SELECT sl.*, c.shipment_id AS claimed_by
            FROM appointment_slots sl
            LEFT JOIN slot_claims c ON c.slot_id = sl.slot_id AND c.claim_status = 'ACTIVE'
            WHERE sl.facility_id = ?
            ORDER BY sl.dock_id, julianday(sl.slot_start_ts)
            """,
            (facility_id,),
        )
    )
    outages = tuple(
        OutageView(
            dock_id=r["dock_id"],
            start=_ts(r["event_start_ts"]),
            end=ts(r["event_end_ts"]),
            kind=r["event_type"],
        )
        for r in conn.execute(
            f"""
            SELECT e.* FROM dock_status_events e JOIN docks d ON d.dock_id = e.dock_id
            WHERE d.facility_id = ? AND e.event_type IN ({_BLOCKING})
            ORDER BY e.dock_id, julianday(e.event_start_ts)
            """,
            (facility_id,),
        )
    )
    grace = _rule(conn, facility_id, "NO_SHOW_GRACE_MIN", as_of)
    return FacilitySnapshot(
        facility_id=facility_id,
        as_of=as_of,
        open_time=fac["open_time"],
        close_time=fac["close_time"],
        checkin_grace_min=fac["checkin_grace_min"],
        last_new_start=_rule(conn, facility_id, "LAST_NEW_START_TIME", as_of),
        no_show_grace_min=int(grace) if grace is not None else fac["checkin_grace_min"],
        docks=docks,
        slots=slots,
        outages=outages,
    )
