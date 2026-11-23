"""AnthropicLLM request shape and failure handling, offline with a stub client. The `llm`-marked
tests at the bottom call the real API (cost money, need a key); `make test` skips them."""

import json
import os
from types import SimpleNamespace

import pytest

from setuhaul.agent.anthropic_llm import FALLBACK_BETA, AnthropicLLM
from setuhaul.agent.errors import LLMFailure
from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ThreadState


class StubClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def text(t, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=t)])


def tool_use(name, args):
    return SimpleNamespace(
        stop_reason="tool_use",
        content=[SimpleNamespace(type="tool_use", name=name, input=args, id="tu_1")],
    )


FACTS_JSON = json.dumps(
    {
        "shipment_hint": None,
        "eta_time": "11:20",
        "eta_window_from": None,
        "eta_window_to": None,
        "delay_minutes": None,
        "delay_reason": "TRAFFIC",
        "cause_resolved": None,
        "vague_time": True,
        "latest_finish": None,
        "earliest_wanted": "12:00",
        "intent": "ASK_OPTIONS",
        "chosen_option": None,
        "safety_concern": False,
        "language": "en",
    }
)


@pytest.fixture
def settings():
    return Settings.from_env({})


@pytest.mark.unit
def test_extract_uses_structured_output_fallback_and_effort(settings):
    stub = StubClient([text(FACTS_JSON)])
    facts = AnthropicLLM(settings, client=stub).extract(
        message="Traffic after Shahpura. Reaching around 11:20. Any slot after 12?",
        history=[],
        now=SNAPSHOT_TS,
    )
    assert facts.eta_time == "11:20" and facts.earliest_wanted == "12:00"
    call = stub.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["effort"] == "medium"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["betas"] == [FALLBACK_BETA] and call["fallbacks"] == "default"
    assert "thinking" not in call and "tool_choice" not in call


@pytest.mark.unit
def test_choose_offers_only_allowed_strict_tools_with_auto_choice(settings):
    stub = StubClient([tool_use("search_options", {})])
    choice = AnthropicLLM(settings, client=stub).choose(
        state=ThreadState.IDENTIFIED,
        allowed=("get_current_appointment", "search_options"),
        facts=DriverFacts(eta_time="11:20"),
        context={},
    )
    assert choice.action == "search_options"
    call = stub.calls[0]
    assert call["tool_choice"] == {"type": "auto"}
    assert [t["name"] for t in call["tools"]] == ["get_current_appointment", "search_options"]
    assert all(t["strict"] for t in call["tools"])


@pytest.mark.unit
def test_choose_without_tool_use_means_reply(settings):
    stub = StubClient([text("I need your arrival time.")])
    choice = AnthropicLLM(settings, client=stub).choose(
        state=ThreadState.IDENTIFIED, allowed=("search_options",), facts=DriverFacts(), context={}
    )
    assert choice.action == "reply"


@pytest.mark.unit
def test_word_uses_low_effort(settings):
    stub = StubClient([text("Booked: Dock D4.")])
    out = AnthropicLLM(settings, client=stub).word(
        state=ThreadState.CONFIRMED, language="en", content={}, must_include=("D4",)
    )
    assert out == "Booked: Dock D4." and stub.calls[0]["output_config"]["effort"] == "low"


@pytest.mark.unit
def test_refusal_is_retried_once_then_llm_failure(settings):
    stub = StubClient([text("", stop="refusal"), text("", stop="refusal")])
    with pytest.raises(LLMFailure):
        AnthropicLLM(settings, client=stub).extract(message="x", history=[], now=SNAPSHOT_TS)
    assert len(stub.calls) == 2


@pytest.mark.unit
def test_invalid_json_then_good_json_recovers(settings):
    stub = StubClient([text("not json"), text(FACTS_JSON)])
    facts = AnthropicLLM(settings, client=stub).extract(message="x", history=[], now=SNAPSHOT_TS)
    assert facts.intent == "ASK_OPTIONS" and len(stub.calls) == 2


@pytest.mark.unit
def test_tool_outside_allowed_set_is_invalid(settings):
    stub = StubClient([tool_use("confirm_hold", {}), tool_use("confirm_hold", {})])
    with pytest.raises(LLMFailure):
        AnthropicLLM(settings, client=stub).choose(
            state=ThreadState.IDENTIFIED,
            allowed=("search_options",),
            facts=DriverFacts(),
            context={},
        )


# --------------------------------------------------------------------------- real API


needs_key = pytest.mark.skipif(
    not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY"
)


@pytest.mark.llm
@needs_key
def test_real_extract_thr001(settings):
    facts = AnthropicLLM(settings).extract(
        message="Traffic after Shahpura. Reaching around 11:20. Any slot after 12?",
        history=[],
        now=SNAPSHOT_TS.replace(hour=9, minute=34),
    )
    assert facts.eta_time == "11:20" and facts.vague_time
    assert facts.earliest_wanted == "12:00"


@pytest.mark.llm
@needs_key
def test_real_extract_thr003_is_vague_delay(settings):
    facts = AnthropicLLM(settings).extract(
        message="I am late by one hour.", history=[], now=SNAPSHOT_TS.replace(hour=9, minute=19)
    )
    assert facts.delay_minutes == 60 and facts.eta_time is None and facts.vague_time


@pytest.mark.llm
@needs_key
def test_real_extract_hinglish(settings):
    facts = AnthropicLLM(settings).extract(
        message="Bhai traffic hai, dedh ghanta late ho jaunga", history=[], now=SNAPSHOT_TS
    )
    assert facts.delay_minutes == 90 and facts.language == "hinglish"


@pytest.mark.llm
@needs_key
def test_real_word_keeps_facts(settings):
    from setuhaul.agent import replies

    content = {"kind": "confirmed", "dock": "D4", "report_by": "11:50", "start": "12:00"}
    must = replies.required_facts(content)
    text_out = AnthropicLLM(settings).word(
        state=ThreadState.CONFIRMED, language="hinglish", content=content, must_include=must
    )
    assert replies.check(text_out, must) == []
