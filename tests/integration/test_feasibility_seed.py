"""Feasibility on the seed: ladder L3 and oracle tests against audit queries A10, A13, A15, A17.

Each oracle runs the audit query and checks that the domain flags the same rows."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from setuhaul import repo
from setuhaul.clock import EVENING_TS, SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import Confidence, EtaEstimate, EtaSource, Reason, Verdict
from setuhaul.domain.eta import estimate_eta
from setuhaul.domain.feasibility import evaluate_options

pytestmark = pytest.mark.integration

AUDIT = Path(__file__).resolve().parents[2] / "audit"
S = Settings.from_env({})
IST = SNAPSHOT_TS.tzinfo
EARLY = datetime(2026, 8, 4, 7, 0, tzinfo=IST)  # before every slot: time-independent checks
JAI = "FAC-JAI-01"


def audit_ids(conn: sqlite3.Connection, name: str) -> set[str]:
    sql = next(AUDIT.glob(f"{name}_*.sql")).read_text()
    return {r[0] for r in conn.execute(sql)}


def fixed_eta(shipment_id: str, latest: datetime) -> EtaEstimate:
    return EtaEstimate(
        shipment_id=shipment_id,
        earliest=latest,
        latest=latest,
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis="oracle",
    )


def options_now(conn, shipment_id, now=SNAPSHOT_TS):
    ctx = repo.load_shipment_context(conn, shipment_id)
    eta = estimate_eta(ctx, None, repo.latest_eta_update(conn, shipment_id), now, S)
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, now)
    return evaluate_options(ctx, eta, snap, now, S), snap


def own_slot_option(conn, appointment_id):
    """The shipment re-evaluated on its own booked slot, arriving on time, before the day starts."""
    shipment_id, slot_id = conn.execute(
        "SELECT shipment_id, slot_id FROM appointments WHERE appointment_id = ?",
        (appointment_id,),
    ).fetchone()
    ctx = repo.load_shipment_context(conn, shipment_id)
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, EARLY)
    slot = next(s for s in snap.slots if s.slot_id == slot_id)
    eta = fixed_eta(shipment_id, slot.start - timedelta(minutes=S.gate_to_dock_min))
    return next(o for o in evaluate_options(ctx, eta, snap, EARLY, S) if o.slot_ids[0] == slot_id)


LIVE_APPOINTMENTS_SQL = (
    "SELECT appointment_id FROM appointments "
    "WHERE appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS')"
)


# ---------------------------------------------------------------- ladder L3


def test_l3_shp1010_reefer_only_d5(working_db):
    opts, _ = options_now(working_db, "SHP1010")
    feasible = [o for o in opts if o.verdict is Verdict.FEASIBLE]
    assert feasible and {o.dock_code for o in feasible} == {"D5"}
    # Its own booking D5 11:00 (APT1010) stays usable. No eta_updates row: plan ETA 10:55 is
    # MEDIUM (+15) -> late end 11:10, + 10 gate-to-dock -> unloading 11:20, inside the grace.
    own = next(o for o in opts if o.slot_ids[0] == "SLOT-JAI-060")
    assert own.verdict is Verdict.FEASIBLE and own.unload_start.strftime("%H:%M") == "11:20"
    d1 = next(o for o in opts if o.slot_ids[0] == "SLOT-JAI-006")
    assert Reason.REEFER_REQUIRED in d1.reasons


def test_l3_shp1015_evening_reefer_has_no_slot(working_db):
    # L6 base: ETA 18:30 (ETA010), D5 18:00-22:00 under maintenance (DEVT002) -> nothing feasible
    # and nothing to approve, so the case must escalate.
    opts, _ = options_now(working_db, "SHP1015", EVENING_TS)
    assert [o for o in opts if o.verdict is not Verdict.INFEASIBLE] == []
    d5_19 = next(o for o in opts if o.slot_ids[0] == "SLOT-JAI-068")
    assert {Reason.SLOT_BLOCKED, Reason.DOCK_UNAVAILABLE} <= set(d5_19.reasons)


def test_l3_shp1016_heavy_only_d6(working_db):
    opts, _ = options_now(working_db, "SHP1016")
    feasible = [o for o in opts if o.verdict is Verdict.FEASIBLE]
    assert {o.dock_code for o in feasible} == {"D6"}
    first = feasible[0]
    assert first.slot_ids == ("SLOT-JAI-074",)  # D6 12:30-14:00; 11:00 is SHP1011's
    taken = next(o for o in opts if o.slot_ids[0] == "SLOT-JAI-073")
    assert Reason.SLOT_TAKEN in taken.reasons
    d4 = next(o for o in opts if o.slot_ids[0] == "SLOT-JAI-048")
    assert {Reason.DOCK_TYPE_MISMATCH, Reason.OVERWEIGHT} <= set(d4.reasons)


def test_l3_rule005_late_evening_needs_approval(working_db):
    # SHP1017 arriving 20:55: the 21:00 slots would start 21:05 -> a person must approve.
    ctx = repo.load_shipment_context(working_db, "SHP1017")
    snap = repo.load_facility_snapshot(working_db, JAI, SNAPSHOT_TS)
    eta = fixed_eta("SHP1017", datetime(2026, 8, 4, 20, 55, tzinfo=IST))
    opts = evaluate_options(ctx, eta, snap, SNAPSHOT_TS, S)
    late = [o for o in opts if o.slot_start.hour == 21 and o.dock_code in {"D1", "D2", "D3", "D4"}]
    assert late and all(o.verdict is Verdict.NEEDS_APPROVAL for o in late)
    assert all(o.reasons == (Reason.STARTS_AFTER_LAST_START,) for o in late)


# ---------------------------------------------------------------- audit oracles


def test_oracle_a10_open_slot_in_dock_outage(working_db):
    # A standard light truck, on time, early in the day: OPEN slots flagged DOCK_UNAVAILABLE.
    ctx = repo.load_shipment_context(working_db, "SHP1003")
    snap = repo.load_facility_snapshot(working_db, JAI, EARLY)
    open_ids = {s.slot_id for s in snap.slots if s.slot_status == "OPEN"}
    flagged = set()
    for slot in snap.slots:
        if slot.slot_id not in open_ids:
            continue
        eta = fixed_eta("SHP1003", slot.start - timedelta(minutes=S.gate_to_dock_min))
        o = next(
            x for x in evaluate_options(ctx, eta, snap, EARLY, S) if x.slot_ids[0] == slot.slot_id
        )
        if Reason.DOCK_UNAVAILABLE in o.reasons:
            flagged.add(slot.slot_id)
    assert flagged == audit_ids(working_db, "A10") == {"SLOT-JAI-030"}


def test_oracle_a13_unload_longer_than_slot(working_db):
    ids = [r[0] for r in working_db.execute(LIVE_APPOINTMENTS_SQL)]
    flagged = {
        a
        for a in ids
        if len(own_slot_option(working_db, a).slot_ids) > 1
        or Reason.NEXT_SLOT_UNAVAILABLE in own_slot_option(working_db, a).reasons
    }
    assert flagged == audit_ids(working_db, "A13") == {"APT1002", "APT1005", "APT1009", "APT1014A"}


def test_oracle_a15_load_heavier_than_dock(working_db):
    ids = [r[0] for r in working_db.execute(LIVE_APPOINTMENTS_SQL)]
    flagged = {a for a in ids if Reason.OVERWEIGHT in own_slot_option(working_db, a).reasons}
    assert flagged == audit_ids(working_db, "A15") == {"APT1005", "APT1014A"}


def test_oracle_a17_starts_after_21(working_db):
    """A dock-appropriate truck arriving one minute late into each OPEN slot (inside the no-show
    grace). The domain flags exactly the 21:00 slots. A17 also lists D6 20:00-21:30
    (SLOT-JAI-079) because part of it lies after 21:00; the precise rule shows a 90-min heavy
    unload starting by the 20:30 no-show limit finishes by 22:00, so it needs no approval."""
    snap = repo.load_facility_snapshot(working_db, JAI, EARLY)
    trucks = {"STANDARD": "SHP1003", "REEFER": "SHP1010", "HEAVY": "SHP1011"}
    docks = {d.dock_id: d for d in snap.docks}
    flagged = set()
    for slot in snap.slots:
        if slot.slot_status != "OPEN":
            continue
        sid = trucks[docks[slot.dock_id].dock_type]
        ctx = repo.load_shipment_context(working_db, sid)
        eta = fixed_eta(sid, slot.start + timedelta(minutes=1 - S.gate_to_dock_min))
        o = next(
            x for x in evaluate_options(ctx, eta, snap, EARLY, S) if x.slot_ids[0] == slot.slot_id
        )
        if Reason.STARTS_AFTER_LAST_START in o.reasons:
            flagged.add(slot.slot_id)
    assert flagged == audit_ids(working_db, "A17") - {"SLOT-JAI-079"}
    assert flagged == {"SLOT-JAI-014", "SLOT-JAI-028", "SLOT-JAI-042", "SLOT-JAI-056"}
