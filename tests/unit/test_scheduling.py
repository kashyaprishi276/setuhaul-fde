"""Facility scheduler on a hand-built one-dock facility (decision 8, pure, no DB).

Grid: dock D1 (standard, 20 t), 1-hour slots 08:00-22:00. Now 10:15, gate-to-dock 10 min,
turnover 0, no-show grace 15 min. The seed-based checks (SHP1002 fixed, L7, L4, Jaipur at 10:15)
are in tests/integration/test_scheduling_seed.py.
"""

from __future__ import annotations

import random
from datetime import datetime

import pytest

from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import (
    AppointmentView,
    Confidence,
    DockView,
    EtaEstimate,
    EtaSource,
    FacilitySnapshot,
    ShipmentContext,
    SlotView,
    Verdict,
)
from setuhaul.scheduling import (
    W_CHANGED,
    W_MISSED,
    W_UNASSIGNED,
    W_WAITING,
    plan,
    propose_sequence,
    recommendation,
)

pytestmark = pytest.mark.unit

IST = SNAPSHOT_TS.tzinfo
S = Settings.from_env({})  # gate-to-dock 10, turnover 0
NOW = SNAPSHOT_TS  # 10:15


def at(hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 8, 4, h, m, tzinfo=IST)


D1 = DockView(
    dock_id="DK1",
    dock_code="D1",
    dock_type="STANDARD",
    supports_refrigerated=False,
    max_vehicle_weight_kg=20000,
    dock_status="ACTIVE",
)


def snap(claims: dict[str, str] | None = None) -> FacilitySnapshot:
    claims = claims or {}
    slots = tuple(
        SlotView(
            slot_id=f"D1-{h:02d}",
            dock_id="DK1",
            start=at(f"{h}:00"),
            end=at(f"{h + 1}:00"),
            slot_status="OPEN",
            claimed_by_shipment=claims.get(f"D1-{h:02d}"),
        )
        for h in range(8, 22)
    )
    return FacilitySnapshot(
        facility_id="FAC-T",
        as_of=NOW,
        open_time="06:00",
        close_time="22:00",
        checkin_grace_min=15,
        last_new_start="21:00",
        no_show_grace_min=15,
        docks=(D1,),
        slots=slots,
        outages=(),
    )


def appt(slot_hour: int) -> AppointmentView:
    return AppointmentView(
        appointment_id=f"APT-{slot_hour}",
        slot_id=f"D1-{slot_hour:02d}",
        dock_id="DK1",
        dock_code="D1",
        slot_start=at(f"{slot_hour}:00"),
        slot_end=at(f"{slot_hour + 1}:00"),
        status="CONFIRMED",
    )


def truck(
    sid: str,
    *,
    eta_latest: str,
    unload: int = 45,
    promise: int | None = None,
    original_eta: str = "09:00",
    prio: str = "NORMAL",
    status: str = "IN_TRANSIT",
    reefer: bool = False,
    gate_in: str | None = None,
) -> tuple[ShipmentContext, EtaEstimate]:
    ctx = ShipmentContext(
        shipment_id=sid,
        driver_id="DRV",
        vehicle_id="VEH",
        facility_id="FAC-T",
        facility_name="Test",
        required_dock_type="REEFER" if reefer else "STANDARD",
        temperature_control_required=reefer,
        load_weight_kg=8000,
        expected_unload_min=unload,
        priority_code=prio,  # type: ignore[arg-type]
        product_category="FMCG",
        current_status=status,
        original_eta=at(original_eta),
        latest_eta=None,
        gate_in_ts=at(gate_in) if gate_in else None,
        current_appointment=appt(promise) if promise is not None else None,
    )
    est = EtaEstimate(
        shipment_id=sid,
        earliest=at(eta_latest),
        latest=at(eta_latest),
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis="test",
    )
    return ctx, est


def by_sid(proposal):
    return {o.shipment_id: o for o in proposal.assignments}


# ---------------------------------------------------------------- the model: r, p, d


