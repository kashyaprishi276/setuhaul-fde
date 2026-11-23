"""Capacity layer: every hold/confirm/release transition and failure, on a working copy.
State model: docs/state-model.md §1-2. Seed IDs cited."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest

from setuhaul import capacity, repo
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import ConfirmOutcome, HoldOutcome, Reason, Verdict
from setuhaul.db import transaction
from setuhaul.domain.eta import estimate_eta
from setuhaul.domain.feasibility import evaluate_options

pytestmark = pytest.mark.integration

S = Settings.from_env({})


@pytest.fixture
def clk() -> FixedClock:
    return FixedClock(SNAPSHOT_TS)


def offer(conn, sid, slot_id, clock):
    """The option for `sid` starting at `slot_id`, as search would show it now."""
    now = clock.now()
    ctx = repo.load_shipment_context(conn, sid)
    eta = estimate_eta(ctx, None, repo.latest_eta_update(conn, sid), now, S)
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, now)
    return next(o for o in evaluate_options(ctx, eta, snap, now, S) if o.slot_ids[0] == slot_id)


def claims(conn, **where):
    cond = " AND ".join(f"{k} = ?" for k in where)
    return conn.execute(
        f"SELECT * FROM slot_claims WHERE {cond} ORDER BY seq", tuple(where.values())
    ).fetchall()


def active_claim(conn, slot_id):
    return conn.execute(
        "SELECT * FROM slot_claims WHERE slot_id = ? AND claim_status = 'ACTIVE'", (slot_id,)
    ).fetchone()


def hold(conn, opt, key, clock):
    return capacity.hold_option(conn, opt, key=key, thread_id=None, clock=clock, settings=S)


def confirm(conn, hold_id, key, clock):
    return capacity.confirm_hold(conn, hold_id, key=key, clock=clock, settings=S)


# ---------------------------------------------------------------- hold


def test_hold_claims_every_slot_for_the_ttl(working_db, clk):
    opt = offer(working_db, "SHP1006", "SLOT-JAI-048", clk)  # D4 13:00 (12:00 = SHP1009 overrun)
    assert opt.verdict is Verdict.FEASIBLE
    r = hold(working_db, opt, "k1", clk)
    assert r.outcome is HoldOutcome.HELD and r.hold_id
    assert r.expires_at == SNAPSHOT_TS + timedelta(seconds=S.hold_ttl_seconds)
    c = active_claim(working_db, "SLOT-JAI-048")
    assert (c["shipment_id"], c["claim_kind"], c["hold_id"]) == ("SHP1006", "HOLD", r.hold_id)
    assert capacity.integrity_violations(working_db) == []


def test_hold_replay_returns_stored_result_and_writes_nothing(working_db, clk):
    opt = offer(working_db, "SHP1006", "SLOT-JAI-048", clk)
    first = hold(working_db, opt, "k1", clk)
    (n_holds,) = working_db.execute("SELECT COUNT(*) FROM holds").fetchone()
    again = hold(working_db, opt, "k1", clk)
    assert again == first
    assert working_db.execute("SELECT COUNT(*) FROM holds").fetchone()[0] == n_holds


def test_second_shipment_on_held_slot_is_taken_by_other(working_db, clk):
    hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-048", clk), "a", clk)
    r = hold(working_db, offer(working_db, "SHP1012", "SLOT-JAI-048", clk), "b", clk)
    assert r.outcome is HoldOutcome.TAKEN_BY_OTHER and r.hold_id is None
    assert Reason.SLOT_TAKEN in r.reasons


def test_multi_slot_hold_claims_both_slots(working_db, clk):
    # I5/A13: SHP1009 needs 75 min; D4 13:00 + 14:00.
    opt = offer(working_db, "SHP1009", "SLOT-JAI-048", clk)
    assert opt.slot_ids == ("SLOT-JAI-048", "SLOT-JAI-049")
    r = hold(working_db, opt, "k", clk)
    assert r.outcome is HoldOutcome.HELD
    assert [c["slot_id"] for c in claims(working_db, hold_id=r.hold_id)] == list(opt.slot_ids)


def test_overrun_slot_taken_means_taken_by_other(working_db, clk):
    hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-049", clk), "a", clk)  # D4 14:00
    r = hold(working_db, offer(working_db, "SHP1009", "SLOT-JAI-048", clk), "b", clk)
    assert r.outcome is HoldOutcome.TAKEN_BY_OTHER
    assert Reason.NEXT_SLOT_UNAVAILABLE in r.reasons


def test_switching_options_releases_the_previous_hold(working_db, clk):
    a = hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-048", clk), "a", clk)
    b = hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-019", clk), "b", clk)  # D2 12:00
    assert b.outcome is HoldOutcome.HELD and b.hold_id != a.hold_id
    assert active_claim(working_db, "SLOT-JAI-048") is None
    statuses = dict(working_db.execute("SELECT hold_id, hold_status FROM holds").fetchall())
    assert statuses == {a.hold_id: "RELEASED", b.hold_id: "ACTIVE"}


def test_duplicate_request_with_new_key_returns_same_hold(working_db, clk):
    # A20: the same message resent under a new id must not churn capacity.
    opt = offer(working_db, "SHP1006", "SLOT-JAI-048", clk)
    a = hold(working_db, opt, "msg-1", clk)
    b = hold(working_db, opt, "msg-2", clk)
    assert (b.outcome, b.hold_id, b.expires_at) == (HoldOutcome.HELD, a.hold_id, a.expires_at)
    assert working_db.execute("SELECT COUNT(*) FROM holds").fetchone()[0] == 1


def test_in_progress_appointment_is_never_moved(working_db, clk):
    # SHP1002 is unloading (APT1002 IN_PROGRESS).
    snap = repo.load_facility_snapshot(working_db, "FAC-JAI-01", clk.now())
    opt = offer(working_db, "SHP1003", "SLOT-JAI-048", clk).model_copy(
        update={"shipment_id": "SHP1002", "option_id": "SHP1002:SLOT-JAI-048"}
    )
    assert snap.facility_id == opt.facility_id
    r = hold(working_db, opt, "k", clk)
    assert r.outcome is HoldOutcome.NO_LONGER_FEASIBLE


# ---------------------------------------------------------------- confirm


def test_confirm_books_and_replaces_the_old_appointment(working_db, clk):
    # SHP1006 (APT1006, D4 10:00) moves to D4 13:00.
    r = hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-048", clk), "h", clk)
    c = confirm(working_db, r.hold_id, "c", clk)
    assert c.outcome is ConfirmOutcome.CONFIRMED and c.replaced_appointment_id == "APT1006"
    new = working_db.execute(
        "SELECT * FROM appointments WHERE appointment_id = ?", (c.appointment_id,)
    ).fetchone()
    assert (
        new["slot_id"],
        new["appointment_status"],
        new["booking_source"],
        new["is_current"],
    ) == ("SLOT-JAI-048", "CONFIRMED", "DRIVER_CHAT", 1)
    assert new["replaced_appointment_id"] == "APT1006"
    old = working_db.execute(
        "SELECT * FROM appointments WHERE appointment_id = 'APT1006'"
    ).fetchone()
    assert (old["appointment_status"], old["is_current"]) == ("CANCELLED", 0)
    assert active_claim(working_db, "SLOT-JAI-045") is None  # old slot freed
    booked = active_claim(working_db, "SLOT-JAI-048")
    assert (booked["claim_kind"], booked["appointment_id"]) == ("BOOKING", c.appointment_id)
    hold_status = working_db.execute(
        "SELECT hold_status FROM holds WHERE hold_id = ?", (r.hold_id,)
    ).fetchone()[0]
    assert hold_status == "CONFIRMED"
    assert repo.load_shipment_context(working_db, "SHP1006").current_appointment.slot_id == (
        "SLOT-JAI-048"
    )
    assert capacity.integrity_violations(working_db) == []


def test_confirm_multi_slot_books_both(working_db, clk):
    r = hold(working_db, offer(working_db, "SHP1009", "SLOT-JAI-048", clk), "h", clk)
    c = confirm(working_db, r.hold_id, "c", clk)
    assert c.outcome is ConfirmOutcome.CONFIRMED
    rows = claims(working_db, appointment_id=c.appointment_id, claim_status="ACTIVE")
    assert [x["slot_id"] for x in rows] == ["SLOT-JAI-048", "SLOT-JAI-049"]
    assert all(x["claim_kind"] == "BOOKING" for x in rows)


def test_confirm_replay_and_second_confirm(working_db, clk):
    r = hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-048", clk), "h", clk)
    c1 = confirm(working_db, r.hold_id, "c", clk)
    assert confirm(working_db, r.hold_id, "c", clk) == c1
    assert confirm(working_db, r.hold_id, "c-other", clk).outcome is ConfirmOutcome.NOT_FOUND
    assert confirm(working_db, "HLD-nope", "c3", clk).outcome is ConfirmOutcome.NOT_FOUND


def test_expired_hold_cannot_confirm_and_frees_the_slot(working_db, clk):
    r = hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-048", clk), "h", clk)
    clk.advance(timedelta(seconds=S.hold_ttl_seconds))
    assert confirm(working_db, r.hold_id, "c", clk).outcome is ConfirmOutcome.EXPIRED
    assert active_claim(working_db, "SLOT-JAI-048") is None
    other = hold(working_db, offer(working_db, "SHP1012", "SLOT-JAI-048", clk), "o", clk)
    assert other.outcome is HoldOutcome.HELD


def test_expire_due_holds_is_lazy_and_counts(working_db, clk):
    hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-048", clk), "a", clk)
    hold(working_db, offer(working_db, "SHP1012", "SLOT-JAI-019", clk), "b", clk)
    assert capacity.expire_due_holds(working_db, clk) == 0
    clk.advance(timedelta(seconds=S.hold_ttl_seconds + 1))
    assert capacity.expire_due_holds(working_db, clk) == 2
    assert capacity.expire_due_holds(working_db, clk) == 0


def test_l5_outage_between_showing_and_confirming(working_db, clk):
    # L5: the world changes mid-conversation. SHP1005 (in the yard, A15 keeps it off D1/D3) is
    # shown D4 13:00; then D4 breaks down. Rule 3: the confirm re-check catches it.
    opt = offer(working_db, "SHP1005", "SLOT-JAI-048", clk)
    assert opt.verdict is Verdict.FEASIBLE
    r = hold(working_db, opt, "h", clk)
    with transaction(working_db):
        working_db.execute(
            "INSERT INTO dock_status_events VALUES ('DEVT-L5','DOCK-JAI-D4','BREAKDOWN',"
            "'2026-08-04T11:30:00+05:30','2026-08-04T15:00:00+05:30','Leveller fault',"
            "'2026-08-04T10:16:00+05:30')"
        )
    c = confirm(working_db, r.hold_id, "c", clk)
    assert c.outcome is ConfirmOutcome.NO_LONGER_FEASIBLE
    assert Reason.DOCK_UNAVAILABLE in c.reasons
    assert active_claim(working_db, "SLOT-JAI-048") is None  # the dead hold is released
    # APT1005 is untouched: no booking was made.
    assert repo.load_shipment_context(working_db, "SHP1005").current_appointment.appointment_id == (
        "APT1005"
    )


def test_l5_outage_between_showing_and_holding(working_db, clk):
    opt = offer(working_db, "SHP1005", "SLOT-JAI-048", clk)
    with transaction(working_db):
        working_db.execute(
            "UPDATE appointment_slots SET slot_status = 'BLOCKED' WHERE slot_id = 'SLOT-JAI-048'"
        )
    r = hold(working_db, opt, "h", clk)
    assert r.outcome is HoldOutcome.NO_LONGER_FEASIBLE and Reason.SLOT_BLOCKED in r.reasons


# ---------------------------------------------------------------- release


def test_release_hold(working_db, clk):
    r = hold(working_db, offer(working_db, "SHP1006", "SLOT-JAI-048", clk), "h", clk)
    assert capacity.release_hold(working_db, r.hold_id, key="r1", clock=clk) is True
    assert capacity.release_hold(working_db, r.hold_id, key="r1", clock=clk) is True  # replay
    assert capacity.release_hold(working_db, r.hold_id, key="r2", clock=clk) is False
    assert active_claim(working_db, "SLOT-JAI-048") is None


# ---------------------------------------------------------------- invariants and retries


def test_seed_satisfies_invariants(working_db):
    assert capacity.integrity_violations(working_db) == []


def test_invariants_catch_a_booking_claim_without_live_appointment(working_db):
    with transaction(working_db):
        working_db.execute(
            "UPDATE appointments SET appointment_status = 'CANCELLED' "
            "WHERE appointment_id = 'APT1017'"
        )
    assert any("APT1017" in v for v in capacity.integrity_violations(working_db))


def test_lock_errors_are_retried():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"

    assert capacity._with_retry(flaky) == "ok" and calls["n"] == 3


def test_other_operational_errors_are_not_retried():
    def broken():
        raise sqlite3.OperationalError("no such table: x")

    with pytest.raises(sqlite3.OperationalError):
        capacity._with_retry(broken)
