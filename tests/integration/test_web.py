"""Hosted demo app: passcode gate, dock board, chat wiring and turn cap (decision D12)."""

from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def make_client(settings, **kw):
    app = create_app(settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda s: FakeLLM(), **kw)
    return TestClient(app)


def test_healthz_reports_snapshot_clock(settings):
    with make_client(settings) as c:
        body = c.get("/healthz").json()
    assert body["ok"] and body["now"].startswith("2026-08-04T10:15")


def test_passcode_gate(settings):
    gated = replace(settings, demo_passcode="dock-demo")
    with make_client(gated) as c:
        assert c.get("/api/board").status_code == 401
        assert c.get("/driver", follow_redirects=False).headers["location"] == "/login"
        bad = c.post("/login", data={"passcode": "nope"}, follow_redirects=False)
        assert bad.headers["location"] == "/login?bad=1"
        ok = c.post("/login", data={"passcode": "dock-demo"}, follow_redirects=False)
        assert ok.headers["location"] == "/driver"
        assert c.get("/api/board").status_code == 200  # cookie now set
        assert c.get("/healthz").status_code == 200


def test_board_shows_seed_state_at_1015(settings):
    with make_client(settings) as c:
        b = c.get("/api/board").json()
    assert {d["dock_code"] for d in b["docks"]} == {"D1", "D2", "D3", "D4", "D5", "D6"}
    by = {(s["dock_id"], s["start"][11:16]): s for s in b["slots"]}
    assert (by[("DOCK-JAI-D4", "11:00")]["state"], by[("DOCK-JAI-D4", "11:00")]["shipment_id"]) == (
        "BOOKED",
        "SHP1009",
    )
    assert by[("DOCK-JAI-D1", "11:00")]["shipment_id"] == "SHP1014"  # APT1014A pending, claimed
    assert by[("DOCK-JAI-D1", "12:00")]["shipment_id"] == "SHP1017"
    assert by[("DOCK-JAI-D3", "11:00")]["state"] in {"BLOCKED", "OUTAGE"}  # A10 breakdown
    assert by[("DOCK-JAI-D5", "19:00")]["state"] in {"BLOCKED", "OUTAGE"}  # reefer maintenance
    assert by[("DOCK-JAI-D1", "08:00")]["state"] in {"PAST", "BOOKED"}


def test_board_lists_every_active_facility(settings):
    with make_client(settings) as c:
        b = c.get("/api/board").json()
    assert [(f["facility_id"], f["city"]) for f in b["facilities"]] == [
        ("FAC-GGN-01", "Gurugram"),
        ("FAC-JAI-01", "Jaipur"),
    ]
    assert b["facility"]["facility_id"] == "FAC-JAI-01"  # default stays Jaipur


def test_board_for_gurugram_shows_its_own_docks_and_slots(settings):
    with make_client(settings) as c:
        b = c.get("/api/board", params={"facility_id": "FAC-GGN-01"}).json()
        missing = c.get("/api/board", params={"facility_id": "FAC-NOPE"})
    assert b["facility"]["facility_name"] == "SetuHaul Gurugram Cross-Dock"
    assert {(d["dock_code"], d["dock_type"]) for d in b["docks"]} == {
        ("D1", "STANDARD"),
        ("D2", "STANDARD"),
        ("D3", "REEFER"),  # DOCK-GGN-D3, the only reefer dock at Gurugram
    }
    assert len(b["slots"]) == 27  # SLOT-GGN-080 … SLOT-GGN-106
    assert all(s["dock_id"].startswith("DOCK-GGN-") for s in b["slots"])
    assert len(b["facilities"]) == 2
    assert missing.status_code == 404


def test_drivers_list_has_two_shipment_drivers(settings):
    with make_client(settings) as c:
        drivers = {d["driver_id"]: d for d in c.get("/api/drivers").json()}
    assert len(drivers["DRV004"]["shipments"]) == 2  # A18
    assert "DRV008" not in drivers  # no live shipment


def test_chat_calls_loop_and_enforces_turn_cap(settings, monkeypatch):
    calls = []

    def fake_handle(conn, **kw):
        calls.append(kw)
        conn.execute(
            "INSERT OR IGNORE INTO chat_threads (thread_id, driver_id, opened_at, thread_status, "
            "thread_intent) VALUES (?, ?, '2026-08-04T10:15:00+05:30', 'OPEN', 'REPORT_DELAY')",
            (kw["thread_id"], kw["driver_id"]),
        )
        conn.execute(
            "INSERT OR REPLACE INTO thread_state (thread_id, state, updated_at) "
            "VALUES (?, 'IDENTIFIED', 'x')",
            (kw["thread_id"],),
        )
        return "Noted."

    import setuhaul.agent.loop as loop

    monkeypatch.setattr(loop, "handle_message", fake_handle, raising=False)
    capped = replace(settings, max_turns_per_session=2)
    with make_client(capped) as c:
        body = {
            "driver_id": "DRV013",
            "text": "I am late by one hour.",
            "client_msg_id": "m-000001",
        }
        r = c.post("/api/chat", json=body).json()
        assert r["reply"] == "Noted." and r["state"] == "IDENTIFIED" and r["turns_left"] == 1
        assert calls[0]["external_message_id"].endswith(":m-000001")
        assert c.post("/api/chat", json={**body, "client_msg_id": "m-000002"}).status_code == 200
        assert c.post("/api/chat", json={**body, "client_msg_id": "m-000003"}).status_code == 429


def test_chat_rejects_bad_driver_id(settings):
    with make_client(settings) as c:
        r = c.post(
            "/api/chat", json={"driver_id": "x; drop", "text": "hi", "client_msg_id": "m-000001"}
        )
    assert r.status_code == 422


def test_reset_restores_seed(settings):
    with make_client(settings) as c:
        import sqlite3

        conn = sqlite3.connect(settings.working_db)
        conn.execute("UPDATE slot_claims SET claim_status = 'CANCELLED'")
        conn.commit()
        conn.close()
        assert not any(s["state"] == "BOOKED" for s in c.get("/api/board").json()["slots"])
        assert c.post("/api/reset").json()["ok"]
        assert any(s["state"] == "BOOKED" for s in c.get("/api/board").json()["slots"])


def test_chat_returns_the_turn_trace(settings, monkeypatch):
    # The UI's "why" panel and race view read the per-turn trace (read-only) from /api/chat.
    import setuhaul.agent.loop as loop

    seen = {}

    def fake_handle(conn, **kw):
        seen["ext"] = kw["external_message_id"]
        return "Noted."

    monkeypatch.setattr(loop, "handle_message", fake_handle, raising=False)
    monkeypatch.setattr(
        loop,
        "turn_trace",
        lambda conn, ext: {"outcome": {"result": "HELD"}} if ext == seen.get("ext") else None,
        raising=False,
    )
    with make_client(settings) as c:
        body = {"driver_id": "DRV013", "text": "1", "client_msg_id": "m-trace1"}
        r = c.post("/api/chat", json=body).json()
    assert r["trace"] == {"outcome": {"result": "HELD"}}
