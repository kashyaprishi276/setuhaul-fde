"""GET /api/timeline (WP4, feature #2): one booking or hand-off replayed from stored rows, to the
second. Built after the fact from the D14 traces (idempotency msg:*), chat_messages, holds,
slot_claims, appointments and handoffs. Every event is tagged Driver / AI / Code / Database /
Person; AI events are only reads and picks, every decision is Code or Database. Read-only."""

import re
import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import EVENING_TS, SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ToolChoice
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

TAGS = {"Driver", "AI", "Code", "Database", "Person"}
DECISION_KINDS = {"tool_verdict", "hold", "claim", "appointment", "handoff", "reply_check"}
READ_ONLY_TABLES = (
    "holds",
    "slot_claims",
    "appointments",
    "idempotency",
    "chat_messages",
    "thread_state",
    "handoffs",
)
HHMMSS = re.compile(r"^\d{2}:\d{2}:\d{2}$")


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def drv006_booking_llm() -> FakeLLM:
    # DRV006 / SHP1006 (THR001's words): ETA 11:20, wants a slot after 12. Option 1 is D2 12:00
    # (SLOT-JAI-019); then "1", then "YES".
    return FakeLLM(
        facts=[
            DriverFacts(
                eta_time="11:20",
                delay_reason="TRAFFIC",
                earliest_wanted="12:00",
                intent="ASK_OPTIONS",
            ),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
            DriverFacts(intent="CONFIRM"),
        ],
        choices=[
            ToolChoice(action="identify_shipment"),
            ToolChoice(action="search_options"),
            ToolChoice(action="hold_option", arguments={"option": 1}),
            ToolChoice(action="confirm_hold"),
        ],
    )


def make_client(settings, llm=None, clock=None):
    app = create_app(
        settings,
        clock=clock or FixedClock(SNAPSHOT_TS),
        llm_factory=lambda s: llm or FakeLLM(),
    )
    return TestClient(app)


def say(c, driver, text, mid):
    r = c.post("/api/chat", json={"driver_id": driver, "text": text, "client_msg_id": mid})
    assert r.status_code == 200, r.text
    return r.json()


