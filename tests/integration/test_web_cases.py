"""Human review /cases (round 6 WP8, D26), checkpoint 1: the read-only queue and case view.

The queue lists every hand-off (handoffs, migration 001) with its review state (handoffs.taken_by,
case_resolutions and case_actions, migration 004): URGENT first, then oldest, with whole waiting
minutes. The case view shows the trip card, the hand-off record, the chat (same visibility rule as
/timeline) and the slots ranked by code (domain/review.rank_slots over
domain/feasibility.evaluate_options, the lens's own inputs), re-run for a typed ETA. Nothing here
writes: every GET leaves every table's row count as it was.

Seed IDs: SHP1015 / DRV015 Mohammed Salim (chilled dairy, REEFER, ETA 18:30, VEH005 PB10RF4105;
D5 is the only reefer dock and DEVT002 blocks it 18:00-22:00), SHP1006 / DRV006 Manoj Sharma
(STANDARD, ETA 11:20), SHP1016 / DRV007 Nitin Patil (HEAVY 31 t, only D6 takes it), SHP1013 /
DRV013 Kailash Gurjar. Contacts: CON003 Anita Joshi (shift manager, FAC-JAI-01), CON005 is a vacant
position (never a reviewer). Now = SNAPSHOT_TS 10:15 unless a test says EVENING_TS 16:30."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from starlette.testclient import TestClient

from setuhaul import db, escalation, repo
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import EVENING_TS, SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, EscalationReason, ToolChoice
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

ALL_TABLES = (
    "handoffs",
    "case_actions",
    "case_resolutions",
    "holds",
    "slot_claims",
    "appointments",
    "idempotency",
    "chat_messages",
    "chat_threads",
    "thread_state",
    "shipment_events",
)


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def make_client(settings, clock=None, llm=None):
    app = create_app(
        settings, clock=clock or FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


def at(hhmm: str, day: datetime = SNAPSHOT_TS) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def escalate(settings, shipment_id, reason, when, key=None, thread_id=None):
    """A hand-off exactly as the agent writes it (escalation.escalate), at clock time `when`."""
    conn = db.connect(settings.working_db)
    try:
        ctx = repo.load_shipment_context(conn, shipment_id) if shipment_id else None
        rec = escalation.escalate(
            conn,
            reason,
            key=key or f"test:{shipment_id}:{reason.value}:{when:%H%M}",
            clock=FixedClock(when),
            thread_id=thread_id,
            ctx=ctx,
            facts=None,
            options_tried=[],
            needs_approval=[],
        )
    finally:
        conn.close()
    return rec.handoff_id


def sql(settings, statement, args=()):
    conn = db.connect(settings.working_db)
    try:
        with db.transaction(conn):
            conn.execute(statement, args)
    finally:
        conn.close()


def counts(settings):
    conn = sqlite3.connect(settings.working_db)
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ALL_TABLES}
    finally:
        conn.close()


def queue(c, **params):
    r = c.get("/api/cases", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def case(c, handoff_id, **params):
    r = c.get(f"/api/cases/{handoff_id}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def three_cases(settings):
    """09:40 SHP1013 DRIVER_REQUEST (NORMAL), 09:50 SHP1015 PERISHABLE_URGENT (URGENT),
    10:00 SHP1006 NO_FEASIBLE_SLOT (NORMAL)."""
    return {
        "SHP1013": escalate(settings, "SHP1013", EscalationReason.DRIVER_REQUEST, at("09:40")),
        "SHP1015": escalate(settings, "SHP1015", EscalationReason.PERISHABLE_URGENT, at("09:50")),
        "SHP1006": escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00")),
    }


# --------------------------------------------------------------------------- the page


def test_cases_page_is_a_portal_app_with_its_own_colour(settings):
    with make_client(settings) as c:
        html = c.get("/cases").text
        js = c.get("/static/js/shell.js").text
        css = c.get("/static/portal.css").text
        page_js = c.get("/static/js/cases.js")
    assert html.startswith("<!DOCTYPE html>")
    assert '<body data-app="cases">' in html and 'id="main"' in html
    scripts = re.findall(r'<script src="([^"]+)"', html)
    assert scripts[0] == "/static/js/shell.js" and "/static/js/cases.js" in scripts
    for el in ('id="kpis"', 'id="queue"', 'id="case"', 'id="reviewer"', 'data-tab="open"'):
        assert el in html, el
    assert "href: '/cases'" in js and "var(--c-cases)" in js
    assert "--c-cases:" in css and 'body[data-app="cases"]' in css
    assert page_js.status_code == 200
    # the page polls; it never computes a verdict or a time itself
    assert "SH.Poller" in page_js.text and "Date.now()" not in page_js.text


# --------------------------------------------------------------------------- the queue


def test_fresh_copy_has_an_empty_queue_and_named_reviewers(settings):
    with make_client(settings) as c:
        body = queue(c)
    assert body["cases"] == [] and body["tab"] == "open"
    k = body["kpis"]
    assert (k["open"], k["urgent"], k["taken_by_me"], k["resolved_today"]) == (0, 0, 0, 0)
    assert k["median_pickup_min"] is None
    ids = [r["id"] for r in body["reviewers"]]
    assert "CON003" in ids and "DESK" in ids and "CON005" not in ids  # CON005: Vacant Position
    anita = next(r for r in body["reviewers"] if r["id"] == "CON003")
    assert anita["name"] == "Anita Joshi" and anita["role"] == "Shift manager"


def test_queue_urgent_first_then_oldest_with_waiting_minutes(settings):
    with make_client(settings) as c:
        ids = three_cases(settings)
        body = queue(c)
    rows = body["cases"]
    assert [r["shipment_id"] for r in rows] == ["SHP1015", "SHP1013", "SHP1006"]
    assert [r["urgency"] for r in rows] == ["URGENT", "NORMAL", "NORMAL"]
    assert [r["waiting_min"] for r in rows] == [25, 35, 15]  # now 10:15
    first = rows[0]
    assert first["handoff_id"] == ids["SHP1015"]
    assert first["reason_code"] == "PERISHABLE_URGENT"
    assert first["reason_text"] == "Perishable load, no slot fits"
    assert first["driver"] == {"driver_id": "DRV015", "name": "Mohammed Salim"}
    assert first["facility"]["facility_id"] == "FAC-JAI-01"
    assert first["status"] == "OPEN" and first["taken_by"] is None
    assert rows[1]["reason_text"] == "Driver asked for a person"
    assert body["kpis"]["open"] == 3 and body["kpis"]["urgent"] == 1
    assert body["tabs"] == {"open": 3, "mine": 0, "resolved": 0}


def test_mine_resolved_and_the_kpis_read_the_review_state(settings):
    # The writes are checkpoint 2; here the rows are put in place by hand to prove the reads.
    with make_client(settings) as c:
        ids = three_cases(settings)
        sql(
            settings,
            "UPDATE handoffs SET taken_by = 'CON003', taken_at = ? WHERE handoff_id = ?",
            (at("10:05").isoformat(), ids["SHP1015"]),
        )
        sql(
            settings,
            "UPDATE handoffs SET taken_by = 'CON001', taken_at = ? WHERE handoff_id = ?",
            (at("09:50").isoformat(), ids["SHP1013"]),
        )
        for n, (hid, actor, action, when) in enumerate(
            [
                (ids["SHP1015"], "CON003", "TAKE", "10:05"),  # 15 min after 09:50
                (ids["SHP1013"], "CON001", "TAKE", "09:50"),  # 10 min after 09:40
                (ids["SHP1013"], "CON001", "RESOLVE", "10:10"),
            ]
        ):
            sql(
                settings,
                "INSERT INTO case_actions (action_id, handoff_id, actor, action, payload_json, "
                "result_json, idempotency_key, request_hash, created_at) "
                "VALUES (?, ?, ?, ?, '{}', '{}', ?, 'h', ?)",
                (f"CA-{n}", hid, actor, action, f"k-{n}", at(when).isoformat()),
            )
        sql(
            settings,
            "INSERT INTO case_resolutions (handoff_id, outcome, note, resolved_by, resolved_at, "
            "action_id) VALUES (?, 'DRIVER_WILL_CALL', 'He will call the gate.', 'CON001', ?, "
            "'CA-2')",
            (ids["SHP1013"], at("10:10").isoformat()),
        )
        open_ = queue(c, reviewer="CON003")
        mine = queue(c, tab="mine", reviewer="CON003")
        done = queue(c, tab="resolved", reviewer="CON003")

    assert [r["shipment_id"] for r in open_["cases"]] == ["SHP1015", "SHP1006"]
    taken = open_["cases"][0]
    assert taken["status"] == "TAKEN" and taken["taken_by"] == "CON003"
    assert taken["taken_by_name"] == "Anita Joshi"
    assert [r["shipment_id"] for r in mine["cases"]] == ["SHP1015"]
    (r,) = done["cases"]
    assert r["shipment_id"] == "SHP1013" and r["status"] == "RESOLVED"
    assert r["resolution"]["outcome"] == "DRIVER_WILL_CALL"
    assert r["resolution"]["resolved_by_name"] == "Neha Bansal"
    assert r["resolution"]["minutes_to_resolve"] == 30  # 09:40 -> 10:10
    k = open_["kpis"]
    assert (k["open"], k["urgent"], k["taken_by_me"], k["resolved_today"]) == (2, 1, 1, 1)
    assert k["median_pickup_min"] == 13  # median of 15 and 10 = 12.5, rounded half up
    assert open_["tabs"] == {"open": 2, "mine": 1, "resolved": 1}


def test_queue_refuses_an_unknown_reviewer_or_tab(settings):
    with make_client(settings) as c:
        assert c.get("/api/cases", params={"reviewer": "CON005"}).status_code == 422
        assert c.get("/api/cases", params={"reviewer": "nobody"}).status_code == 422
        assert c.get("/api/cases", params={"tab": "all"}).status_code == 422
        assert c.get("/api/cases", params={"tab": "mine"}).status_code == 422  # whose?


def test_count_for_the_sidebar_badge(settings):
    with make_client(settings) as c:
        assert c.get("/api/cases/count").json()["open"] == 0
        three_cases(settings)
        body = c.get("/api/cases/count").json()
    assert body["open"] == 3 and body["urgent"] == 1 and body["unassigned"] == 3


# --------------------------------------------------------------------------- the case view


def test_case_view_trip_card_and_handoff_record(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1015", EscalationReason.PERISHABLE_URGENT, at("09:50"))
        body = case(c, hid)
    assert body["case"]["handoff_id"] == hid and body["case"]["urgency"] == "URGENT"
    trip = body["trip"]
    assert trip["shipment_id"] == "SHP1015"
    assert trip["driver"]["driver_id"] == "DRV015" and trip["driver"]["name"] == "Mohammed Salim"
    assert (
        trip["vehicle"]["registration"] == "PB10RF4105" and trip["vehicle"]["type"] == "REEFER_32"
    )
    assert trip["cargo"]["required_dock_type"] == "REEFER"
    assert trip["cargo"]["temperature_control_required"] is True
    assert trip["planned_eta"].startswith("2026-08-04T17:30")
    assert trip["latest_eta"].startswith("2026-08-04T18:30") and trip["delay_min"] == 60
    rec = body["record"]
    assert rec["reason_text"] == "Perishable load, no slot fits"
    assert "SHP1015" in rec["summary"] and rec["recommended_action"]
    # 09:50 is day shift: the shift manager is preferred (escalation._route)
    assert rec["recipient"]["contact_id"] == "CON003"
    assert rec["recipient"]["name"] == "Anita Joshi" and rec["delivery_status"] == "DELIVERED"
    assert body["history"] == []
    assert body["chat"]["thread_id"] is None and body["chat"]["messages"] == []


def test_shp1015_no_slot_fits_so_nothing_to_book_only_reason_counts(settings):
    # L6: evening, the only reefer dock D5 is under DEVT002 maintenance 18:00-22:00. The data gives
    # no NEEDS_APPROVAL slot either, so both lists are empty and the counts say why.
    with make_client(settings, FixedClock(EVENING_TS)) as c:
        hid = escalate(
            settings, "SHP1015", EscalationReason.PERISHABLE_URGENT, at("16:30", EVENING_TS)
        )
        body = case(c, hid)
    s = body["slots"]
    assert s["feasible"] == [] and s["needs_approval"] == []
    by = s["counts"]["by_reason"]
    for reason in ("REEFER_REQUIRED", "DOCK_UNAVAILABLE", "SLOT_BLOCKED"):
        assert by[reason] > 0, reason
    assert s["counts"]["feasible"] == 0 and s["counts"]["needs_approval"] == 0
    assert all(x["verdict"] == "INFEASIBLE" and x["reasons"] for x in s["infeasible"])
    assert all(x["reason_text"] for x in s["infeasible"])
    d5 = [x for x in s["infeasible"] if x["dock_code"] == "D5"]
    assert d5 and all("DOCK_UNAVAILABLE" in x["reasons"] for x in d5)


def test_shp1006_earliest_feasible_first_and_matching_dock_breaks_the_tie(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        body = case(c, hid)
    feas = body["slots"]["feasible"]
    # ETA 11:20 (ETA006): D2 12:00 and D5 12:00 both start first; the STANDARD dock comes first.
    assert [(x["dock_code"], x["start"][11:16]) for x in feas[:3]] == [
        ("D2", "12:00"),
        ("D5", "12:00"),
        ("D6", "12:30"),
    ]
    assert feas[0]["slot_id"] == "SLOT-JAI-019" and feas[0]["dock_match"] is True
    assert feas[1]["dock_type"] == "REEFER" and feas[1]["dock_match"] is False
    assert [x["rank"] for x in feas] == list(range(1, len(feas) + 1))
    starts = [x["start"] for x in feas]
    assert starts == sorted(starts)
    assert feas[0]["report_by"][11:16] == "11:50"  # code's gate-by time (D5: 10 min to the dock)
    assert body["slots"]["eta_used"]["time"] == "11:20"


def test_shp1016_heavy_load_only_d6_is_ever_feasible(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1016", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        body = case(c, hid)
    feas = body["slots"]["feasible"]
    assert feas and {x["dock_code"] for x in feas} == {"D6"}
    assert all(x["dock_match"] for x in feas)
    for x in body["slots"]["infeasible"]:
        if x["dock_code"] != "D6":
            assert "DOCK_TYPE_MISMATCH" in x["reasons"]


def test_eta_rerun_shows_needs_approval_with_codes_reasons(settings):
    # SHP1006 at the gate by 21:00: the 21:00 slots start after RULE005's 21:00 last new start.
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        body = case(c, hid, eta="21:00")
    s = body["slots"]
    assert s["feasible"] == []
    assert [x["slot_id"] for x in s["needs_approval"]] == [
        "SLOT-JAI-014",
        "SLOT-JAI-028",
        "SLOT-JAI-042",
        "SLOT-JAI-056",
    ]
    for x in s["needs_approval"]:
        assert x["verdict"] == "NEEDS_APPROVAL"
        assert x["approval_reasons"] == ["STARTS_AFTER_LAST_START"]
    assert s["eta_used"]["source"] == "what_if" and s["eta_used"]["time"] == "21:00"
    assert s["what_if"]["label"] == "WHAT-IF · NOTHING BOOKED"


def test_eta_rerun_refuses_a_bad_time(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        assert c.get(f"/api/cases/{hid}", params={"eta": "25:00"}).status_code == 422
        assert c.get(f"/api/cases/{hid}", params={"eta": "9pm"}).status_code == 422


def test_case_slots_are_the_lens_verdicts_unchanged(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        body = case(c, hid)
        lens = c.get("/api/feasibility", params={"shipment_id": "SHP1006"}).json()
    s = body["slots"]
    got = {
        (x["slot_id"], x["verdict"], tuple(x["reasons"]))
        for x in (*s["feasible"], *s["needs_approval"], *s["infeasible"])
    }
    want = {
        (x["slot_id"], x["verdict"], tuple(x["reasons"])) for x in lens["slots"] if not x["past"]
    }
    assert got == want
    assert s["counts"]["past"] == lens["counts"]["past"]
    assert s["counts"]["by_reason"] == lens["counts"]["by_reason"]


def test_case_without_a_shipment_has_no_trip_and_no_slots(settings):
    with make_client(settings) as c:
        hid = escalate(settings, None, EscalationReason.SHIPMENT_UNRESOLVED, at("10:00"))
        body = case(c, hid)
        row = queue(c)["cases"][0]
    assert body["trip"] is None and body["slots"] is None
    assert body["record"]["reason_text"] == "Could not tell which shipment"
    assert row["shipment_id"] is None and row["driver"] is None
    # no on-duty contact without a facility: the ops queue has it (A22, A30)
    assert body["record"]["delivery_status"] == "OPS_QUEUE"


def test_unknown_case_is_404(settings):
    with make_client(settings) as c:
        assert c.get("/api/cases/HO-NOPE").status_code == 404


# --------------------------------------------------------------------------- live flow (read side)


def l6_llm() -> FakeLLM:
    return FakeLLM(
        facts=[DriverFacts(eta_time="06:30", delay_reason="TRAFFIC", intent="REPORT_DELAY")],
        choices=[ToolChoice(action="identify_shipment"), ToolChoice(action="search_options")],
    )


def test_drv015_escalation_arrives_in_the_queue_with_its_chat(settings):
    # DRV015 tells the assistant the reefer is late (L6); code escalates PERISHABLE_URGENT and the
    # case is in the queue on the next poll, chat included, for the same browser session.
    with make_client(settings, FixedClock(EVENING_TS), l6_llm()) as c:
        r = c.post(
            "/api/chat",
            json={
                "driver_id": "DRV015",
                "text": "Evening traffic. ETA 6:30. Can the reefer unload tonight?",
                "client_msg_id": "m-cases-0001",
            },
        )
        assert r.status_code == 200 and r.json()["state"] == "ESCALATED"
        thread_id = r.json()["thread_id"]
        rows = queue(c)["cases"]
        assert [x["shipment_id"] for x in rows] == ["SHP1015"]
        assert rows[0]["reason_code"] == "PERISHABLE_URGENT" and rows[0]["urgency"] == "URGENT"
        mine = case(c, rows[0]["handoff_id"])
        # another browser session sees the case and code's facts, not the driver's words
        c.cookies.clear()
        c.cookies.set("sh_sid", "f" * 32)
        other = case(c, rows[0]["handoff_id"])

    chat = mine["chat"]
    assert chat["thread_id"] == thread_id and chat["visible"] is True
    senders = [m["sender"] for m in chat["messages"]]
    assert senders == ["DRIVER", "AGENT"]
    assert chat["messages"][0]["text"].startswith("Evening traffic")
    assert chat["messages"][0]["label"] == "Mohammed Salim"
    assert chat["messages"][1]["label"] == "Assistant"
    assert other["chat"]["visible"] is False
    assert all(
        m["hidden"] and "another demo session" in m["text"] for m in other["chat"]["messages"]
    )
    assert other["record"]["summary"] == mine["record"]["summary"]
    assert mine["slots"]["feasible"] == [] and mine["slots"]["eta_used"]["source"] == "thread"


# --------------------------------------------------------------------------- read-only


def test_every_cases_read_leaves_every_table_unchanged(settings):
    with make_client(settings) as c:
        ids = three_cases(settings)
        before = counts(settings)
        c.get("/cases")
        queue(c)
        queue(c, tab="resolved", reviewer="CON003")
        c.get("/api/cases/count")
        for hid in ids.values():
            case(c, hid)
            case(c, hid, eta="21:00")
        after = counts(settings)
    assert before == after
    assert before["handoffs"] == 3 and before["case_actions"] == 0


def test_waiting_minutes_follow_the_clock(settings):
    clk = FixedClock(SNAPSHOT_TS)
    with make_client(settings, clk) as c:
        escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        assert queue(c)["cases"][0]["waiting_min"] == 15
        clk.advance(timedelta(minutes=7, seconds=30))
        assert queue(c)["cases"][0]["waiting_min"] == 22
