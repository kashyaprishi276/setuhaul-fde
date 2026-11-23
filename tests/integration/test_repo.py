"""repo.py turns seed rows into contract models, with no decisions (seed IDs cited)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from setuhaul import repo
from setuhaul.clock import SNAPSHOT_TS
from setuhaul.contracts import Confidence

pytestmark = pytest.mark.integration

IST = SNAPSHOT_TS.tzinfo


def at(hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 8, 4, h, m, tzinfo=IST)


def test_unknown_shipment_is_none(working_db):
    assert repo.load_shipment_context(working_db, "SHP9999") is None


def test_shipment_context_shp1014(working_db):
    ctx = repo.load_shipment_context(working_db, "SHP1014")
    assert ctx is not None
    assert ctx.driver_id == "DRV014"
    assert ctx.facility_id == "FAC-JAI-01"
    assert ctx.facility_name.startswith("SetuHaul Jaipur")
    assert ctx.load_weight_kg == 21000
    assert ctx.expected_unload_min == 75
    assert ctx.priority_code == "CRITICAL"
    assert ctx.original_eta == at("10:15")
    assert ctx.latest_eta == at("11:25")
    assert ctx.gate_in_ts is None
    appt = ctx.current_appointment
    assert appt is not None
    assert (appt.appointment_id, appt.slot_id, appt.dock_code) == ("APT1014A", "SLOT-JAI-004", "D1")
    assert appt.slot_start == at("11:00") and appt.slot_end == at("12:00")
    assert appt.status == "PENDING_CONFIRMATION"
    assert appt.slot_start.utcoffset() == timedelta(hours=5, minutes=30)


def test_reefer_flag_and_gate_in(working_db):
    ctx = repo.load_shipment_context(working_db, "SHP1015")
    assert ctx.required_dock_type == "REEFER" and ctx.temperature_control_required
    waiting = repo.load_shipment_context(working_db, "SHP1005")
    assert waiting.gate_in_ts == at("09:05")  # CHK1005, in the yard


def test_cancelled_appointment_is_not_current(working_db):
    # SHP1012's APT1012A was cancelled: no live current appointment.
    assert repo.load_shipment_context(working_db, "SHP1012").current_appointment is None


def test_live_shipments_for_driver_with_two(working_db):
    # A18: DRV001 has SHP1001 (COMPLETED) and SHP1017 (live); DRV007 has SHP1007 and SHP1016.
    assert [s.shipment_id for s in repo.live_shipments_for_driver(working_db, "DRV001")] == [
        "SHP1017"
    ]
    assert [s.shipment_id for s in repo.live_shipments_for_driver(working_db, "DRV007")] == [
        "SHP1007",
        "SHP1016",
    ]
    assert repo.live_shipments_for_driver(working_db, "DRV999") == []


def test_latest_eta_update_is_newest_row(working_db):
    # SHP1006 has ETA005 (10:50 MEDIUM, 08:50) and ETA006 (11:20 HIGH, 09:35).
    upd = repo.latest_eta_update(working_db, "SHP1006")
    assert upd.eta_update_id == "ETA006"
    assert upd.declared_eta == at("11:20") and upd.confidence is Confidence.HIGH
    assert repo.latest_eta_update(working_db, "SHP1013").confidence is Confidence.LOW
    assert repo.latest_eta_update(working_db, "SHP1007") is None


def test_facility_snapshot_jaipur(working_db):
    snap = repo.load_facility_snapshot(working_db, "FAC-JAI-01", SNAPSHOT_TS)
    assert snap.as_of == SNAPSHOT_TS
    assert (snap.open_time, snap.close_time) == ("06:00", "22:00")
    assert snap.last_new_start == "21:00"  # RULE005
    assert snap.no_show_grace_min == 30  # RULE002
    assert [d.dock_code for d in snap.docks] == ["D1", "D2", "D3", "D4", "D5", "D6"]
    assert len(snap.slots) == 79
    by_id = {s.slot_id: s for s in snap.slots}
    assert by_id["SLOT-JAI-004"].claimed_by_shipment == "SHP1014"  # backfilled claim
    assert by_id["SLOT-JAI-017"].claimed_by_shipment is None  # APT1008 cancelled
    assert by_id["SLOT-JAI-031"].slot_status == "BLOCKED"
    assert by_id["SLOT-JAI-073"].end - by_id["SLOT-JAI-073"].start == timedelta(minutes=90)
    starts = [(s.dock_id, s.start) for s in snap.slots]
    assert starts == sorted(starts)


def test_outages_exclude_capacity_reduction(working_db):
    # D10: DEVT003 (CAPACITY_REDUCTION on D2) does not block; DEVT001 and DEVT002 do.
    snap = repo.load_facility_snapshot(working_db, "FAC-JAI-01", SNAPSHOT_TS)
    kinds = {(o.dock_id, o.kind) for o in snap.outages}
    assert kinds == {("DOCK-JAI-D3", "BREAKDOWN"), ("DOCK-JAI-D5", "MAINTENANCE")}
    d3 = next(o for o in snap.outages if o.dock_id == "DOCK-JAI-D3")
    assert (d3.start, d3.end) == (at("09:15"), at("13:00"))


def test_gurugram_snapshot_rules(working_db):
    snap = repo.load_facility_snapshot(working_db, "FAC-GGN-01", SNAPSHOT_TS)
    assert snap.last_new_start is None  # no RULE005 at Gurugram
    assert snap.no_show_grace_min == 20  # RULE006
    assert len(snap.slots) == 27


def test_snapshot_reflects_new_claims(working_db):
    working_db.execute(
        "UPDATE slot_claims SET claim_status = 'ENDED' WHERE slot_id = 'SLOT-JAI-004'"
    )
    snap = repo.load_facility_snapshot(working_db, "FAC-JAI-01", SNAPSHOT_TS)
    assert next(s for s in snap.slots if s.slot_id == "SLOT-JAI-004").claimed_by_shipment is None
