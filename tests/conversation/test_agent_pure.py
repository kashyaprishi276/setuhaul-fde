"""Pure agent pieces: time anchoring, the state table, reply check (D8) and templates."""

from datetime import timedelta

import pytest

from setuhaul.agent import extraction, replies, state
from setuhaul.clock import EVENING_TS, SNAPSHOT_TS
from setuhaul.contracts import DriverFacts, ThreadState

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("hhmm", "now", "expected"),
    [
        ("11:20", SNAPSHOT_TS, (0, 11, 20)),  # THR001 at 09:34-ish: later today
        ("12:45", SNAPSHOT_TS, (0, 12, 45)),  # THR011
        ("6:30", EVENING_TS.replace(hour=16, minute=24), (0, 18, 30)),  # THR005 "ETA 6:30" = PM
        ("06:30", EVENING_TS.replace(hour=16, minute=24), (0, 18, 30)),
        ("10:10", SNAPSHOT_TS, (0, 10, 10)),  # a few minutes ago still means today
        ("07:00", SNAPSHOT_TS.replace(hour=23), (1, 7, 0)),  # tomorrow morning
        ("1:30", SNAPSHOT_TS, (0, 13, 30)),  # THR002 "leave before 1:30"
    ],
)
def test_hhmm_anchors_to_next_sensible_occurrence(hhmm, now, expected):
    dt = extraction.to_local_datetime(hhmm, now)
    days, h, m = expected
    assert dt.date() == (now + timedelta(days=days)).date()
    assert (dt.hour, dt.minute) == (h, m)
    assert dt.tzinfo is not None


def test_bad_time_is_none():
    assert extraction.to_local_datetime("soon", SNAPSHOT_TS) is None
    assert extraction.to_local_datetime(None, SNAPSHOT_TS) is None


def test_facts_from_model_json_maps_window_and_nulls():
    raw = {
        "shipment_hint": None,
        "eta_time": None,
        "eta_window_from": "12:30",
        "eta_window_to": "13:00",
        "delay_minutes": None,
        "delay_reason": "TRAFFIC",
        "cause_resolved": None,
        "vague_time": True,
        "latest_finish": None,
        "earliest_wanted": "13:00",
        "intent": "ASK_OPTIONS",
        "chosen_option": None,
        "safety_concern": False,
        "language": "en",
    }
    f = extraction.facts_from_json(raw)
    assert f.eta_window == ("12:30", "13:00") and f.intent == "ASK_OPTIONS"


def test_merge_keeps_earlier_facts_but_takes_new_intent():
    prev = DriverFacts(delay_minutes=60, vague_time=True, intent="REPORT_DELAY", chosen_option=2)
    new = DriverFacts(eta_time="11:00", intent="ASK_OPTIONS")
    merged = extraction.merge(prev, new)
    assert merged.delay_minutes == 60 and merged.eta_time == "11:00"
    assert merged.intent == "ASK_OPTIONS" and merged.chosen_option is None
    assert merged.vague_time is False  # the new message gave an exact time


def test_state_table_matches_state_model():
    assert state.allowed(ThreadState.NEW) == ("identify_shipment", "check_status", "escalate")
    assert "hold_option" in state.allowed(ThreadState.OPTIONS_SHOWN)
    assert "confirm_hold" in state.allowed(ThreadState.HELD)
    assert "hold_option" not in state.allowed(ThreadState.IDENTIFIED)
    assert state.allowed(ThreadState.ESCALATED) == ("check_status",)
    # The scheduler is offered only where a search can come back empty (decision 8).
    assert {s for s in ThreadState if "propose_sequence" in state.allowed(s)} == {
        ThreadState.IDENTIFIED,
        ThreadState.OPTIONS_SHOWN,
    }


def test_reply_check_accepts_code_facts_in_24h_form():
    problems = replies.check(
        "Booked: Dock D4. Reach the gate by 11:50. Unloading starts 12:00.",
        must_include=("D4", "11:50", "12:00"),
    )
    assert problems == []
    assert replies.check("Unload at 18:30 on D5", must_include=("D5", "18:30")) == []
    # P9 (D8): 12-hour forms no longer pass; see test_replies_p9.py.
    assert replies.check("Unload at 6:30 PM on D5", must_include=("D5", "18:30")) != []


def test_reply_check_rejects_invented_dock_or_time():
    p = replies.check("Booked D2 at 12:00", must_include=("D4", "12:00"))
    assert any("D2" in x for x in p) and any("D4" in x for x in p)
    p = replies.check("Booked D4 at 12:15", must_include=("D4", "12:00"))
    assert any("12:15" in x for x in p)


def test_reply_check_allows_extra_driver_facts():
    assert replies.check("You said 11:20. D4 12:00 works.", ("D4", "12:00"), ("11:20",)) == []


def test_templates_contain_every_required_fact():
    content = {
        "kind": "options",
        "options": [
            {"n": 1, "dock": "D4", "start": "12:00", "report_by": "11:50"},
            {"n": 2, "dock": "D1", "start": "13:00", "report_by": "12:50"},
        ],
    }
    text = replies.template(content, "en")
    for tok in replies.required_facts(content):
        assert tok in text
    assert replies.check(text, replies.required_facts(content)) == []
    assert "1)" in text and "2)" in text


@pytest.mark.parametrize(
    "kind",
    ["held", "confirmed", "escalated", "ask_shipment", "clarify", "status", "limit", "taken"],
)
def test_every_kind_has_a_template(kind):
    content = {
        "kind": kind,
        "dock": "D4",
        "start": "12:00",
        "report_by": "11:50",
        "expires": "10:20",
        "recipient": "Anita Joshi (shift manager)",
        "urgent": True,
        "candidates": [{"n": 1, "shipment_id": "SHP1004", "facility": "Jaipur", "eta": "09:20"}],
        "status": "CONFIRMED",
        "reason": "it was just booked by another truck",
    }
    text = replies.template(content, "en")
    assert text and replies.check(text, replies.required_facts(content)) == []


def test_driver_times_include_the_resolved_24h_reading():
    # L6 DRV015/SHP1015 "ETA 6:30" at 16:30: extraction keeps "06:30" as said, code resolves it to
    # 18:30. Since P9 the reply check compares exact 24h times, so a reply echoing the driver's ETA
    # as 18:30 must still pass (and 06:30, the words they used, too).
    from setuhaul.agent import loop

    facts = DriverFacts(eta_time="06:30", latest_finish="1:30")
    extra = loop._driver_times(facts, EVENING_TS)
    assert "18:30" in extra and "06:30" in extra
    assert replies.check("Noted, ETA 18:30. Checking slots.", (), extra) == []
    # The morning reading of a time code resolved to the evening is not invented support.
    assert loop._driver_times(DriverFacts(eta_time="11:10"), SNAPSHOT_TS) == ("11:10",)


def test_prompts_carry_the_live_run_wording_rules():
    # Live demo run 1: replies said "report by" (I7 requires "reach the gate by"), the L6 reply
    # guessed a pronoun for the shift manager, and "Heavy trailer" wasn't passed as a hint.
    from setuhaul.agent import prompts

    assert "reach the gate by" in prompts.WORD_SYSTEM
    assert "pronoun" in prompts.WORD_SYSTEM
    hint_rule = extraction.EXTRACTION_SYSTEM.split("shipment_hint:")[1].split("\n- ")[0]
    assert "heavy" in hint_rule
