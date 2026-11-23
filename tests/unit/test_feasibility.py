"""Feasibility on a hand-built facility: every Reason, the timing rule, I5 spans (pure, no DB)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import (
    Confidence,
    DockView,
    EtaEstimate,
    EtaSource,
    FacilitySnapshot,
    OutageView,
    Reason,
    ShipmentContext,
    SlotView,
    Verdict,
)
from setuhaul.domain.feasibility import evaluate_options

pytestmark = pytest.mark.unit

IST = SNAPSHOT_TS.tzinfo
S = Settings.from_env({})  # gate-to-dock 10, turnover 0


def at(hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 8, 4, h, m, tzinfo=IST)


DOCKS = (
    DockView(
        dock_id="S1",
        dock_code="D1",
        dock_type="STANDARD",
        supports_refrigerated=False,
        max_vehicle_weight_kg=20000,
        dock_status="ACTIVE",
    ),
    DockView(
        dock_id="S2",
        dock_code="D2",
        dock_type="STANDARD",
        supports_refrigerated=False,
        max_vehicle_weight_kg=25000,
        dock_status="ACTIVE",
    ),
    DockView(
        dock_id="R1",
        dock_code="D5",
        dock_type="REEFER",
        supports_refrigerated=True,
        max_vehicle_weight_kg=22000,
        dock_status="ACTIVE",
    ),
    DockView(
        dock_id="H1",
        dock_code="D6",
        dock_type="HEAVY",
        supports_refrigerated=False,
        max_vehicle_weight_kg=35000,
        dock_status="ACTIVE",
    ),
)


def _grid() -> tuple[SlotView, ...]:
    slots = []
    for dock in ("S1", "S2", "R1"):
        for h in range(8, 22):
            slots.append(
                SlotView(
                    slot_id=f"{dock}-{h:02d}",
                    dock_id=dock,
                    start=at(f"{h}:00"),
                    end=at(f"{h + 1}:00"),
                    slot_status="OPEN",
                    claimed_by_shipment=None,
                )
            )
    t = at("08:00")
    while t < at("20:01"):
        slots.append(
            SlotView(
                slot_id=f"H1-{t:%H%M}",
                dock_id="H1",
                start=t,
                end=t + timedelta(minutes=90),
                slot_status="OPEN",
                claimed_by_shipment=None,
            )
        )
        t += timedelta(minutes=90)
    return tuple(sorted(slots, key=lambda s: (s.dock_id, s.start)))


SNAP = FacilitySnapshot(
    facility_id="FAC-T",
    as_of=SNAPSHOT_TS,
    open_time="06:00",
    close_time="22:00",
    checkin_grace_min=30,
    last_new_start="21:00",
    no_show_grace_min=30,
    docks=DOCKS,
    slots=_grid(),
    outages=(),
)


def snap(claims: dict[str, str] | None = None, blocked=(), outages=(), **kw) -> FacilitySnapshot:
    claims = claims or {}
    slots = tuple(
        s.model_copy(
            update={
                "claimed_by_shipment": claims.get(s.slot_id),
                "slot_status": "BLOCKED" if s.slot_id in blocked else "OPEN",
            }
        )
        for s in SNAP.slots
    )
    return SNAP.model_copy(update={"slots": slots, "outages": tuple(outages), **kw})


def truck(
    sid="SHP1006", kg=7800, unload=45, dock_type="STANDARD", reefer=False, facility="FAC-T"
) -> ShipmentContext:
    return ShipmentContext(
        shipment_id=sid,
        driver_id="DRV",
        vehicle_id="VEH",
        facility_id=facility,
        facility_name="Test",
        required_dock_type=dock_type,
        temperature_control_required=reefer,
        load_weight_kg=kg,
        expected_unload_min=unload,
        priority_code="NORMAL",
        product_category="FMCG",
        current_status="IN_TRANSIT",
        original_eta=at("09:00"),
        latest_eta=None,
        gate_in_ts=None,
        current_appointment=None,
    )


def eta(latest: str, sid="SHP1006") -> EtaEstimate:
    return EtaEstimate(
        shipment_id=sid,
        earliest=at(latest),
        latest=at(latest),
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis="test",
    )


def opt(options, slot_id):
    return next(o for o in options if o.slot_ids[0] == slot_id)


def run(ctx, latest="07:00", now="07:00", snapshot=None, settings=S, latest_finish=None):
    return evaluate_options(
        ctx, eta(latest, ctx.shipment_id), snapshot or SNAP, at(now), settings, latest_finish
    )


# ---------------------------------------------------------------- timing rule and report-by


def test_on_time_truck_starts_at_slot_and_reports_10_min_before():
    o = opt(run(truck(), latest="11:20", now="10:15"), "S1-12")  # SHP1006 ETA 11:20 -> D1 12:00
    assert o.verdict is Verdict.FEASIBLE and o.reasons == ()
    assert (o.unload_start, o.unload_end, o.report_by) == (at("12:00"), at("12:45"), at("11:50"))
    assert o.option_id == "SHP1006:S1-12" and o.slot_ids == ("S1-12",)


def test_late_truck_within_grace_starts_at_arrival_plus_gate_to_dock():
    o = opt(run(truck(), latest="12:05", now="10:15"), "S1-12")
    assert o.verdict is Verdict.FEASIBLE
    assert (o.unload_start, o.report_by) == (at("12:15"), at("12:05"))


def test_never_starts_before_now():
    o = opt(run(truck(), latest="07:00", now="10:20"), "S1-10")
    assert o.unload_start == at("10:20")


def test_options_sorted_by_unload_start():
    starts = [o.unload_start for o in run(truck())]
    assert starts == sorted(starts)


# ---------------------------------------------------------------- I5 multi-slot spans


def test_75_min_unload_claims_two_consecutive_slots():
    o = opt(run(truck("SHP1009", kg=20000, unload=75)), "S1-12")  # A13: SHP1009
    assert o.verdict is Verdict.FEASIBLE
    assert o.slot_ids == ("S1-12", "S1-13") and o.unload_end == at("13:15")


def test_turnover_setting_extends_the_span():
    s10 = Settings.from_env({"SETUHAUL_DOCK_TURNOVER_MIN": "10"})
    o = opt(run(truck(unload=60), settings=s10), "S1-12")
    assert o.slot_ids == ("S1-12", "S1-13") and o.unload_end == at("13:10")
    heavy = opt(
        run(truck("SHP1016", kg=31000, unload=90, dock_type="HEAVY"), settings=s10), "H1-0800"
    )
    assert heavy.slot_ids == ("H1-0800", "H1-0930")  # D4: +10 makes every heavy unload overrun


def test_next_slot_taken_is_reported():
    o = opt(
        run(truck("SHP1009", kg=20000, unload=75), snapshot=snap({"S1-13": "SHP1017"})), "S1-12"
    )
    assert o.verdict is Verdict.INFEASIBLE and Reason.NEXT_SLOT_UNAVAILABLE in o.reasons


def test_next_slot_blocked_is_reported():
    o = opt(run(truck("SHP1009", kg=20000, unload=75), snapshot=snap(blocked={"S1-13"})), "S1-12")
    assert Reason.NEXT_SLOT_UNAVAILABLE in o.reasons


def test_own_claims_count_as_free():
    o = opt(run(truck(), snapshot=snap({"S1-12": "SHP1006"})), "S1-12")
    assert o.verdict is Verdict.FEASIBLE


# ---------------------------------------------------------------- one test per Reason


def test_wrong_facility():
    o = run(truck(facility="FAC-JAI-01"))[0]
    assert Reason.WRONG_FACILITY in o.reasons and o.verdict is Verdict.INFEASIBLE


def test_heavy_load_needs_heavy_dock():
    o = opt(run(truck("SHP1016", kg=31000, unload=90, dock_type="HEAVY")), "S2-12")
    assert Reason.DOCK_TYPE_MISMATCH in o.reasons


def test_reefer_load_needs_refrigerated_dock():
    o = opt(run(truck("SHP1010", kg=16000, unload=55, dock_type="REEFER", reefer=True)), "S1-12")
    assert Reason.REEFER_REQUIRED in o.reasons
    d5 = opt(run(truck("SHP1010", kg=16000, unload=55, dock_type="REEFER", reefer=True)), "R1-12")
    assert d5.verdict is Verdict.FEASIBLE and not d5.scarce


def test_overweight_from_dock_attributes_not_rules():
    # A15/A16: SHP1014 21,000 kg on a 20,000 kg standard dock.
    o = opt(run(truck("SHP1014", kg=21000, unload=75)), "S1-12")
    assert Reason.OVERWEIGHT in o.reasons
    assert opt(run(truck("SHP1014", kg=21000, unload=75)), "S2-12").verdict is Verdict.FEASIBLE


def test_outage_overlapping_the_unload_window():
    # A10: a breakdown from 09:15 makes a 09:00 unload impossible.
    o = opt(
        run(
            truck(),
            snapshot=snap(
                outages=[
                    OutageView(dock_id="S1", start=at("09:15"), end=at("13:00"), kind="BREAKDOWN")
                ]
            ),
        ),
        "S1-09",
    )
    assert Reason.DOCK_UNAVAILABLE in o.reasons
    after = opt(
        run(
            truck(),
            snapshot=snap(
                outages=[
                    OutageView(dock_id="S1", start=at("09:15"), end=at("13:00"), kind="BREAKDOWN")
                ]
            ),
        ),
        "S1-13",
    )
    assert after.verdict is Verdict.FEASIBLE


def test_open_ended_outage_blocks_everything_after():
    s = snap(outages=[OutageView(dock_id="S1", start=at("15:00"), end=None, kind="MANUAL_BLOCK")])
    assert Reason.DOCK_UNAVAILABLE in opt(run(truck(), snapshot=s), "S1-20").reasons


def test_dock_not_active():
    docks = tuple(
        d.model_copy(update={"dock_status": "MAINTENANCE"}) if d.dock_id == "S1" else d
        for d in DOCKS
    )
    o = opt(run(truck(), snapshot=snap(docks=docks)), "S1-12")
    assert Reason.DOCK_UNAVAILABLE in o.reasons


def test_blocked_slot():
    assert (
        Reason.SLOT_BLOCKED in opt(run(truck(), snapshot=snap(blocked={"S1-12"})), "S1-12").reasons
    )


def test_slot_taken_by_another_shipment():
    o = opt(run(truck(), snapshot=snap({"S1-12": "SHP1017"})), "S1-12")
    assert Reason.SLOT_TAKEN in o.reasons and o.verdict is Verdict.INFEASIBLE


def test_slot_already_started_beyond_grace():
    # SHP1013 late end 11:30 cannot use a 10:00 slot (no-show grace 30 min, RULE002).
    o = opt(run(truck("SHP1013", kg=14000, unload=60), latest="11:30", now="10:15"), "S1-10")
    assert Reason.SLOT_ALREADY_STARTED in o.reasons


def test_outside_opening_hours():
    o = opt(run(truck(), snapshot=snap(open_time="09:00")), "S1-08")
    assert Reason.OUTSIDE_OPENING_HOURS in o.reasons and o.verdict is Verdict.INFEASIBLE


def test_start_after_21_needs_approval():
    # RULE005, I6: arriving 20:55 into the 21:00 slot -> unloading starts 21:05.
    o = opt(run(truck("SHP1017", kg=11500, unload=50), latest="20:55", now="10:15"), "S1-21")
    assert o.verdict is Verdict.NEEDS_APPROVAL
    assert o.reasons == (Reason.STARTS_AFTER_LAST_START,)


def test_start_exactly_at_21_is_not_after():
    o = opt(run(truck("SHP1017", kg=11500, unload=50), latest="20:00", now="10:15"), "S1-21")
    assert o.verdict is Verdict.FEASIBLE


def test_finish_after_close_needs_approval():
    o = opt(run(truck("SHP1009", kg=20000, unload=75), latest="20:00", now="10:15"), "S1-21")
    assert o.verdict is Verdict.NEEDS_APPROVAL
    assert o.reasons == (Reason.FINISHES_AFTER_CLOSE,)


def test_no_last_start_rule_at_facility_means_no_approval():
    s = snap(last_new_start=None)
    o = opt(
        run(truck("SHP1017", kg=11500, unload=50), latest="20:55", now="10:15", snapshot=s), "S1-21"
    )
    assert o.verdict is Verdict.FEASIBLE


def test_after_driver_deadline():
    # SHP1012 must leave by 13:30 (THR: "before 1:30 for another pickup").
    o = opt(
        run(
            truck("SHP1012", kg=8000, unload=45),
            latest="11:10",
            now="10:15",
            latest_finish=at("13:30"),
        ),
        "S1-13",
    )
    assert Reason.AFTER_DRIVER_DEADLINE in o.reasons
    ok = opt(
        run(
            truck("SHP1012", kg=8000, unload=45),
            latest="11:10",
            now="10:15",
            latest_finish=at("13:30"),
        ),
        "S1-12",
    )
    assert ok.verdict is Verdict.FEASIBLE


def test_infeasible_beats_needs_approval():
    o = opt(
        run(
            truck("SHP1017", kg=11500, unload=50),
            latest="20:55",
            now="10:15",
            snapshot=snap({"S1-21": "SHP1020"}),
        ),
        "S1-21",
    )
    assert o.verdict is Verdict.INFEASIBLE
    assert set(o.reasons) == {Reason.SLOT_TAKEN, Reason.STARTS_AFTER_LAST_START}


def test_every_reason_is_covered_by_a_test_here():
    import inspect
    import sys

    src = inspect.getsource(sys.modules[__name__])
    missing = [r.name for r in Reason if f"Reason.{r.name}" not in src]
    assert missing == []


# ---------------------------------------------------------------- scarcity flag


def test_scarce_flags_reefer_and_heavy_docks_for_standard_loads():
    opts = run(truck())
    assert opt(opts, "R1-12").scarce and opt(opts, "H1-1100").scarce
    assert not opt(opts, "S1-12").scarce
    heavy = run(truck("SHP1016", kg=31000, unload=90, dock_type="HEAVY"))
    assert not opt(heavy, "H1-1100").scarce
