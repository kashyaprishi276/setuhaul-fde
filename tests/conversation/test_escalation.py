"""Hand-off records (decisions 10, 12; state-model §5). L6: SHP1015, THR005, OM004."""

import json
from datetime import timedelta

import pytest
import trackb_fakes as fakes

from setuhaul.clock import EVENING_TS, SNAPSHOT_TS, FixedClock
from setuhaul.contracts import DriverFacts, EscalationReason, Urgency, Verdict
from setuhaul.escalation import escalate

pytestmark = pytest.mark.integration


def _l6(working_db, ctx_of, *, at=EVENING_TS, key="esc-l6"):
    ctx = ctx_of("SHP1015")
    facts = DriverFacts(eta_time="18:30", delay_reason="TRAFFIC", intent="REPORT_DELAY")
    approval = fakes.option(
        "SHP1015",
        "D5",
        at.replace(hour=21, minute=0),
        slot_id="SLOT-JAI-D5-21",
        verdict=Verdict.NEEDS_APPROVAL,
    )
    return escalate(
        working_db,
        EscalationReason.PERISHABLE_URGENT,
        key=key,
        clock=FixedClock(at),
        thread_id="THR005",
        ctx=ctx,
        facts=facts,
        options_tried=[],
        needs_approval=[approval],
    )


def test_l6_reefer_case_is_urgent_and_routed_to_a_real_contact(working_db, ctx_of):
    rec = _l6(working_db, ctx_of)
    assert rec.urgency is Urgency.URGENT
    assert rec.shipment_id == "SHP1015" and rec.facility_id == "FAC-JAI-01"
    # 16:30 is inside the day shift: a named, reachable Jaipur contact gets it, never OM004's
    # night.shift@ address, which is in no contact table (A22).
    assert rec.delivery_status == "DELIVERED"
    assert rec.recipient_contact_id in {"CON001", "CON003"}
    assert "night.shift" not in rec.summary


def test_l6_record_is_complete_enough_to_act_on(working_db, ctx_of):
    rec = _l6(working_db, ctx_of)
    text = rec.summary + " " + rec.recommended_action
    for needed in ("SHP1015", "Dairy", "REEFER", "18:30", "D5 21:00"):
        assert needed in text, needed
    assert len(rec.needs_approval_options) == 1
    assert rec.facts["driver_phone"]
    assert rec.facts["eta_time"] == "18:30"


def test_after_hours_jaipur_goes_to_ops_queue_a30(working_db, ctx_of):
    rec = _l6(working_db, ctx_of, at=EVENING_TS.replace(hour=19, minute=0), key="esc-night")
    assert rec.delivery_status == "OPS_QUEUE"
    assert rec.recipient_contact_id is None
    assert "A30" in rec.summary


def test_vacant_night_post_is_unreachable_gurugram(working_db, ctx_of):
    ctx = ctx_of("SHP1021")  # Gurugram; CON005 night coordinator is "Vacant Position"
    rec = escalate(
        working_db,
        EscalationReason.NO_FEASIBLE_SLOT,
        key="esc-ggn",
        clock=FixedClock(SNAPSHOT_TS.replace(hour=22)),
        thread_id=None,
        ctx=ctx,
        facts=None,
        options_tried=[],
        needs_approval=[],
    )
    assert rec.delivery_status == "OPS_QUEUE"


def test_safety_is_urgent_even_for_dry_loads(working_db, ctx_of):
    rec = escalate(
        working_db,
        EscalationReason.SAFETY,
        key="esc-safe",
        clock=FixedClock(SNAPSHOT_TS),
        thread_id="THR003",
        ctx=ctx_of("SHP1013"),
        facts=DriverFacts(safety_concern=True),
        options_tried=[],
        needs_approval=[],
    )
    assert rec.urgency is Urgency.URGENT
    assert "safe" in rec.recommended_action.lower()


def test_normal_case_is_not_urgent(working_db, ctx_of):
    rec = escalate(
        working_db,
        EscalationReason.NO_FEASIBLE_SLOT,
        key="esc-norm",
        clock=FixedClock(SNAPSHOT_TS),
        thread_id="THR003",
        ctx=ctx_of("SHP1013"),
        facts=None,
        options_tried=[],
        needs_approval=[],
    )
    assert rec.urgency is Urgency.NORMAL
    assert rec.delivery_status == "DELIVERED"


def test_idempotent_by_key(working_db, ctx_of):
    a = _l6(working_db, ctx_of)
    b = _l6(working_db, ctx_of, at=EVENING_TS + timedelta(minutes=3))
    assert a == b
    (n,) = working_db.execute("SELECT COUNT(*) FROM handoffs").fetchone()
    assert n == 1
    stored = json.loads(working_db.execute("SELECT record_json FROM handoffs").fetchone()[0])
    assert stored["handoff_id"] == a.handoff_id


def test_unknown_shipment_goes_to_ops_queue(working_db):
    rec = escalate(
        working_db,
        EscalationReason.SHIPMENT_UNRESOLVED,
        key="esc-unk",
        clock=FixedClock(SNAPSHOT_TS),
        thread_id="THR010",
        ctx=None,
        facts=DriverFacts(delay_minutes=45),
        options_tried=[],
        needs_approval=[],
    )
    assert rec.delivery_status == "OPS_QUEUE" and rec.shipment_id is None
    assert "which shipment" in rec.recommended_action.lower()