def test_release_processing_and_due_follow_the_spec():
    trucks = [
        truck("T1", eta_latest="10:40", promise=11),  # r = 10:50, d = 11:00 + 15
        truck("T2", eta_latest="10:50", original_eta="10:30", unload=60),  # no promise
        truck("T3", eta_latest="09:00", gate_in="08:20", promise=12),  # gated in long ago
    ]
    jobs = {j.shipment_id: j for j in plan(snap(), trucks, NOW, S, "FCFS").jobs}
    assert (jobs["T1"].release, jobs["T1"].due, jobs["T1"].processing_min) == (
        at("10:50"),
        at("11:15"),
        45,
    )
    # No appointment: due = original_eta + gate-to-dock.
    assert (jobs["T2"].release, jobs["T2"].due, jobs["T2"].processing_min) == (
        at("11:00"),
        at("10:40"),
        60,
    )
    # Checked in: gate-in + gate-to-dock, never before now.
    assert jobs["T3"].release == NOW


# ---------------------------------------------------------------- score arithmetic by hand


def three_trucks():
    """T1 promised D1 11:00 and on time; T2 has no slot; T3 promised D1 12:00 but now arrives
    13:20. An outside truck (SHPX) holds D1 14:00."""
    claims = {"D1-11": "T1", "D1-12": "T3", "D1-14": "SHPX"}
    trucks = [
        truck("T1", eta_latest="10:40", promise=11),
        truck("T2", eta_latest="10:50", original_eta="10:30", unload=60),
        truck("T3", eta_latest="13:20", promise=12),
    ]
    return snap(claims), trucks


@pytest.mark.parametrize("rule", ["FCFS", "SCORED_DISPATCH"])
def test_score_arithmetic_on_three_trucks_by_hand(rule):
    s, trucks = three_trucks()
    p = propose_sequence(s, trucks, NOW, S, rule)
    got = {sid: o.slot_ids[0] for sid, o in by_sid(p).items()}
    # T1 keeps 11:00; T2 takes 12:00, freed because T3 can no longer use it; T3 cannot make
    # 12:00 or 13:00 (13:30 is past each slot's 15-min grace), 14:00 is SHPX's, so 15:00.
    assert got == {"T1": "D1-11", "T2": "D1-12", "T3": "D1-15"}
    # waiting: T1 11:00-10:50 = 10, T2 12:00-11:00 = 60, T3 15:00-13:30 = 90  -> 160
    # missed:  T2 (12:00 > due 10:40), T3 (15:00 > due 12:15)                  -> 2
    # changed: T3 (promised D1 12:00, assigned D1 15:00)                        -> 1
    # total = 160 + 60*2 + 30*1 + 240*0 = 310
    assert p.score == {
        "waiting_min": 160.0,
        "missed_appointments": 2.0,
        "changed_promises": 1.0,
        "unassigned": 0.0,
        "total": 310.0,
    }
    assert p.unassigned == ()
    assert p.rule == rule and p.facility_id == "FAC-T" and p.as_of == NOW


def test_weights_are_the_documented_assumption():
    assert (W_WAITING, W_MISSED, W_CHANGED, W_UNASSIGNED) == (1, 60, 30, 240)


def test_scored_dispatch_keeps_a_feasible_promise_that_fcfs_gives_away():
    """A (no slot, arrives first) and B (promised D1 11:00, still on time)."""
    s = snap({"D1-11": "B"})
    trucks = [
        truck("A", eta_latest="10:30", original_eta="10:20", prio="LOW"),
        truck("B", eta_latest="10:45", promise=11),
    ]
    fcfs = propose_sequence(s, trucks, NOW, S, "FCFS")
    scored = propose_sequence(s, trucks, NOW, S, "SCORED_DISPATCH")
    assert {k: v.slot_ids[0] for k, v in by_sid(fcfs).items()} == {"A": "D1-11", "B": "D1-12"}
    assert {k: v.slot_ids[0] for k, v in by_sid(scored).items()} == {"A": "D1-12", "B": "D1-11"}
    # FCFS: wait 20 + 65, both miss, B's promise changed -> 85 + 120 + 30
    assert fcfs.score["total"] == 235.0
    # Scored: wait 80 + 5, only A misses, no promise changed -> 85 + 60
    assert scored.score["total"] == 145.0


