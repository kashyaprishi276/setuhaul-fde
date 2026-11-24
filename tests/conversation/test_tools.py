"""Typed tools over Track A's repo/domain/capacity (faked here via monkeypatch)."""

from datetime import timedelta

import pytest
import trackb_fakes as fakes

from setuhaul import capacity, repo, tools
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.contracts import (
    ConfirmOutcome,
    DriverFacts,
    EscalationReason,
    HoldOutcome,
    Verdict,
)
from setuhaul.domain import eta, feasibility, priority

pytestmark = pytest.mark.integration

NOON = SNAPSHOT_TS.replace(hour=12, minute=0)


@pytest.fixture
def tctx(working_db, settings):
    return tools.ToolContext(
        conn=working_db, clock=FixedClock(SNAPSHOT_TS), settings=settings, thread_id="THR003"
    )


@pytest.fixture
def fake_repo(monkeypatch, working_db):
    monkeypatch.setattr(repo, "load_shipment_context", fakes.shipment_context)
    monkeypatch.setattr(repo, "live_shipments_for_driver", fakes.live_shipments)
    monkeypatch.setattr(repo, "latest_eta_update", lambda conn, sid: None)
    monkeypatch.setattr(repo, "load_facility_snapshot", lambda conn, fid, as_of: "SNAPSHOT")


def test_identify_single_live_shipment(tctx, fake_repo):
    out = tools.identify_shipment(tctx, tools.IdentifyInput(driver_id="DRV013"), key="k1")
    assert out.status == "RESOLVED" and out.shipment.shipment_id == "SHP1013"


def test_identify_two_live_shipments_asks_a18(tctx, fake_repo):
    # DRV004 has SHP1004 (waiting in the yard) and SHP1020 (evening); THR010 has no shipment (A19).
    out = tools.identify_shipment(tctx, tools.IdentifyInput(driver_id="DRV004"), key="k2")
    assert out.status == "AMBIGUOUS"
    assert {c.shipment_id for c in out.candidates} == {"SHP1004", "SHP1020"}


def test_identify_hint_narrows_two_to_one(tctx, fake_repo):
    out = tools.identify_shipment(
        tctx, tools.IdentifyInput(driver_id="DRV004", hint="the SHP1020 one"), key="k3"
    )
    assert out.status == "RESOLVED" and out.shipment.shipment_id == "SHP1020"


def test_identify_hint_by_load_type_thr006(tctx, fake_repo):
    # DRV007 has SHP1007 (standard) and SHP1016 (heavy): "Heavy trailer ETA 12:00" means SHP1016.
    out = tools.identify_shipment(
        tctx, tools.IdentifyInput(driver_id="DRV007", hint="heavy trailer"), key="k3b"
    )
    assert out.status == "RESOLVED" and out.shipment.shipment_id == "SHP1016"


def test_identify_no_live_shipment(tctx, fake_repo):
    out = tools.identify_shipment(tctx, tools.IdentifyInput(driver_id="DRV008"), key="k4")
    assert out.status == "NONE"  # SHP1008 and SHP1019 are both cancelled


def test_search_runs_domain_pipeline_and_splits_needs_approval(tctx, fake_repo, monkeypatch):
    calls = {}
    ok = fakes.option("SHP1013", "D4", NOON, rank=1)
    late = fakes.option("SHP1013", "D2", NOON.replace(hour=21), verdict=Verdict.NEEDS_APPROVAL)
    early = fakes.option("SHP1013", "D1", NOON.replace(hour=11), rank=None)
    bad = fakes.option("SHP1013", "D3", NOON, verdict=Verdict.INFEASIBLE)

    def fake_eta(ctx, facts, upd, now, settings):
        calls["eta_facts"] = facts
        return fakes.eta_estimate(ctx.shipment_id, NOON - timedelta(hours=1))

    def fake_eval(ctx, est, snap, now, settings, latest_finish=None):
        calls["snap"] = snap
        calls["latest_finish"] = latest_finish
        return [early, ok, late, bad]

    def fake_rank(ctx, options, snap):
        calls["ranked_in"] = [o.dock_code for o in options]
        return [o.model_copy(update={"rank": i + 1}) for i, o in enumerate(options)]

    monkeypatch.setattr(eta, "estimate_eta", fake_eta)
    monkeypatch.setattr(feasibility, "evaluate_options", fake_eval)
    monkeypatch.setattr(priority, "rank_options", fake_rank)
    facts = DriverFacts(delay_minutes=60, vague_time=True)
    out = tools.search_options(
        tctx,
        tools.SearchInput(shipment_id="SHP1013", facts=facts, earliest_wanted=NOON),
        key="k5",
    )
    assert calls["eta_facts"] == facts and calls["snap"] == "SNAPSHOT"
    assert calls["ranked_in"] == ["D4"]  # feasible only, and 11:00 dropped by "after 12"
    assert [o.dock_code for o in out.options] == ["D4"]
    assert [o.dock_code for o in out.needs_approval] == ["D2"]
    assert out.infeasible_reasons == {}


def test_search_unknown_shipment_is_a_tool_error(tctx, fake_repo):
    with pytest.raises(tools.ToolError):
        tools.search_options(tctx, tools.SearchInput(shipment_id="SHP9999"), key="k6")


