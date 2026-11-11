"""What the two partial unique indexes do NOT prevent (evidence for audit/findings.md).

The seed enforces exactly two capacity rules:
  ux_active_appointment_per_slot              one live appointment per slot
  ux_current_active_appointment_per_shipment  one current live appointment per shipment
("live" = PENDING_CONFIRMATION, CONFIRMED, IN_PROGRESS.)

Each test below writes one bad row into a throwaway working copy (never the seed), shows that
SQLite accepts it, and, where a clean check exists, shows that the check now returns that row.
That also proves the clean checks C01-C13 can fail, not just pass.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

AUDIT = Path(__file__).resolve().parents[2] / "audit"
TS = "2026-08-04T10:15:00+05:30"


def run_audit_query(conn: sqlite3.Connection, name: str) -> list[str]:
    """Run audit/<name>.sql on `conn` and return its first-column values."""
    sql = (AUDIT / f"{name}.sql").read_text(encoding="utf-8")
    return [str(r[0]) for r in conn.execute(sql)]


def book(
    conn: sqlite3.Connection,
    appointment_id: str,
    shipment_id: str,
    slot_id: str,
    *,
    status: str = "CONFIRMED",
    is_current: int = 1,
    booked_at: str = TS,
) -> None:
    conn.execute(
        "INSERT INTO appointments (appointment_id, shipment_id, slot_id, appointment_status,"
        " booking_source, is_current, booked_at, updated_at)"
        " VALUES (?, ?, ?, ?, 'DRIVER_CHAT', ?, ?, ?)",
        (appointment_id, shipment_id, slot_id, status, is_current, booked_at, TS),
    )


# --- what the indexes DO prevent (positive controls) ---------------------------------------


def test_index_blocks_second_live_booking_on_same_slot(working_db):
    # SLOT-JAI-004 is held by PENDING APT1014A; SHP1012 has no live appointment.
    with pytest.raises(sqlite3.IntegrityError, match="appointments.slot_id"):
        book(working_db, "GAP-POS1", "SHP1012", "SLOT-JAI-004")


def test_index_blocks_second_current_live_booking_for_shipment(working_db):
    # SHP1006 already has current CONFIRMED APT1006; SLOT-JAI-006 is free.
    with pytest.raises(sqlite3.IntegrityError, match="appointments.shipment_id"):
        book(working_db, "GAP-POS2", "SHP1006", "SLOT-JAI-006")


# --- what they do NOT prevent --------------------------------------------------------------


def test_gap1_overlapping_slot_on_same_dock(working_db):
    """Slot uniqueness is (dock, start, end): a shifted copy of a slot is accepted."""
    working_db.execute(
        "INSERT INTO appointment_slots (slot_id, facility_id, dock_id, slot_start_ts,"
        " slot_end_ts, slot_status, created_at) VALUES ('SLOT-GAP-1', 'FAC-JAI-01',"
        " 'DOCK-JAI-D1', '2026-08-04T12:30:00+05:30', '2026-08-04T13:30:00+05:30', 'OPEN', ?)",
        (TS,),
    )
    # SLOT-JAI-005 (D1 12:00-13:00, APT1017) and the new slot can now both be booked.
    book(working_db, "GAP-1", "SHP1012", "SLOT-GAP-1")
    sql = (AUDIT / "C01_slot_overlap_same_dock.sql").read_text(encoding="utf-8")
    pairs = {(r[0], r[1]) for r in working_db.execute(sql)}
    assert pairs == {("SLOT-GAP-1", "SLOT-JAI-005"), ("SLOT-GAP-1", "SLOT-JAI-006")}


def test_gap2_booking_on_blocked_slot(working_db):
    """slot_status is not part of either index: a BLOCKED slot (D3 breakdown) accepts a booking."""
    book(working_db, "GAP-2", "SHP1012", "SLOT-JAI-031")
    assert run_audit_query(working_db, "C06_live_appointment_on_unavailable_slot") == ["GAP-2"]


def test_gap3_booking_on_incompatible_dock(working_db):
    """Dock type and weight are not checked: a 31 t HEAVY load goes onto standard 20 t D1."""
    book(working_db, "GAP-3", "SHP1016", "SLOT-JAI-006")
    assert run_audit_query(working_db, "C13_live_appointment_dock_type") == ["GAP-3"]
    assert "GAP-3" in run_audit_query(working_db, "A15_dock_weight_exceeded")


def test_gap4_second_live_appointment_with_is_current_0(working_db):
    """The shipment index counts only is_current = 1, so one shipment can hold two slots."""
    book(working_db, "GAP-4", "SHP1006", "SLOT-JAI-006", is_current=0)
    live = working_db.execute(
        "SELECT COUNT(*) FROM appointments WHERE shipment_id = 'SHP1006'"
        " AND appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')"
    ).fetchone()[0]
    assert live == 2
    assert run_audit_query(working_db, "C07_live_appointment_not_current") == ["GAP-4"]


def test_gap5_cross_facility_booking(working_db):
    """Nothing ties a slot's facility to the shipment's destination: Jaipur load, Gurugram slot."""
    book(working_db, "GAP-5", "SHP1012", "SLOT-GGN-085")
    assert run_audit_query(working_db, "C03_appointment_at_destination") == ["GAP-5"]


def test_gap6_same_driver_in_two_simultaneous_slots(working_db):
    """Indexes are per slot and per shipment, not per driver or vehicle. DRV007 holds APT1007
    (SHP1007, D1 10:00-11:00); SHP1016, also DRV007, is accepted into D6 09:30-11:00."""
    book(working_db, "GAP-6", "SHP1016", "SLOT-JAI-072")
    clashes = working_db.execute(
        """
        SELECT a.appointment_id, b.appointment_id
        FROM appointments a
        JOIN shipments sa ON sa.shipment_id = a.shipment_id
        JOIN appointment_slots la ON la.slot_id = a.slot_id
        JOIN appointments b ON b.appointment_id > a.appointment_id
        JOIN shipments sb ON sb.shipment_id = b.shipment_id
        JOIN appointment_slots lb ON lb.slot_id = b.slot_id
        WHERE a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
          AND b.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
          AND sa.driver_id = sb.driver_id
          AND julianday(la.slot_start_ts) < julianday(lb.slot_end_ts)
          AND julianday(lb.slot_start_ts) < julianday(la.slot_end_ts)
        """
    ).fetchall()
    assert [tuple(r) for r in clashes] == [("APT1007", "GAP-6")]


def test_gap7_pending_never_expires(working_db):
    """There is no hold state, expiry time or TTL: a PENDING request from days ago still blocks
    the slot exactly like a confirmed booking."""
    cols = {r["name"] for r in working_db.execute("PRAGMA table_info(appointments)")}
    assert not {c for c in cols if "expir" in c or "hold" in c or "ttl" in c}
    (schema,) = working_db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'appointments'"
    ).fetchone()
    assert "HELD" not in schema and "EXPIRED" not in schema

    book(
        working_db,
        "GAP-7",
        "SHP1012",
        "SLOT-JAI-006",
        status="PENDING_CONFIRMATION",
        booked_at="2026-08-01T09:00:00+05:30",
    )
    with pytest.raises(sqlite3.IntegrityError, match="appointments.slot_id"):
        book(working_db, "GAP-7B", "SHP1016", "SLOT-JAI-006")


def test_gap_tests_never_touch_the_seed(working_db):
    """The fixture is a copy: the seed still has its 20 appointments after the writes above."""
    from setuhaul.config import Settings

    seed = Settings.from_env().seed_db
    conn = sqlite3.connect(f"{seed.resolve().as_uri()}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 20
    finally:
        conn.close()