# ---------------------------------------------------------------- safety properties


@pytest.mark.parametrize("rule", ["FCFS", "SCORED_DISPATCH"])
def test_no_shared_slots_and_no_outside_claims(rule):
    s, trucks = three_trucks()
    trucks += [truck(f"X{i}", eta_latest="10:30") for i in range(6)]
    p = propose_sequence(s, trucks, NOW, S, rule)
    used = [sid for o in p.assignments for sid in o.slot_ids]
    assert len(used) == len(set(used))
    assert "D1-14" not in used  # SHPX's claim is outside the set and stays
    assert all(o.verdict is Verdict.FEASIBLE for o in p.assignments)


def test_fixed_truck_keeps_its_claims_and_is_never_moved():
    """Like SHP1002: IN_DOCK, unloading on D1 10:00 and overrunning into 11:00."""
    s = snap({"D1-10": "F", "D1-11": "F"})
    trucks = [
        truck("F", eta_latest="08:00", gate_in="07:58", promise=10, status="IN_DOCK", unload=70),
        truck("J", eta_latest="10:40"),
    ]
    for rule in ("FCFS", "SCORED_DISPATCH"):
        result = plan(s, trucks, NOW, S, rule)
        assert result.fixed == ("F",)
        assert "F" not in by_sid(result.proposal) and "F" not in result.proposal.unassigned
        assert by_sid(result.proposal)["J"].slot_ids == ("D1-12",)


def test_completed_and_cancelled_trucks_are_not_planned():
    trucks = [
        truck("C1", eta_latest="10:30", status="COMPLETED"),
        truck("C2", eta_latest="10:30", status="CANCELLED"),
        truck("J", eta_latest="10:40"),
    ]
    p = propose_sequence(snap(), trucks, NOW, S, "FCFS")
    assert [o.shipment_id for o in p.assignments] == ["J"]


def test_unassigned_trucks_are_listed_with_their_approval_options():
    trucks = [
        truck("R", eta_latest="10:30", reefer=True),  # no reefer dock here
        truck("L", eta_latest="21:00"),  # 21:10 start: after the 21:00 last new start
    ]
    result = plan(snap(), trucks, NOW, S, "SCORED_DISPATCH")
    assert result.proposal.unassigned == ("L", "R")
    assert result.proposal.score["unassigned"] == 2.0
    assert result.proposal.score["total"] == 480.0
    assert [o.slot_ids[0] for o in result.needs_approval["L"]] == ["D1-21"]
    assert result.needs_approval["R"] == ()


def test_output_is_deterministic_whatever_the_input_order():
    s, trucks = three_trucks()
    trucks += [truck(f"X{i}", eta_latest="11:30", prio="HIGH") for i in range(4)]
    first = propose_sequence(s, trucks, NOW, S, "SCORED_DISPATCH")
    for seed in range(5):
        shuffled = list(trucks)
        random.Random(seed).shuffle(shuffled)
        assert propose_sequence(s, shuffled, NOW, S, "SCORED_DISPATCH") == first


def test_unknown_rule_is_rejected():
    with pytest.raises(ValueError):
        propose_sequence(snap(), [], NOW, S, "RANDOM")


def test_recommendation_wording_for_the_handoff():
    s, trucks = three_trucks()
    p = propose_sequence(s, trucks, NOW, S, "SCORED_DISPATCH")
    assert recommendation(p, "T2") == (
        "Facility scheduler (SCORED_DISPATCH, a proposal only, nothing booked): T2 could take "
        "D1 12:00 if the planner re-sequences all 3 trucks (that plan changes 1 promised slots "
        "and leaves 0 trucks unassigned)."
    )
    assert recommendation(p, "T9").startswith(
        "Facility scheduler (SCORED_DISPATCH, a proposal only, nothing booked): no slot today "
        "for T9 even after re-sequencing all 3 trucks"
    )
