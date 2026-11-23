"""Offline LLM fake, and the pure hold/booking transition rules."""

from datetime import timedelta

import pytest

from setuhaul.agent.llm import FakeLLM, ScriptExhausted
from setuhaul.contracts import DriverFacts, ThreadState, ToolChoice
from setuhaul.domain import booking, holds

pytestmark = pytest.mark.unit


def test_fake_llm_replays_script_in_order(clock):
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="ASK_OPTIONS")],
        choices=[ToolChoice(action="search_options")],
    )
    facts = llm.extract(
        message="Reaching around 11:20. Any slot after 12?", history=[], now=clock.now()
    )
    assert facts.eta_time == "11:20"
    choice = llm.choose(
        state=ThreadState.IDENTIFIED, allowed=("search_options",), facts=facts, context={}
    )
    assert choice.action == "search_options"
    with pytest.raises(ScriptExhausted):
        llm.extract(message="again", history=[], now=clock.now())


def test_fake_llm_word_includes_required_facts():
    text = FakeLLM().word(
        state=ThreadState.CONFIRMED,
        language="en",
        content={},
        must_include=("D4", "11:20", "11:30"),
    )
    assert all(x in text for x in ("D4", "11:20", "11:30"))


def test_hold_lifetime(clock):
    exp = holds.expires_at(clock.now(), 300)
    assert exp - clock.now() == timedelta(minutes=5)
    assert not holds.is_expired(exp, clock.now())
    assert holds.is_expired(exp, exp)


@pytest.mark.parametrize(
    ("current", "target", "ok"),
    [
        ("ACTIVE", "CONFIRMED", True),
        ("ACTIVE", "EXPIRED", True),
        ("EXPIRED", "CONFIRMED", False),
        ("CONFIRMED", "RELEASED", False),
    ],
)
def test_hold_transitions(current, target, ok):
    assert holds.can_transition(current, target) is ok


def test_chat_never_moves_an_unloading_truck():
    assert booking.can_be_replaced_by_chat("CONFIRMED")
    assert booking.can_be_replaced_by_chat("PENDING_CONFIRMATION")
    assert not booking.can_be_replaced_by_chat("IN_PROGRESS")  # SHP1002 is in dock
    assert not booking.can_transition("COMPLETED", "CANCELLED")


def test_driver_facts_reject_unknown_fields():
    with pytest.raises(ValueError):
        DriverFacts(eta="11:20")  # typo'd field must not silently pass
