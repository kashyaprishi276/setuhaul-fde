"""D26: a person on /cases may book a NEEDS_APPROVAL option through the same capacity code.

capacity.hold_option / confirm_hold take an optional `approved_reasons`. Without it (every caller
but /cases) nothing changes: FEASIBLE only. With it, a NEEDS_APPROVAL option is booked only when the
fresh re-check gives NEEDS_APPROVAL, every reason is an approval reason (APPROVAL_REASONS) and
every reason is approved, both at hold time and again at commit. An INFEASIBLE option is never
booked, whatever is approved. A coordinator booking writes booking_source MANUAL_OVERRIDE.

Seed IDs (now = SNAPSHOT_TS 10:15, gate time 21:00 typed by the reviewer): SHP1006 on SLOT-JAI-014
(D1 21:00) is NEEDS_APPROVAL [STARTS_AFTER_LAST_START]; SHP1013 (60-min unload) on the same slot is
NEEDS_APPROVAL [STARTS_AFTER_LAST_START, FINISHES_AFTER_CLOSE]; SHP1016 (HEAVY 31 t) on D1 is
INFEASIBLE (DOCK_TYPE_MISMATCH, OVERWEIGHT). SHP1006's current booking is APT1006 on D4 10:00."""

from __future__ import annotations

import pytest

from setuhaul import capacity, repo
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import (
    Confidence,
    ConfirmOutcome,
    EtaEstimate,
    EtaSource,
    HoldOutcome,
    Reason,
    Verdict,
)
from setuhaul.domain.feasibility import evaluate_options

pytestmark = pytest.mark.integration

S = Settings.from_env({})
LATE = frozenset({Reason.STARTS_AFTER_LAST_START})
BOTH = frozenset({Reason.STARTS_AFTER_LAST_START, Reason.FINISHES_AFTER_CLOSE})


@pytest.fixture
def clk() -> FixedClock:
    return FixedClock(SNAPSHOT_TS)


def offer_at(conn, sid, slot_id, hhmm):
    """The option for `sid` at `slot_id` for a typed gate time (the /cases what-if path)."""
    h, m = map(int, hhmm.split(":"))
    at = SNAPSHOT_TS.replace(hour=h, minute=m)
    ctx = repo.load_shipment_context(conn, sid)
    eta = EtaEstimate(
        shipment_id=sid,
        earliest=at,
        latest=at,
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis="test",
    )
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, SNAPSHOT_TS)
    return next(
        o for o in evaluate_options(ctx, eta, snap, SNAPSHOT_TS, S) if o.slot_ids[0] == slot_id
    )


def hold(conn, opt, key, clock, approved=None):
    return capacity.hold_option(
        conn, opt, key=key, thread_id=None, clock=clock, settings=S, approved_reasons=approved
    )


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_the_seed_gives_the_expected_verdicts(working_db):
    a = offer_at(working_db, "SHP1006", "SLOT-JAI-014", "21:00")
    assert (a.verdict, a.reasons) == (Verdict.NEEDS_APPROVAL, (Reason.STARTS_AFTER_LAST_START,))
    b = offer_at(working_db, "SHP1013", "SLOT-JAI-014", "21:00")
    assert b.verdict is Verdict.NEEDS_APPROVAL and set(b.reasons) == BOTH
    c = offer_at(working_db, "SHP1016", "SLOT-JAI-014", "21:00")
    assert c.verdict is Verdict.INFEASIBLE and Reason.DOCK_TYPE_MISMATCH in c.reasons


def test_without_approval_needs_approval_is_still_refused(working_db, clk):
    opt = offer_at(working_db, "SHP1006", "SLOT-JAI-014", "21:00")
    r = hold(working_db, opt, "k-none", clk)
    assert r.outcome is HoldOutcome.NO_LONGER_FEASIBLE and r.hold_id is None
    assert count(working_db, "holds") == 0


def test_partial_approval_is_refused(working_db, clk):
    opt = offer_at(working_db, "SHP1013", "SLOT-JAI-014", "21:00")
    r = hold(working_db, opt, "k-part", clk, approved=LATE)  # FINISHES_AFTER_CLOSE not approved
    assert r.outcome is HoldOutcome.NO_LONGER_FEASIBLE
    assert count(working_db, "holds") == 0


@pytest.mark.parametrize("approved", [LATE, BOTH, frozenset(Reason)])
def test_infeasible_is_refused_whatever_is_approved(working_db, clk, approved):
    opt = offer_at(working_db, "SHP1016", "SLOT-JAI-014", "21:00")
    r = hold(working_db, opt, f"k-inf-{len(approved)}", clk, approved=approved)
    assert r.outcome is HoldOutcome.NO_LONGER_FEASIBLE
    assert count(working_db, "holds") == 0


