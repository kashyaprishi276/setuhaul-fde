"""The D17 UI's pages, static files and read-only additions (docs/ui/handoff.md §3):
hold_expires_at on /api/board, /api/thread/{id} (caller's session only), /api/integrity and the
recorded L4 replay. Nothing here changes state."""

from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ToolChoice
from setuhaul.web import feasibility_view
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def drv013_llm() -> FakeLLM:
    # DRV013 / SHP1013 (THR003): "Late by one hour, reaching 11:00." then "1".
    return FakeLLM(
        facts=[
            DriverFacts(eta_time="11:00", delay_minutes=60, intent="REPORT_DELAY"),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
        ],
        choices=[
            ToolChoice(action="identify_shipment"),
            ToolChoice(action="search_options"),  # options shown: the loop replies
            ToolChoice(action="hold_option", arguments={"option": 1}),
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


@pytest.mark.parametrize("path", ["/chat", "/board", "/stage", "/login"])
def test_pages_render(settings, path):
    with make_client(settings) as c:
        r = c.get(path)
    assert r.status_code == 200 and r.text.startswith("<!DOCTYPE html>")


@pytest.mark.parametrize(
    "path",
    [
        "/static/tokens.css",
        "/static/ui.css",
        "/static/js/core.js",
        "/static/js/board.js",
        "/static/js/phone.js",
        "/static/js/trace.js",
        "/static/js/lens.js",
    ],
)
def test_static_assets_are_served(settings, path):
    with make_client(settings) as c:
        assert c.get(path).status_code == 200


def test_pages_include_voice_script_guarded(settings):
    with make_client(settings) as c:
        for page in ("/chat", "/stage"):
            assert '<script src="/static/js/voice.js"' in c.get(page).text


def test_login_inlines_tokens_and_static_is_gated(settings):
    gated = replace(settings, demo_passcode="dock-demo")
    with make_client(gated) as c:
        page = c.get("/login").text
        assert "--ledger-ink" in page and "/static/" not in page  # works before login
        assert c.get("/static/js/core.js", follow_redirects=False).status_code == 303
        assert c.get("/api/feasibility?shipment_id=SHP1006").status_code == 401
        assert c.get("/api/integrity").status_code == 401


def test_board_hold_carries_expiry_only_when_held(settings):
    with make_client(settings, drv013_llm()) as c:
        say(c, "Late by one hour, reaching 11:00.", "m-ui-00001")
        held = say(c, "1", "m-ui-00002")
        assert held["state"] == "HELD"
        out = held["trace"]["outcome"]
        slots = c.get("/api/board").json()["slots"]
    # D2 11:00 (SLOT-JAI-018) is SHP1013's own booking; the 60-min unload from 11:10 also needs
    # D2 12:00 (SLOT-JAI-019), which the hold claims.
    held = [s for s in slots if s["state"] == "HELD"]
    assert [s["slot_id"] for s in held] == ["SLOT-JAI-019"]
    assert held[0]["shipment_id"] == "SHP1013"
    assert held[0]["hold_expires_at"] == out["expires_at"]
    assert all("hold_expires_at" not in s for s in slots if s["state"] != "HELD")


def test_thread_view_is_the_callers_session_only(settings):
    with make_client(settings, drv013_llm()) as c:
        first = say(c, "Late by one hour, reaching 11:00.", "m-ui-00011")
        tid = first["thread_id"]
        th = c.get(f"/api/thread/{tid}").json()
        assert th["thread_id"] == tid and th["state"] == "OPTIONS_SHOWN"
        assert th["shipment_id"] == "SHP1013"
        assert 1 <= len(th["options_json"]) <= 3
        assert {"dock_code", "slot_ids", "slot_start", "report_by"} <= set(th["options_json"][0])
        assert th["facts_json"]["facts"]["eta_time"] == "11:00"
        assert th["appointment_id"] is None
        # Seed threads and other sessions' threads are not readable from the web.
        assert c.get("/api/thread/THR003").status_code == 404
        assert c.get("/api/thread/WEB-00000000-DRV013").status_code == 404
        other = TestClient(c.app)
        assert other.get(f"/api/thread/{tid}").status_code == 404


def test_integrity_serves_the_committed_report(settings):
    with make_client(settings) as c:
        j = c.get("/api/integrity").json()
    assert j["source"] == "eval/results/integrity.json" and j["command"] == "make integrity"
    assert j["total_conflicts"] == 0 and j["total_runs"] > 0 and j["generated_at"]


def test_integrity_and_replay_fall_back_when_files_missing(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(feasibility_view, "RESULTS_DIR", tmp_path / "nope")
    with make_client(settings) as c:
        assert c.get("/api/integrity").status_code == 404
        assert c.get("/api/replay/l4").status_code == 404


def test_replay_l4_is_the_recorded_run_badged_as_replay(settings):
    with make_client(settings) as c:
        j = c.get("/api/replay/l4").json()
    assert j["badge"] == "REPLAY · recorded run 2"
    assert j["source"] == "eval/results/demo-run2/demo.json"
    assert j["scenario"]["id"].startswith("L4")
    drivers = {t["driver"] for t in j["turns"]}
    assert {"DRV006", "DRV013"} <= drivers
    first006 = next(t for t in j["turns"] if t["driver"] == "DRV006")
    assert first006["text"].startswith("Traffic after Shahpura")  # shown as recorded
    hi = j["try_saying"]
    assert hi["driver_id"] == "DRV006" and hi["language"] == "hi"
    assert any("ऀ" <= ch <= "ॿ" for ch in hi["text"])  # Devanagari


def test_replay_never_touches_the_db(settings):
    import sqlite3

    with make_client(settings) as c:
        c.get("/api/replay/l4")
        conn = sqlite3.connect(settings.working_db)
        n = conn.execute("SELECT COUNT(*) FROM chat_messages WHERE thread_id LIKE 'WEB-%'")
        assert n.fetchone()[0] == 0
        conn.close()