def timeline(c, **params):
    r = c.get("/api/timeline", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def table_counts(path):
    conn = sqlite3.connect(path)
    try:
        return {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in READ_ONLY_TABLES
        }
    finally:
        conn.close()


def book_shp1006(c, clk):
    """Three turns, a few seconds apart, ending in a booking on SLOT-JAI-019 (D2 12:00)."""
    shown = say(
        c,
        "DRV006",
        "Traffic after Shahpura. Reaching around 11:20. Any slot after 12?",
        "m-tl-0001",
    )
    assert shown["state"] == "OPTIONS_SHOWN"
    clk.advance(timedelta(seconds=29))
    held = say(c, "DRV006", "1", "m-tl-0002")
    assert held["state"] == "HELD" and held["trace"]["outcome"]["slot_id"] == "SLOT-JAI-019"
    clk.advance(timedelta(seconds=17))
    booked = say(c, "DRV006", "YES", "m-tl-0003")
    assert booked["state"] == "CONFIRMED"
    return booked


def conversation(events):
    return [e for e in events if e["source"] == "conversation"]


def test_fresh_drv006_booking_lists_every_step_in_order_with_tags(settings):
    clk = FixedClock(SNAPSHOT_TS)
    with make_client(settings, drv006_booking_llm(), clk) as c:
        book_shp1006(c, clk)
        body = timeline(c, shipment_id="SHP1006")
        conn = sqlite3.connect(settings.working_db)
        apt = conn.execute(
            "SELECT appointment_id FROM appointments WHERE shipment_id = 'SHP1006' "
            "AND booking_source = 'DRIVER_CHAT' AND appointment_status = 'CONFIRMED'"
        ).fetchone()[0]
        conn.close()

    assert body["shipment_id"] == "SHP1006" and body["driver_id"] == "DRV006"
    assert body["seed_only"] is False
    ev = body["events"]
    assert all(e["tag"] in TAGS for e in ev)
    assert all(HHMMSS.match(e["time"]) for e in ev)
    assert [e["n"] for e in ev] == list(range(1, len(ev) + 1))

    convo = [(e["tag"], e["kind"]) for e in conversation(ev)]
    turn = [("Driver", "driver_message"), ("AI", "extraction")]
    reply = [("AI", "reply"), ("Code", "reply_check")]
    pick = ("AI", "tool_pick")
    verdict = ("Code", "tool_verdict")
    assert convo == (
        # 10:15:00 "Reaching around 11:20. Any slot after 12?"
        turn
        + [pick, verdict, pick, verdict]
        + reply
        # 10:15:29 "1": hold row + its HOLD claim on SLOT-JAI-019
        + turn
        + [pick, verdict, ("Database", "hold"), ("Database", "claim")]
        + reply
        # 10:15:46 "YES": the seed APT1006 and its claim are cancelled, the new appointment is
        # written, the claim turns HOLD -> BOOKING and the hold is CONFIRMED, in one transaction.
        + turn
        + [pick, verdict]
        + [("Database", "appointment"), ("Database", "claim")]
        + [("Database", "appointment"), ("Database", "claim"), ("Database", "hold")]
        + reply
    )

    times = [e["time"] for e in conversation(ev)]
    assert times[0] == "10:15:00" and times[-1] == "10:15:46"
    assert times == sorted(times)
    assert [e["ts"] for e in ev] == sorted(e["ts"] for e in ev)  # one clock, +05:30 throughout

    picks = [e for e in ev if e["kind"] == "tool_pick"]
    assert [e["tool"] for e in picks] == [
        "identify_shipment",
        "search_options",
        "hold_option",
        "confirm_hold",
    ]
    assert all(e["tag"] == "AI" for e in picks)
    # Every decision is Code or Database; the model only reads and picks.
    assert all(e["tag"] in {"Code", "Database"} for e in ev if e["kind"] in DECISION_KINDS)

    texts = " | ".join(e["text"] for e in conversation(ev))
    assert "Reaching around 11:20" in texts  # the driver's own words, from chat_messages
    assert "ETA 11:20" in texts  # the extraction
    hold = next(e for e in ev if e["kind"] == "hold" and "ACTIVE" in e["text"])
    assert "SLOT-JAI-019" in hold["text"] and "10:20:29" in hold["text"]  # 5-min TTL, D6
    assert any(r.startswith("holds HLD-") for r in hold["rows"])
    booked = [e for e in ev if e["text"].startswith(f"Appointment {apt} CONFIRMED")]
    assert len(booked) == 1 and "SLOT-JAI-019 (D2 12:00)" in booked[0]["text"]
    assert f"appointments {apt}" in booked[0]["rows"]
    assert any("APT1006" in e["text"] and "CANCELLED" in e["text"] for e in ev)
    confirm = next(e for e in ev if e["kind"] == "tool_verdict" and e["tool"] == "confirm_hold")
    assert "re-checked" in confirm["text"].lower()
    checks = [e for e in ev if e["kind"] == "reply_check"]
    assert len(checks) == 3 and all("passed" in e["text"] for e in checks)

    # Seed history comes first and is labelled: APT1006 booked by the planner on 1 Aug.
    seed = [e for e in ev if e["source"] == "seed"]
    assert seed and seed[0]["day"] == "2026-08-01"
    assert any("APT1006" in e["text"] for e in seed)
    assert ev.index(seed[0]) < ev.index(conversation(ev)[0])


def test_appointment_scope_ends_at_the_booking(settings):
    clk = FixedClock(SNAPSHOT_TS)
    with make_client(settings, drv006_booking_llm(), clk) as c:
        book_shp1006(c, clk)
        conn = sqlite3.connect(settings.working_db)
        apt = conn.execute(
            "SELECT appointment_id FROM appointments WHERE shipment_id = 'SHP1006' "
            "AND booking_source = 'DRIVER_CHAT'"
        ).fetchone()[0]
        conn.close()
        body = timeline(c, appointment_id=apt)
        old = timeline(c, appointment_id="APT1006")

    assert body["scope"] == {"appointment_id": apt, "shipment_id": "SHP1006"}
    assert body["seed_only"] is False
    kinds = [e["kind"] for e in conversation(body["events"])]
    assert kinds.count("driver_message") == 3 and kinds[-1] == "reply_check"
    # The replaced seed booking: its seed history, then the cancellation our booking wrote.
    assert old["seed_only"] is True and "seed" in old["note"].lower()
    assert old["events"][0]["source"] == "seed" and "APT1006" in old["events"][0]["text"]
    assert any(e["kind"] == "appointment" and "CANCELLED" in e["text"] for e in old["events"])
    assert not any(e["kind"] == "driver_message" for e in old["events"])


def test_l6_shp1015_handoff_timeline(settings):
    # L6: SHP1015 chilled dairy, ETA 18:30, D5 (the only reefer dock) under DEVT002 maintenance
    # 18:00-22:00. Nothing fits: code escalates PERISHABLE_URGENT to a named on-duty contact.
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="06:30", delay_reason="TRAFFIC", intent="REPORT_DELAY")],
        choices=[ToolChoice(action="identify_shipment"), ToolChoice(action="search_options")],
    )
    with make_client(settings, llm, FixedClock(EVENING_TS)) as c:
        r = say(
            c, "DRV015", "Evening traffic. ETA 6:30. Can the reefer unload tonight?", "m-l6-0001"
        )
        assert r["state"] == "ESCALATED"
        body = timeline(c, shipment_id="SHP1015")

    ev = body["events"]
    convo = [(e["tag"], e["kind"]) for e in conversation(ev)]
    assert convo == [
        ("Driver", "driver_message"),
        ("AI", "extraction"),
        ("AI", "tool_pick"),
        ("Code", "tool_verdict"),
        ("AI", "tool_pick"),
        ("Code", "tool_verdict"),
        ("Database", "handoff"),
        ("Person", "handoff_recipient"),
        ("AI", "reply"),
        ("Code", "reply_check"),
    ]
    assert all(e["time"].startswith("16:30") for e in conversation(ev))
    search = [e for e in ev if e["kind"] == "tool_verdict"][-1]
    assert "PERISHABLE_URGENT" in search["text"]
    ho = next(e for e in ev if e["kind"] == "handoff")
    assert "PERISHABLE_URGENT" in ho["text"] and "URGENT" in ho["text"]
    assert any(r.startswith("handoffs HO-") for r in ho["rows"])
    person = next(e for e in ev if e["kind"] == "handoff_recipient")
    assert person["tag"] == "Person" and "has the case" in person["text"]
    # THR005's seed messages (16:24, the old "escalated to night.shift@" case) are seed history.
    assert any(e["source"] == "seed" and e["thread_id"] == "THR005" for e in ev)
    assert not any(e["kind"] in {"hold", "claim"} for e in conversation(ev))  # nothing held