def test_full_approval_books_as_manual_override_and_keeps_integrity(working_db, clk):
    opt = offer_at(working_db, "SHP1006", "SLOT-JAI-014", "21:00")
    h = hold(working_db, opt, "k-full", clk, approved=LATE)
    assert h.outcome is HoldOutcome.HELD
    row = working_db.execute(
        "SELECT approved_reasons FROM holds WHERE hold_id = ?", (h.hold_id,)
    ).fetchone()
    assert row[0] == "STARTS_AFTER_LAST_START"
    c = capacity.confirm_hold(
        working_db,
        h.hold_id,
        key="k-full",
        clock=clk,
        settings=S,
        approved_reasons=LATE,
        source="MANUAL_OVERRIDE",
        replaced_by="coordinator booking",
        replaced_note="Anita Joshi",
    )
    assert c.outcome is ConfirmOutcome.CONFIRMED and c.replaced_appointment_id == "APT1006"
    new = working_db.execute(
        "SELECT * FROM appointments WHERE appointment_id = ?", (c.appointment_id,)
    ).fetchone()
    assert (new["slot_id"], new["booking_source"], new["appointment_status"]) == (
        "SLOT-JAI-014",
        "MANUAL_OVERRIDE",
        "CONFIRMED",
    )
    old = working_db.execute(
        "SELECT cancellation_reason FROM appointments WHERE appointment_id = 'APT1006'"
    ).fetchone()[0]
    assert old == f"Replaced by coordinator booking {c.appointment_id} (Anita Joshi)"
    assert capacity.integrity_violations(working_db) == []


def test_the_approval_must_be_given_again_at_commit(working_db, clk):
    opt = offer_at(working_db, "SHP1006", "SLOT-JAI-014", "21:00")
    h = hold(working_db, opt, "k-again", clk, approved=LATE)
    c = capacity.confirm_hold(working_db, h.hold_id, key="k-again", clock=clk, settings=S)
    assert c.outcome is ConfirmOutcome.NO_LONGER_FEASIBLE
    status = working_db.execute(
        "SELECT hold_status FROM holds WHERE hold_id = ?", (h.hold_id,)
    ).fetchone()[0]
    assert status == "RELEASED"  # the dead hold is freed, nothing booked
    booked = working_db.execute(
        "SELECT COUNT(*) FROM appointments WHERE slot_id = 'SLOT-JAI-014'"
    ).fetchone()[0]
    assert booked == 0
    assert capacity.integrity_violations(working_db) == []


def test_the_bookable_rule(working_db):
    opt = offer_at(working_db, "SHP1006", "SLOT-JAI-014", "21:00")
    assert capacity._bookable(opt, None) is False
    assert capacity._bookable(opt, frozenset()) is False
    assert capacity._bookable(opt, LATE) is True
    # a NEEDS_APPROVAL verdict with no reason, or with a reason no person may approve: never
    assert capacity._bookable(opt.model_copy(update={"reasons": ()}), LATE) is False
    odd = opt.model_copy(update={"reasons": (Reason.SLOT_TAKEN,)})
    assert capacity._bookable(odd, frozenset(Reason)) is False


def test_driver_flow_defaults_are_unchanged(working_db, clk):
    # SHP1006 on SLOT-JAI-048 (D4 13:00) at its own ETA: FEASIBLE, booked as DRIVER_CHAT with the
    # old wording, no approval stored.
    ctx = repo.load_shipment_context(working_db, "SHP1006")
    from setuhaul.domain.eta import estimate_eta

    eta = estimate_eta(ctx, None, repo.latest_eta_update(working_db, "SHP1006"), SNAPSHOT_TS, S)
    snap = repo.load_facility_snapshot(working_db, ctx.facility_id, SNAPSHOT_TS)
    opt = next(
        o
        for o in evaluate_options(ctx, eta, snap, SNAPSHOT_TS, S)
        if o.slot_ids[0] == "SLOT-JAI-048"
    )
    h = hold(working_db, opt, "k-drv", clk)
    c = capacity.confirm_hold(working_db, h.hold_id, key="k-drv", clock=clk, settings=S)
    assert c.outcome is ConfirmOutcome.CONFIRMED
    row = working_db.execute(
        "SELECT booking_source FROM appointments WHERE appointment_id = ?", (c.appointment_id,)
    ).fetchone()
    assert row[0] == "DRIVER_CHAT"
    reason = working_db.execute(
        "SELECT cancellation_reason FROM appointments WHERE appointment_id = 'APT1006'"
    ).fetchone()[0]
    assert reason == f"Replaced by driver chat booking {c.appointment_id}"
    stored = working_db.execute(
        "SELECT approved_reasons FROM holds WHERE hold_id = ?", (h.hold_id,)
    ).fetchone()
    assert stored[0] is None
