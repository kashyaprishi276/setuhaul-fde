"""Voice in = text in (decision D18): `/api/chat` takes `input_mode`, echoes it in the trace, and
nothing else changes. Runs the real loop and Track A over a fresh working copy with a scripted
FakeLLM, so no paid model calls.

Seed IDs: DRV006/SHP1006 (Jaipur, ETA 11:20, L4) · DRV013/SHP1013 (L2/L4 race rival)."""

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

HINGLISH_1120 = "Traffic hai, gyarah bees tak pahunchunga"  # "reaching by 11:20"


def c(action, **args):
    return ToolChoice(action=action, arguments=args)


def make_settings(tmp_path, name="web.sqlite", **kw):
    return replace(Settings.from_env({}), working_db=tmp_path / name, **kw)


def client(settings, llm=None):
    app = create_app(
        settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


def drv006_llm() -> FakeLLM:
    return FakeLLM(
        facts=[
            DriverFacts(
                eta_time="11:20",
                delay_reason="TRAFFIC",
                intent="REPORT_DELAY",
                language="hinglish",
            )
        ],
        choices=[c("identify_shipment", hint=None), c("search_options"), c("reply")],
    )


def post(c_, text, msg_id, driver="DRV006", **extra):
    body = {"driver_id": driver, "text": text, "client_msg_id": msg_id, **extra}
    return c_.post("/api/chat", json=body)


def test_input_mode_defaults_to_text_and_is_echoed_in_trace(tmp_path):
    with client(make_settings(tmp_path), drv006_llm()) as c_:
        r = post(c_, HINGLISH_1120, "m-default1")
    assert r.status_code == 200
    assert r.json()["trace"]["input_mode"] == "text"


def test_voice_input_mode_is_echoed_in_trace(tmp_path):
    with client(make_settings(tmp_path), drv006_llm()) as c_:
        r = post(c_, HINGLISH_1120, "m-voice001", input_mode="voice")
    assert r.status_code == 200
    assert r.json()["trace"]["input_mode"] == "voice"


@pytest.mark.parametrize("bad", ["audio", "VOICE", "", None, 1])
def test_unknown_input_mode_is_rejected(tmp_path, bad):
    with client(make_settings(tmp_path)) as c_:
        r = post(c_, "hi", "m-bad00001", input_mode=bad)
    assert r.status_code == 422


def test_same_words_same_outcome_by_voice_or_text(tmp_path):
    # DRV006/SHP1006: the same Hinglish sentence, typed and dictated, in two fresh working copies.
    results = {}
    for mode in ("text", "voice"):
        s = make_settings(tmp_path, name=f"{mode}.sqlite")
        with client(s, drv006_llm()) as c_:
            r = post(c_, HINGLISH_1120, "m-same0001", input_mode=mode)
        assert r.status_code == 200
        results[mode] = r.json()
    text, voice = results["text"], results["voice"]
    assert text["trace"]["input_mode"] == "text" and voice["trace"]["input_mode"] == "voice"
    assert text["reply"] == voice["reply"]
    assert text["state"] == voice["state"] == "OPTIONS_SHOWN"
    t_trace = {k: v for k, v in text["trace"].items() if k != "input_mode"}
    v_trace = {k: v for k, v in voice["trace"].items() if k != "input_mode"}
    assert t_trace == v_trace  # same facts, steps, outcome (options), reply check
    assert text["trace"]["outcome"]["result"] == "OPTIONS_SHOWN"


def test_replayed_voice_message_keeps_its_original_input_mode(tmp_path):
    # Rule 5: a retried client_msg_id returns the stored trace, even if the retry says "text".
    with client(make_settings(tmp_path), drv006_llm()) as c_:
        first = post(c_, HINGLISH_1120, "m-replay01", input_mode="voice").json()
        again = post(c_, HINGLISH_1120, "m-replay01", input_mode="text").json()
    assert again["reply"] == first["reply"]
    assert again["trace"] == first["trace"]
    assert again["trace"]["input_mode"] == "voice"


def test_no_booking_without_yes_by_voice_either(tmp_path):
    # DRV013/SHP1013 sees options (no hold yet), then dictates "haan theek hai". A spoken "yes"
    # with no option picked and no hold is not a booking: code holds and confirms nothing (D7),
    # even with confirm_hold scripted as the model's next pick.
    s = make_settings(tmp_path)
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="11:30", intent="REPORT_DELAY", language="hinglish"),
            DriverFacts(intent="CONFIRM", language="hinglish"),
        ],
        choices=[
            c("identify_shipment", hint="SHP1013"),
            c("search_options"),
            c("reply"),
            c("confirm_hold"),
            c("hold_option"),
            c("reply"),
            c("reply"),
            c("reply"),
        ],
    )
    with client(s, llm) as c_:
        first = post(c_, "11:30 tak pahunchunga", "m-yes00001", driver="DRV013").json()
        assert first["state"] == "OPTIONS_SHOWN"
        r = post(c_, "haan theek hai", "m-yes00002", driver="DRV013", input_mode="voice").json()
    assert r["trace"]["input_mode"] == "voice"
    assert r["state"] == "OPTIONS_SHOWN"
    ran = [st["tool"] for st in r["trace"]["steps"] if st["verdict"] == "ran"]
    assert "confirm_hold" not in ran and "hold_option" not in ran
    assert r["trace"]["outcome"]["result"] not in {"CONFIRMED", "HELD"}
    conn = sqlite3.connect(s.working_db)
    try:
        sql = "SELECT COUNT(*) FROM holds WHERE shipment_id = 'SHP1013'"
        holds = conn.execute(sql).fetchone()[0]
    finally:
        conn.close()
    assert holds == 0  # no hold, so nothing could be confirmed


def test_voice_check_page_is_behind_the_passcode(tmp_path):
    gated = make_settings(tmp_path, demo_passcode="dock-demo")
    with client(gated) as c_:
        r = c_.get("/voice-check", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"
        c_.post("/login", data={"passcode": "dock-demo"}, follow_redirects=False)
        ok = c_.get("/voice-check")
    assert ok.status_code == 200
    assert "voice.js" in ok.text and "/api/chat" not in ok.text