def test_hold_and_confirm_go_through_capacity(tctx, monkeypatch):
    opt = fakes.option("SHP1013", "D4", NOON)
    seen = {}

    def fake_hold(conn, option, *, key, thread_id, clock, settings):
        seen["hold"] = (option.option_id, key, thread_id)
        return fakes.held(option, expires=clock.now() + timedelta(minutes=5))

    def fake_confirm(conn, hold_id, *, key, clock, settings):
        seen["confirm"] = (hold_id, key)
        return fakes.confirmed(opt)

    monkeypatch.setattr(capacity, "hold_option", fake_hold)
    monkeypatch.setattr(capacity, "confirm_hold", fake_confirm)
    h = tools.hold_option(tctx, tools.HoldInput(option=opt), key="kh")
    assert h.outcome is HoldOutcome.HELD and seen["hold"] == (opt.option_id, "kh", "THR003")
    c = tools.confirm_hold(tctx, tools.ConfirmInput(hold_id=h.hold_id), key="kc")
    assert c.outcome is ConfirmOutcome.CONFIRMED and seen["confirm"] == ("HOLD-1", "kc")


def test_tool_calls_are_idempotent_by_key(tctx, monkeypatch):
    opt = fakes.option("SHP1013", "D4", NOON)
    n = {"calls": 0}

    def fake_hold(conn, option, *, key, thread_id, clock, settings):
        n["calls"] += 1
        return fakes.held(option)

    monkeypatch.setattr(capacity, "hold_option", fake_hold)
    a = tools.hold_option(tctx, tools.HoldInput(option=opt), key="same")
    b = tools.hold_option(tctx, tools.HoldInput(option=opt), key="same")
    assert a == b and n["calls"] == 1


def test_escalate_tool_writes_handoff(tctx, fake_repo):
    rec = tools.escalate(
        tctx,
        tools.EscalateInput(reason=EscalationReason.DRIVER_REQUEST, shipment_id="SHP1013"),
        key="ke",
    )
    assert rec.shipment_id == "SHP1013" and rec.reason is EscalationReason.DRIVER_REQUEST


def test_check_status_reports_appointment_hold_and_handoff(tctx, fake_repo):
    tools.escalate(
        tctx,
        tools.EscalateInput(reason=EscalationReason.DRIVER_REQUEST, shipment_id="SHP1013"),
        key="ke2",
    )
    out = tools.check_status(tctx, tools.ShipmentInput(shipment_id="SHP1013"), key="ks")
    assert out.shipment_id == "SHP1013"
    assert out.appointment is not None and out.appointment.dock_code
    assert out.active_hold_id is None
    assert out.open_handoff_id is not None


def test_registry_covers_every_tool_name():
    from typing import get_args

    from setuhaul.contracts import ToolName

    assert set(tools.REGISTRY) == set(get_args(ToolName))


def test_propose_sequence_runs_the_real_scheduler(tctx):
    # Real repo + eta + scheduling: Jaipur at 10:15, every live truck, SHP1002 fixed (decision 8).
    out = tools.propose_sequence(tctx, tools.SequenceInput(facility_id="FAC-JAI-01"), key="kp")
    assert out.rule == "SCORED_DISPATCH" and out.unassigned == ("SHP1015",)
    assert out.score["total"] == 2145.0
    assert "SHP1002" not in {o.shipment_id for o in out.assignments}
    assert all(o.verdict is Verdict.FEASIBLE for o in out.assignments)
    again = tools.propose_sequence(tctx, tools.SequenceInput(facility_id="FAC-JAI-01"), key="kp")
    assert again == out
    # Proposing books nothing: no holds, no new claims.
    assert tctx.conn.execute("SELECT COUNT(*) FROM holds").fetchone()[0] == 0


def test_capacity_escalation_carries_the_scheduler_proposal(tctx):
    # L6: SHP1015 (reefer) has no slot today; the hand-off says what the scheduler found.
    rec = tools.escalate(
        tctx,
        tools.EscalateInput(reason=EscalationReason.PERISHABLE_URGENT, shipment_id="SHP1015"),
        key="ksched",
    )
    assert "Facility scheduler (SCORED_DISPATCH" in rec.recommended_action
    assert "no slot today for SHP1015" in rec.recommended_action


def test_non_capacity_escalation_has_no_scheduler_note(tctx):
    rec = tools.escalate(
        tctx,
        tools.EscalateInput(reason=EscalationReason.DRIVER_REQUEST, shipment_id="SHP1013"),
        key="knosched",
    )
    assert "scheduler" not in rec.recommended_action.lower()


def test_scheduler_failure_never_blocks_the_handoff(tctx, monkeypatch):
    # Rule 6: an escalation always produces a complete hand-off. The scheduler's proposal is an
    # extra; if it raises, L6 SHP1015 (perishable, urgent) must still be handed off.
    from setuhaul import scheduling

    def boom(*a, **k):
        raise RuntimeError("scheduler bug")

    monkeypatch.setattr(scheduling, "propose_sequence", boom)
    rec = tools.escalate(
        tctx,
        tools.EscalateInput(reason=EscalationReason.PERISHABLE_URGENT, shipment_id="SHP1015"),
        key="kschedfail",
    )
    assert rec.urgency == "URGENT"
    assert "scheduler" not in rec.recommended_action.lower()
    assert (
        tctx.conn.execute("SELECT COUNT(*) FROM handoffs WHERE shipment_id = 'SHP1015'").fetchone()[
            0
        ]
        >= 1
    )
