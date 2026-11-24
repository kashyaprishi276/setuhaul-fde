"""`handle_message(input_mode=...)` only labels the trace (decision D18): voice in = text in.

Seed IDs: DRV006/SHP1006 (L4, ETA 11:20)."""

import pytest
import trackb_fakes as fakes

from setuhaul.agent import loop
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.contracts import DriverFacts, ToolChoice

pytestmark = pytest.mark.integration

NOON = SNAPSHOT_TS.replace(hour=12, minute=0)


def _llm() -> FakeLLM:
    return FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="REPORT_DELAY", language="hinglish")],
        choices=[ToolChoice(action="identify_shipment"), ToolChoice(action="search_options")],
    )


def _say(conn, settings, ext, **kw):
    return loop.handle_message(
        conn,
        thread_id="SCN-VOICE-DRV006",
        driver_id="DRV006",
        text="Traffic hai, gyarah bees tak pahunchunga",
        external_message_id=ext,
        llm=_llm(),
        clock=FixedClock(SNAPSHOT_TS),
        settings=settings,
        **kw,
    )


def test_loop_defaults_input_mode_to_text(monkeypatch, working_db, settings):
    world = fakes.install_world(monkeypatch)
    world.options = [fakes.option("SHP1006", "D2", NOON)]
    _say(working_db, settings, "v-1")
    assert loop.turn_trace(working_db, "v-1")["input_mode"] == "text"


def test_loop_records_voice_input_mode(monkeypatch, working_db, settings):
    world = fakes.install_world(monkeypatch)
    world.options = [fakes.option("SHP1006", "D2", NOON)]
    _say(working_db, settings, "v-2", input_mode="voice")
    trace = loop.turn_trace(working_db, "v-2")
    assert trace["input_mode"] == "voice"
    assert trace["outcome"]["result"] == "OPTIONS_SHOWN"
