"""Integrity proof (decision 13): competing requests for the same capacity never double-book.

Every race runs RUNS times on a fresh DB copy, threads released together by a barrier, each with
its own connection. After each run `capacity.integrity_violations` must be empty and the
outcomes must be one of the allowed serial orders. Results: eval/results/integrity.json.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from functools import partial

import pytest
from race_kit import RUNS, S, option_for, race, timed

from setuhaul import capacity
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.contracts import ConfirmOutcome, HoldOutcome
from setuhaul.db import connect

pytestmark = pytest.mark.concurrency

SLOT = "SLOT-JAI-048"  # D4 13:00-14:00, free in the seed
NEXT = "SLOT-JAI-049"  # D4 14:00-15:00, free in the seed


def book(option, key, clock=None):
    """One driver: hold the shown option, and confirm it if the hold succeeded."""
    clock = clock or FixedClock(SNAPSHOT_TS)

    def job(conn):
        h = capacity.hold_option(
            conn, option, key=f"h-{key}", thread_id=None, clock=clock, settings=S
        )
        if h.outcome is not HoldOutcome.HELD:
            return f"hold:{h.outcome}"
        c = capacity.confirm_hold(conn, h.hold_id, key=f"c-{key}", clock=clock, settings=S)
        return f"confirm:{c.outcome}"

    return job


def hold_job(option, key, clock):
    return partial(_hold, option=option, key=key, clock=clock)


def _hold(conn, *, option, key, clock):
    return capacity.hold_option(conn, option, key=key, thread_id=None, clock=clock, settings=S)


def confirm_job(hold_id, key, clock):
    return partial(_confirm, hold_id=hold_id, key=key, clock=clock)


def _confirm(conn, *, hold_id, key, clock):
    return capacity.confirm_hold(conn, hold_id, key=key, clock=clock, settings=S)


def violations(path) -> list[str]:
    conn = connect(path)
    try:
        return capacity.integrity_violations(conn)
    finally:
        conn.close()


@pytest.mark.parametrize("drivers", [10, 50])
def test_n_drivers_one_slot(fresh_db, integrity_report, drivers):
    """N drivers who were all shown D4 13:00 say "take it" at the same instant (brief p. 4).

    The 50-driver race runs RUNS // 10 times: 49 losers queue on SQLite's write lock and the
    busy-handler back-off makes one run take ~2 s, so 100 runs would dominate `make integrity`."""
    runs = RUNS if drivers <= 10 else max(RUNS // 10, 2)
    for run in range(runs):
        path = fresh_db(run)
        base = option_for(path, "SHPR001", SLOT)
        jobs = []
        for n in range(1, drivers + 1):
            sid = f"SHPR{n:03d}"
            opt = base.model_copy(update={"shipment_id": sid, "option_id": f"{sid}:{SLOT}"})
            jobs.append(book(opt, f"{run}-{n}"))
        elapsed = timed()
        outcomes = Counter(race(path, jobs))
        bad = violations(path)
        integrity_report.record(
            f"one_slot_{drivers}_drivers",
            threads=drivers,
            outcomes=outcomes,
            conflicts=len(bad),
            seconds=elapsed(),
            note=f"{drivers} look-alike trucks confirm D4 13:00 at once",
        )
        assert bad == []
        assert outcomes[f"confirm:{ConfirmOutcome.CONFIRMED}"] == 1
        assert outcomes[f"hold:{HoldOutcome.TAKEN_BY_OTHER}"] == drivers - 1


def test_multi_slot_vs_single_slots(fresh_db, integrity_report):
    """A 75-min truck needs D4 13:00 + 14:00 (I5) while two 45-min trucks want 13:00 and 14:00."""
    for run in range(RUNS):
        path = fresh_db(run)
        multi = option_for(path, "SHPM001", SLOT)
        assert multi.slot_ids == (SLOT, NEXT)
        a = option_for(path, "SHPR001", SLOT)
        b = option_for(path, "SHPR002", NEXT)
        elapsed = timed()
        m, ra, rb = race(path, [book(multi, f"{run}-m"), book(a, f"{run}-a"), book(b, f"{run}-b")])
        bad = violations(path)
        won = f"confirm:{ConfirmOutcome.CONFIRMED}"
        shape = "multi_won" if m == won else ("singles_won" if won in (ra, rb) else "other")
        integrity_report.record(
            "multi_slot_vs_single_slots",
            threads=3,
            outcomes=Counter([shape]),
            conflicts=len(bad),
            seconds=elapsed(),
            note="75-min truck on D4 13:00+14:00 vs 45-min trucks on 13:00 and on 14:00",
        )
        assert bad == []
        if m == won:
            assert ra != won and rb != won  # the multi claim covers both slots
        else:
            assert won in (ra, rb)  # the multi lost only because a single took one of its slots
        assert shape != "other"


def test_same_key_twenty_times_plus_a20_duplicate(fresh_db, integrity_report):
    """A retried request (same key, 20x at once) and the same message resent under a new id
    (A20) produce one hold and, after 20 concurrent confirms with one key, one booking.

    Runs RUNS // 4 times: 41 threads per run queue on the write lock (~0.9 s a run)."""
    for run in range(max(RUNS // 4, 2)):
        path = fresh_db(run)
        opt = option_for(path, "SHPR001", SLOT)
        clock = FixedClock(SNAPSHOT_TS)

        elapsed = timed()
        results = race(
            path, [hold_job(opt, "same", clock)] * 20 + [hold_job(opt, "a20-resend", clock)]
        )
        hold_ids = {r.hold_id for r in results}
        assert {r.outcome for r in results} == {HoldOutcome.HELD} and len(hold_ids) == 1
        (hold_id,) = hold_ids
        confirms = race(path, [confirm_job(hold_id, "confirm-once", clock)] * 20)
        bad = violations(path)
        conn = connect(path)
        try:
            (n_holds,) = conn.execute("SELECT COUNT(*) FROM holds").fetchone()
            (n_apts,) = conn.execute(
                "SELECT COUNT(*) FROM appointments WHERE appointment_id LIKE 'APT-%'"
            ).fetchone()
        finally:
            conn.close()
        integrity_report.record(
            "retries_and_duplicates",
            threads=21,
            outcomes=Counter([f"holds_created:{n_holds}", f"bookings_created:{n_apts}"]),
            conflicts=len(bad),
            seconds=elapsed(),
            note="20x same hold key + 1 resend with a new key, then 20x same confirm key",
        )
        assert bad == [] and n_holds == 1 and n_apts == 1
        assert len({c.appointment_id for c in confirms}) == 1
        assert {c.outcome for c in confirms} == {ConfirmOutcome.CONFIRMED}


def test_hold_expires_while_confirm_in_flight(fresh_db, integrity_report):
    """Driver A confirms one second before the hold's TTL ends while driver B grabs the slot at
    the TTL. Only two serial orders are valid: A books (B is refused) or A's hold expired first
    (A is told, B holds)."""
    ttl = timedelta(seconds=S.hold_ttl_seconds)
    for run in range(RUNS):
        path = fresh_db(run)
        a = option_for(path, "SHPR001", SLOT)
        b = option_for(path, "SHPR002", SLOT)
        conn = connect(path)
        try:
            held = capacity.hold_option(
                conn, a, key="a", thread_id=None, clock=FixedClock(SNAPSHOT_TS), settings=S
            )
        finally:
            conn.close()
        assert held.outcome is HoldOutcome.HELD
        before = FixedClock(SNAPSHOT_TS + ttl - timedelta(seconds=1))
        at_ttl = FixedClock(SNAPSHOT_TS + ttl)
        elapsed = timed()
        ra, rb = race(path, [confirm_job(held.hold_id, "ca", before), hold_job(b, "hb", at_ttl)])
        bad = violations(path)
        order = f"A:{ra.outcome}/B:{rb.outcome}"
        integrity_report.record(
            "expiry_during_confirm",
            threads=2,
            outcomes=Counter([order]),
            conflicts=len(bad),
            seconds=elapsed(),
            note="A confirms at TTL-1s while B holds the same slot at TTL",
        )
        assert bad == []
        assert (ra.outcome, rb.outcome) in {
            (ConfirmOutcome.CONFIRMED, HoldOutcome.TAKEN_BY_OTHER),
            (ConfirmOutcome.EXPIRED, HoldOutcome.HELD),
        }
