"""Revised ETA as a range with a code-set confidence (decision 3, I2). Seed IDs cited."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from setuhaul.clock import EVENING_TS, SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import (
    Confidence,
    DriverFacts,
    EtaSource,
    EtaUpdateView,
    ShipmentContext,
)
from setuhaul.domain.eta import anchor_hhmm, backend_estimate, estimate_eta

pytestmark = pytest.mark.unit

IST = SNAPSHOT_TS.tzinfo
S = Settings.from_env({})  # buffers HIGH 0, MEDIUM 15, LOW 30


def at(hhmm: str, day: int = 4) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 8, day, h, m, tzinfo=IST)


def ctx(shipment_id="SHP1013", original="10:00", latest="11:00", gate_in=None) -> ShipmentContext:
    return ShipmentContext(
        shipment_id=shipment_id,
        driver_id="DRV013",
        vehicle_id="VEH013",
        facility_id="FAC-JAI-01",
        facility_name="SetuHaul Jaipur Distribution Centre",
        required_dock_type="STANDARD",
        temperature_control_required=False,
        load_weight_kg=14000,
        expected_unload_min=60,
        priority_code="NORMAL",
        product_category="FMCG",
        current_status="IN_TRANSIT",
        original_eta=at(original),
        latest_eta=at(latest) if latest else None,
        gate_in_ts=at(gate_in) if gate_in else None,
        current_appointment=None,
    )


def upd(eta: str, conf: Confidence, uid="ETA008", created="09:20") -> EtaUpdateView:
    return EtaUpdateView(
        eta_update_id=uid,
        source_type="DRIVER_DECLARED",
        declared_eta=at(eta),
        confidence=conf,
        created_at=at(created),
        note=None,
    )


def test_shp1013_late_by_one_hour_is_low_from_the_plan():
    # THR003: "I am late by one hour." Relative to the 10:00 plan -> 11:00, LOW, +30 late end.
    facts = DriverFacts(delay_minutes=60, vague_time=True, intent="REPORT_DELAY")
    e = estimate_eta(ctx(), facts, upd("11:00", Confidence.LOW), SNAPSHOT_TS, S)
    assert e.confidence is Confidence.LOW and e.source is EtaSource.MESSAGE
    assert (e.earliest, e.latest) == (at("11:00"), at("11:30"))


def test_shp1013_stored_low_update_gets_low_buffer():
    e = estimate_eta(ctx(), None, upd("11:00", Confidence.LOW), SNAPSHOT_TS, S)
    assert e.source is EtaSource.DRIVER_DECLARED
    assert (e.earliest, e.latest, e.confidence) == (at("11:00"), at("11:30"), Confidence.LOW)


def test_shp1017_window_uses_the_drivers_own_late_end():
    # ETA012: "between 12:30 and 13:00". The window already is the uncertainty: no extra buffer.
    facts = DriverFacts(eta_window=("12:30", "13:00"))
    e = estimate_eta(ctx("SHP1017", "12:15", "12:45"), facts, None, SNAPSHOT_TS, S)
    assert (e.earliest, e.latest, e.confidence) == (at("12:30"), at("13:00"), Confidence.LOW)


def test_shp1006_ordinary_unresolved_cause_is_medium():
    # "Traffic after Shahpura. ETA 10:50" (ETA005): a time, cause unresolved.
    facts = DriverFacts(eta_time="10:50", delay_reason="TRAFFIC")
    e = estimate_eta(ctx("SHP1006", "10:20", "11:20"), facts, None, SNAPSHOT_TS, S)
    assert (e.earliest, e.latest, e.confidence) == (at("10:50"), at("11:05"), Confidence.MEDIUM)


def test_resolved_cause_with_exact_time_is_high():
    # SHP1012: "Tyre repaired. I can reach 11:10."
    facts = DriverFacts(eta_time="11:10", delay_reason="BREAKDOWN", cause_resolved=True)
    e = estimate_eta(ctx("SHP1012"), facts, None, SNAPSHOT_TS, S)
    assert (e.earliest, e.latest, e.confidence) == (at("11:10"), at("11:10"), Confidence.HIGH)


def test_vague_time_is_low_even_with_a_clock_time():
    facts = DriverFacts(eta_time="11:20", vague_time=True, delay_reason="TRAFFIC")
    e = estimate_eta(ctx("SHP1006"), facts, None, SNAPSHOT_TS, S)
    assert e.confidence is Confidence.LOW and e.latest == at("11:50")


def test_unfixed_breakdown_is_low_and_says_ask():
    facts = DriverFacts(eta_time="12:00", delay_reason="BREAKDOWN", cause_resolved=False)
    e = estimate_eta(ctx(), facts, None, SNAPSHOT_TS, S)
    assert e.confidence is Confidence.LOW
    assert "ask" in e.basis.lower()


def test_gate_in_beats_everything():
    # SHP1005 gated in at 09:05 (CHK1005): it is in the yard now.
    facts = DriverFacts(eta_time="13:00")
    e = estimate_eta(
        ctx("SHP1005", gate_in="09:05"), facts, upd("11:00", Confidence.LOW), SNAPSHOT_TS, S
    )
    assert e.source is EtaSource.GATE_IN and e.confidence is Confidence.HIGH
    assert e.earliest == e.latest == SNAPSHOT_TS  # arrived earlier; available from now


def test_plan_fallback_uses_latest_eta_medium():
    e = estimate_eta(ctx("SHP1007", "09:50", "12:00"), None, None, SNAPSHOT_TS, S)
    assert e.source is EtaSource.ORIGINAL_PLAN
    assert (e.earliest, e.latest, e.confidence) == (at("12:00"), at("12:15"), Confidence.MEDIUM)


def test_passed_eta_without_gate_in_is_clamped_to_now_and_low():
    # A09 stale ETA: declared 09:20 but no gate-in by 10:15.
    e = estimate_eta(ctx("SHP1004"), None, upd("09:20", Confidence.HIGH), SNAPSHOT_TS, S)
    assert e.earliest >= SNAPSHOT_TS and e.latest >= SNAPSHOT_TS
    assert e.confidence is Confidence.LOW


def test_buffers_come_from_settings():
    s = Settings.from_env({"SETUHAUL_ETA_BUFFER_MEDIUM_MIN": "40"})
    facts = DriverFacts(eta_time="11:00", delay_reason="TRAFFIC")
    e = estimate_eta(ctx(), facts, None, SNAPSHOT_TS, s)
    assert e.latest - e.earliest == timedelta(minutes=40)


def test_evening_hhmm_anchors_same_day_and_past_midnight_rolls_over():
    assert anchor_hhmm("18:30", EVENING_TS) == at("18:30")  # SHP1015 "ETA 6:30" said as 18:30
    late = at("23:00")
    assert anchor_hhmm("01:30", late) == at("01:30", day=5)
    assert anchor_hhmm("22:30", late) == at("22:30")


@pytest.mark.parametrize("bad", ["25:00", "7", "ab:cd"])
def test_bad_hhmm_rejected(bad):
    with pytest.raises(ValueError):
        anchor_hhmm(bad, SNAPSHOT_TS)


# --------------------------------------------------------------------------- backend ETA (D27)


def test_backend_eta_uses_the_latest_update_at_low_confidence():
    # SHP1013: ETA008 declared 11:00 (MEDIUM on record); code searches from it, LOW.
    e = backend_estimate(ctx(), None, upd("11:00", Confidence.MEDIUM), SNAPSHOT_TS, S)
    assert e.confidence is Confidence.LOW and e.source is EtaSource.DRIVER_DECLARED
    assert (e.earliest, e.latest) == (at("11:00"), at("11:30"))


def test_backend_eta_falls_back_to_the_plan_at_low_confidence():
    e = backend_estimate(ctx(latest=None, original="11:30"), None, None, SNAPSHOT_TS, S)
    assert e.source is EtaSource.ORIGINAL_PLAN and e.confidence is Confidence.LOW
    assert (e.earliest, e.latest) == (at("11:30"), at("12:00"))


def test_backend_eta_is_never_earlier_than_now():
    # The plan (10:00) is already past at 10:15: from now, LOW.
    e = backend_estimate(ctx(latest=None), None, None, SNAPSHOT_TS, S)
    assert e.earliest == SNAPSHOT_TS and e.latest == SNAPSHOT_TS + timedelta(minutes=30)
    assert e.confidence is Confidence.LOW
