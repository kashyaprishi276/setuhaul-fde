"""/analytics and GET /api/analytics/{overview,integrity} (round 3 WP2). Read-only, behind the
passcode gate, and live: a FakeLLM booking through /api/chat moves the numbers."""

from __future__ import annotations

import sqlite3
from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ToolChoice
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

TABLES = (
    "holds",
    "slot_claims",
    "appointments",
    "idempotency",
    "chat_messages",
    "thread_state",
    "handoffs",
)


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def drv013_books_llm() -> FakeLLM:
    # DRV013 / SHP1013 (THR003): "Late by one hour, reaching 11:00." → "1" → "yes".
    return FakeLLM(
        facts=[
            DriverFacts(eta_time="11:00", delay_minutes=60, intent="REPORT_DELAY"),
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


def make_client(settings, llm=None):
    app = create_app(
        settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


def say(c, text, mid, driver="DRV013"):
    r = c.post("/api/chat", json={"driver_id": driver, "text": text, "client_msg_id": mid})
    assert r.status_code == 200, r.text
    return r.json()


def counts(path):
    conn = sqlite3.connect(path)
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    finally:
        conn.close()


def get(c, screen):
    r = c.get(f"/api/analytics/{screen}")
    assert r.status_code == 200, r.text
    return r.json()


def test_analytics_page_uses_calm_css_and_has_both_tabs(settings):
    with make_client(settings) as c:
        r = c.get("/analytics")
        js = c.get("/static/js/analytics.js")
        css = c.get("/static/calm.css")
    assert r.status_code == 200 and r.text.startswith("<!DOCTYPE html>")
    page = r.text
    assert '<link rel="stylesheet" href="/static/calm.css">' in page
    assert '<script src="/static/js/analytics.js"' in page
    assert 'id="tab-overview"' in page and 'id="tab-integrity"' in page
    for href in ("/board", "/stage", "/chat", "/analytics", "/lab", "/whatif"):
        assert f'href="{href}"' in page
    assert js.status_code == 200 and css.status_code == 200
    # The page can't draw a number without its source, and labels recorded figures.
    assert "recorded run" in js.text and ".source" in js.text


def test_overview_and_integrity_json_at_1015(settings):
    with make_client(settings) as c:
        ov = get(c, "overview")
        integ = get(c, "integrity")
    assert ov["as_of"] == integ["as_of"] == "2026-08-04T10:15:00+05:30"
    assert ov["metrics"]["stuck_in_yard"]["value"] == 3
    assert ov["metrics"]["free_usable_slots"]["value"] == 47
    assert ov["metrics"]["double_bookings_live"]["value"] == 0
    assert integ["metrics"]["invariants_live"]["value"] == 7
    assert integ["metrics"]["double_bookings_recorded"]["denominator"] == 335


def test_unknown_screen_and_facility_are_404(settings):
    with make_client(settings) as c:
        assert c.get("/api/analytics/docks").status_code == 404
        assert c.get("/api/analytics/overview?facility_id=FAC-XXX").status_code == 404
        ggn = c.get("/api/analytics/overview?facility_id=FAC-GGN-01")
    assert ggn.status_code == 200
    free = ggn.json()["metrics"]["free_usable_slots"]
    assert free["booked"] == 0 and free["window"][1] == "2026-08-04T21:00:00+05:30"


def test_passcode_gate_covers_analytics(settings):
    gated = replace(settings, demo_passcode="dock-demo")
    with make_client(gated) as c:
        assert c.get("/api/analytics/overview").status_code == 401
        assert c.get("/api/analytics/integrity").status_code == 401
        assert c.get("/analytics", follow_redirects=False).status_code == 303


def test_read_only_ten_calls_change_no_rows(settings):
    with make_client(settings) as c:
        c.get("/healthz")  # lifespan has built the working copy
        before = counts(settings.working_db)
        for _ in range(10):
            get(c, "overview")
            get(c, "integrity")
            c.get("/analytics")
        after = counts(settings.working_db)
    assert after == before


def test_fake_llm_booking_moves_the_numbers(settings):
    with make_client(settings, drv013_books_llm()) as c:
        ov0 = get(c, "overview")
        say(c, "Late by one hour, reaching 11:00.", "m-wp2-00001")
        assert say(c, "1", "m-wp2-00002")["state"] == "HELD"
        assert say(c, "yes", "m-wp2-00003")["state"] == "CONFIRMED"
        ov1 = get(c, "overview")
        integ1 = get(c, "integrity")
    f0, f1 = ov0["metrics"]["free_usable_slots"], ov1["metrics"]["free_usable_slots"]
    # SHP1013 keeps D2 11:00 and its 60-min unload from 11:10 also claims D2 12:00 (SLOT-JAI-019).
    assert f1["booked"] == f0["booked"] + 1 == 10
    assert f1["value"] == f0["value"] - 1 == 46
    assert ov1["metrics"]["double_bookings_live"]["value"] == 0
    assert integ1["metrics"]["double_bookings_live"]["value"] == 0
    assert integ1["metrics"]["invariants_live"]["value"] == 7
    settled = ov1["metrics"]["settled_without_person_live"]
    assert (settled["value"], settled["denominator"], settled["threads"]) == (1, 1, 1)
    ours = integ1["metrics"]["our_rule_breaks"]
    assert (ours["value"], ours["denominator"]) == (0, 1)
