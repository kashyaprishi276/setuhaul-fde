"""setuhaul.analytics on the 4 Aug seed at 10:15 (round 3 WP2). Expected values come from the
research run (docs/ui/round3/analytics/query-results.txt on research-3-analytics), re-verified
against a fresh working copy. Every metric names its source; recorded figures say so."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from setuhaul import analytics, capacity, repo
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import ConfirmOutcome, HoldOutcome, Verdict
from setuhaul.domain.eta import estimate_eta
from setuhaul.domain.feasibility import evaluate_options

pytestmark = pytest.mark.integration

S = Settings.from_env({})
RESULTS = REPO_ROOT / "eval" / "results"
TABLES = (
    "holds",
    "slot_claims",
    "appointments",
    "idempotency",
    "chat_messages",
    "thread_state",
    "handoffs",
)


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def book(conn: sqlite3.Connection, shipment_id: str, slot_id: str) -> str:
    """Hold then confirm through capacity.py exactly as the service does."""
    clk = FixedClock(SNAPSHOT_TS)
    now = clk.now()
    ctx = repo.load_shipment_context(conn, shipment_id)
    eta = estimate_eta(ctx, None, repo.latest_eta_update(conn, shipment_id), now, S)
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, now)
    opt = next(o for o in evaluate_options(ctx, eta, snap, now, S) if o.slot_ids[0] == slot_id)
    assert opt.verdict is Verdict.FEASIBLE
    h = capacity.hold_option(conn, opt, key="wp2-h", thread_id=None, clock=clk, settings=S)
    assert h.outcome is HoldOutcome.HELD
    c = capacity.confirm_hold(conn, h.hold_id, key="wp2-c", clock=clk, settings=S)
    assert c.outcome is ConfirmOutcome.CONFIRMED
    return c.appointment_id


@pytest.fixture
def ov(working_db):
    return analytics.overview(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)


@pytest.fixture
def integ(working_db):
    return analytics.integrity(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)


def m(payload, name):
    return payload["metrics"][name]


# ------------------------------------------------------------- shape: every number has a source


@pytest.mark.parametrize("screen", ["overview", "integrity"])
def test_every_metric_names_its_source_and_kind(working_db, screen):
    fn = getattr(analytics, screen)
    body = fn(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)
    assert body["screen"] == screen
    assert body["as_of"] == "2026-08-04T10:15:00+05:30"
    assert body["metrics"]
    for name, metric in body["metrics"].items():
        assert metric["source"], name
        assert metric["kind"] in {"live", "recorded"}, name
        assert metric["label"], name
        if metric["kind"] == "recorded":
            assert metric["source"].startswith("eval/results/"), name
            assert "recorded run" in metric["label_kind"], name
    for name, sql in body["queries"].items():
        assert sql.lstrip().upper().startswith(("SELECT", "WITH")), name
    json.dumps(body)  # the routes return it as JSON


def test_all_sql_is_select_only():
    assert analytics.QUERIES
    for name, sql in analytics.QUERIES.items():
        head = sql.lstrip().upper()
        assert head.startswith(("SELECT", "WITH")), name
        for word in ("INSERT ", "UPDATE ", "DELETE ", "REPLACE ", "DROP ", "CREATE "):
            assert word not in head, (name, word)


# ------------------------------------------------------------------ overview at 10:15


def test_double_bookings_live_0_of_15_claims_and_recorded_0_of_335(ov):
    live = m(ov, "double_bookings_live")
    assert live["value"] == 0 and live["active_claims"] == 15 and live["kind"] == "live"
    rec = m(ov, "double_bookings_recorded")
    assert (rec["value"], rec["denominator"], rec["kind"]) == (0, 335, "recorded")
    assert rec["source"] == "eval/results/integrity.json"


def test_exceptions_9_plus_exc009_duplicate(ov):
    exc = m(ov, "exceptions_today")
    assert (exc["value"], exc["duplicates_caught"]) == (9, 1)
    assert ov["series"]["exception_status"] == [
        {"status": "NEEDS_INFORMATION", "n": 4},
        {"status": "OPEN", "n": 2},
        {"status": "WAITING_CONFIRMATION", "n": 2},
        {"status": "ESCALATED", "n": 1},
    ]


def test_running_late_13_of_18_avg_40_and_7_past_grace(ov):
    late = m(ov, "running_late")
    assert (late["value"], late["denominator"], late["avg_slip_min"]) == (13, 18, 40)
    # SHP1016 90, SHP1012 85, SHP1014 70, SHP1006/1013/1015 60, SHP1004 35. SHP1017's 30-min slip
    # (30.000000223517 from julianday) is NOT past the 30-min grace once rounded.
    assert late["past_grace"] == 7
    assert "SHP1017" not in late["past_grace_ids"]
    assert late["past_grace_ids"] == [
        "SHP1016",
        "SHP1012",
        "SHP1014",
        "SHP1006",
        "SHP1013",
        "SHP1015",
        "SHP1004",
    ]


def test_three_trucks_stuck_in_yard_against_47_free_slots(ov):
    stuck = m(ov, "stuck_in_yard")
    assert (stuck["value"], stuck["denominator"], stuck["longest_min"]) == (3, 3, 115)
    rows = [r for r in ov["series"]["attention"] if r["kind"] == "yard"]
    got = [(r["shipment_id"], r["waited_min"], r["gate_in"], r["booked_start"]) for r in rows]
    assert got == [
        ("SHP1003", 115, "08:20", "09:00"),
        ("SHP1005", 70, "09:05", "09:00"),
        ("SHP1004", 50, "09:25", "09:00"),
    ]
    by_id = {r["shipment_id"]: r for r in rows}
    assert by_id["SHP1003"]["queue_state"] == "WAITING_EARLY"
    assert by_id["SHP1005"]["queue_state"] == "WAITING_DOCK_UNAVAILABLE"
    assert by_id["SHP1005"]["dock_code"] == "D3"
    assert by_id["SHP1005"]["outage"] == "BREAKDOWN"  # DEVT001, D3 leveller
    free = m(ov, "free_usable_slots")
    assert (free["value"], free["denominator"], free["booked"]) == (47, 56, 9)
    assert free["utilisation"] == 0.1607
    assert free["window"] == ["2026-08-04T10:15:00+05:30", "2026-08-04T22:00:00+05:30"]


def test_settled_without_a_person_live_0_and_recorded_9_of_10(ov):
    live = m(ov, "settled_without_person_live")
    assert (live["value"], live["denominator"], live["threads"]) == (0, 0, 0)
    rec = m(ov, "settled_without_person_recorded")
    assert (rec["value"], rec["denominator"], rec["threads"]) == (9, 10, 13)
    assert rec["source"] == "eval/results/metrics.json"


def test_no_open_handoffs_on_the_seed(ov):
    assert m(ov, "open_handoffs")["value"] == 0
    assert [r for r in ov["series"]["attention"] if r["kind"] == "handoff"] == []


# ------------------------------------------------------------------ integrity at 10:15


def test_integrity_recorded_races(integ):
    rec = m(integ, "double_bookings_recorded")
    assert (rec["value"], rec["denominator"]) == (0, 335)
    assert m(integ, "invariants_recorded")["value"] == 7
    assert m(integ, "invariants_recorded")["denominator"] == 7
    retry = m(integ, "retries_second_booking_recorded")
    assert (retry["value"], retry["denominator"], retry["requests_per_run"]) == (0, 25, 21)
    races = {r["name"]: r for r in integ["series"]["races"]}
    assert set(races) == {
        "one_slot_50_drivers",
        "one_slot_10_drivers",
        "multi_slot_vs_single_slots",
        "expiry_during_confirm",
        "retries_and_duplicates",
    }
    assert sum(r["runs"] for r in races.values()) == 335
    assert all(r["conflicts"] == 0 for r in races.values())
    assert races["one_slot_50_drivers"]["outcomes"] == {
        "confirm:CONFIRMED": 10,
        "hold:TAKEN_BY_OTHER": 490,
    }
    assert integ["recorded"]["integrity"]["generated_at"] == "2026-11-24T18:27:36+05:30"


def test_integrity_live_seven_invariants_hold(integ):
    live = m(integ, "invariants_live")
    assert (live["value"], live["denominator"]) == (7, 7)
    names = [i["name"] for i in integ["series"]["invariants_live"]]
    assert len(names) == 7 and len(set(names)) == 7
    assert all(i["violations"] == 0 and i["holds"] for i in integ["series"]["invariants_live"])
    assert m(integ, "double_bookings_live")["value"] == 0
    assert m(integ, "retries_second_booking_live")["value"] == 0


def test_integrity_seed_rule_breaks_apt1014a_and_claims(integ):
    prev = m(integ, "previous_assistant_rule_breaks")
    assert (prev["value"], prev["denominator"]) == (1, 2)
    assert prev["details"] == [
        {
            "appointment_id": "APT1014A",
            "shipment_id": "SHP1014",
            "reasons": ["OVERWEIGHT", "NEXT_SLOT_UNAVAILABLE"],
        }
    ]
    ours = m(integ, "our_rule_breaks")
    assert (ours["value"], ours["denominator"]) == (0, 0)
    claims = m(integ, "active_claims")
    assert (claims["value"], claims["bookings"], claims["holds"], claims["overrun"]) == (
        15,
        15,
        0,
        1,
    )


def test_integrity_duplicates_caught_msg015_and_exc009(integ):
    dups = integ["series"]["duplicates_seed"]
    assert {"id": "MSG015", "of": "MSG001", "kind": "message"} in dups
    assert {"id": "EXC009", "of": "EXC001", "kind": "exception"} in dups
    assert m(integ, "resends_caught_live")["value"] == 0


# ---------------------------------------------------------- live: numbers move after a booking


def test_booking_moves_the_numbers_and_double_bookings_stay_0(working_db):
    before_ov = analytics.overview(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)
    appointment = book(working_db, "SHP1006", "SLOT-JAI-019")  # D2 12:00
    ov = analytics.overview(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)
    integ = analytics.integrity(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)

    b, a = m(before_ov, "free_usable_slots"), m(ov, "free_usable_slots")
    assert (a["booked"], a["denominator"], a["value"]) == (b["booked"] + 1, 56, b["value"] - 1)
    assert a["utilisation"] == round(10 / 56, 4)
    assert m(ov, "double_bookings_live")["value"] == 0
    assert m(integ, "double_bookings_live")["value"] == 0
    assert m(integ, "invariants_live")["value"] == 7
    ours = m(integ, "our_rule_breaks")
    assert (ours["value"], ours["denominator"]) == (0, 1)
    assert m(integ, "retries_second_booking_live")["value"] == 0
    assert appointment


# ------------------------------------------------------------------ read-only, clock, missing files


def test_functions_write_nothing(working_db):
    before = counts(working_db)
    total = working_db.total_changes
    for _ in range(5):
        analytics.overview(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)
        analytics.integrity(working_db, SNAPSHOT_TS, S, results_dir=RESULTS)
    assert counts(working_db) == before
    assert working_db.total_changes == total
    assert not working_db.in_transaction


def test_later_clock_shrinks_the_usable_window(working_db):
    later = SNAPSHOT_TS.replace(hour=13, minute=5)
    free = m(analytics.overview(working_db, later, S, results_dir=RESULTS), "free_usable_slots")
    assert free["window"][0] == "2026-08-04T13:05:00+05:30"
    assert free["denominator"] < 56


def test_missing_recorded_files_degrade_to_null(working_db, tmp_path):
    empty = tmp_path / "results"
    empty.mkdir()
    ov = analytics.overview(working_db, SNAPSHOT_TS, S, results_dir=empty)
    integ = analytics.integrity(working_db, SNAPSHOT_TS, S, results_dir=empty)
    assert m(ov, "double_bookings_recorded")["value"] is None
    assert m(ov, "settled_without_person_recorded")["value"] is None
    assert m(integ, "double_bookings_recorded")["value"] is None
    assert integ["series"]["races"] == []
    assert integ["recorded"]["integrity"]["available"] is False
    assert m(integ, "invariants_live")["value"] == 7  # live part still works


def test_results_dir_copy_is_read_not_written(working_db, tmp_path):
    copy = tmp_path / "r"
    copy.mkdir()
    for name in ("integrity.json", "metrics.json"):
        shutil.copy(RESULTS / name, copy / name)
    stamp = {p.name: p.stat().st_mtime_ns for p in copy.iterdir()}
    analytics.integrity(working_db, SNAPSHOT_TS, S, results_dir=copy)
    analytics.overview(working_db, SNAPSHOT_TS, S, results_dir=copy)
    assert {p.name: p.stat().st_mtime_ns for p in Path(copy).iterdir()} == stamp


# ------------------------------------------------------------- human review figures (D26, D27)


def _case(conn, shipment_id: str, when) -> str:
    from setuhaul import escalation
    from setuhaul.contracts import EscalationReason

    rec = escalation.escalate(
        conn,
        EscalationReason.NO_FEASIBLE_SLOT,
        key=f"an:{shipment_id}",
        clock=FixedClock(when),
        thread_id=None,
        ctx=repo.load_shipment_context(conn, shipment_id),
        facts=None,
        options_tried=[],
        needs_approval=[],
    )
    return rec.handoff_id


def test_cases_the_agent_closes_are_not_counted_as_human_reviews(working_db):
    from datetime import timedelta

    from setuhaul import casework
    from setuhaul.web import cases

    t0 = SNAPSHOT_TS
    by_person = _case(working_db, "SHP1006", t0)
    by_agent = _case(working_db, "SHP1013", t0)
    later = FixedClock(t0 + timedelta(minutes=10))
    casework.run(working_db, "take", by_person, "DESK", {}, "an-take-0001", later, S)
    casework.run(
        working_db,
        "resolve",
        by_person,
        "DESK",
        {"outcome": "DRIVER_WILL_CALL"},
        "an-resolve-01",
        FixedClock(t0 + timedelta(minutes=20)),
        S,
    )
    assert casework.agent_close(
        working_db,
        by_agent,
        key="an-agent",
        note="driver sent new details",
        now=t0 + timedelta(minutes=2),
    )

    ov = analytics.overview(working_db, t0 + timedelta(minutes=30), S, results_dir=RESULTS)
    assert m(ov, "review_resolved")["value"] == 1
    assert m(ov, "review_open")["value"] == 0
    assert m(ov, "review_pickup_min")["value"] == 10 and m(ov, "review_pickup_min")["cases"] == 1
    assert m(ov, "review_resolve_min")["value"] == 20
    assert m(ov, "review_resolve_min")["cases"] == 1
    assert m(ov, "review_agent_closed")["value"] == 1
    assert {o["outcome"] for o in ov["series"]["review_outcomes"]} == {"DRIVER_WILL_CALL"}

    q = cases.queue(working_db, t0 + timedelta(minutes=30), tab="resolved")
    assert q["kpis"]["picked_up"] == 1 and q["kpis"]["median_pickup_min"] == 10
    agent_row = next(c for c in q["cases"] if c["handoff_id"] == by_agent)
    assert agent_row["resolution"]["resolved_by_name"] == "the SetuHaul agent"