def test_seed_booking_apt1008_shows_seed_history_only(settings):
    with make_client(settings) as c:
        body = timeline(c, appointment_id="APT1008")
    assert body["scope"] == {"appointment_id": "APT1008", "shipment_id": "SHP1008"}
    assert body["seed_only"] is True
    assert "seed" in body["note"].lower() and "A26" in body["note"]
    ev = body["events"]
    assert [(e["time"], e["day"]) for e in ev] == [
        ("11:10:00", "2026-08-01"),  # booked_at
        ("11:15:00", "2026-08-01"),  # confirmed_at, WH-JAI-9008
        ("08:20:00", "2026-08-04"),  # cancelled_at: "Customer cancelled receipt"
    ]
    assert all(e["source"] == "seed" and e["tag"] == "Database" for e in ev)
    assert "WH-JAI-9008" in ev[1]["text"]
    assert "Customer cancelled receipt" in ev[2]["text"]
    assert all(e["rows"] == ["appointments APT1008"] for e in ev)


def test_other_sessions_see_the_decisions_but_not_the_words(settings):
    clk = FixedClock(SNAPSHOT_TS)
    with make_client(settings, drv006_booking_llm(), clk) as c:
        book_shp1006(c, clk)
        mine = timeline(c, shipment_id="SHP1006")
        theirs = timeline(TestClient(c.app), shipment_id="SHP1006")
    strip = [(e["tag"], e["kind"], e["time"]) for e in mine["events"]]
    assert [(e["tag"], e["kind"], e["time"]) for e in theirs["events"]] == strip
    hidden = [e for e in theirs["events"] if e["kind"] in {"driver_message", "reply"}]
    assert hidden and all(e.get("hidden") for e in hidden)
    assert all("Shahpura" not in e["text"] for e in hidden)
    assert any("Shahpura" in e["text"] for e in mine["events"])


def test_unknown_or_missing_ids(settings):
    with make_client(settings) as c:
        assert c.get("/api/timeline", params={"shipment_id": "SHP9999"}).status_code == 404
        assert c.get("/api/timeline", params={"appointment_id": "APT9999"}).status_code == 404
        assert c.get("/api/timeline").status_code == 422
        both = {"shipment_id": "SHP1006", "appointment_id": "APT1006"}
        assert c.get("/api/timeline", params=both).status_code == 422
        assert c.get("/timeline").status_code == 200


def test_timeline_is_read_only(settings):
    clk = FixedClock(SNAPSHOT_TS)
    with make_client(settings, drv006_booking_llm(), clk) as c:
        book_shp1006(c, clk)
        before = table_counts(settings.working_db)
        for params in (
            {"shipment_id": "SHP1006"},
            {"appointment_id": "APT1006"},
            {"appointment_id": "APT1008"},
            {"shipment_id": "SHP1015"},
            {"shipment_id": "SHP1013"},
        ) * 2:
            timeline(c, **params)
        after = table_counts(settings.working_db)
    assert before == after
    assert before["holds"] == 1 and before["chat_messages"] > 0
