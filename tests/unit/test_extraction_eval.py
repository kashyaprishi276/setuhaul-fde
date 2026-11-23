"""The extraction gold set stays valid against DriverFacts, and the scorer counts correctly."""

import pytest

from setuhaul.agent.llm import FakeLLM
from setuhaul.contracts import DriverFacts
from setuhaul.evaluation.extraction import evaluate, load_gold, score_item

pytestmark = pytest.mark.unit

GOLD = load_gold()


def _perfect(item):
    return DriverFacts(**item.expected, intent=item.intent_any[0])


def test_gold_set_covers_12_seed_messages_in_3_languages():
    assert len(GOLD) == 36
    assert {i.language for i in GOLD} == {"en", "hi", "hinglish"}
    assert len({i.source_message_id for i in GOLD}) == 12


@pytest.mark.parametrize("item", GOLD, ids=lambda i: i.id)
def test_every_gold_label_is_valid_driver_facts(item):
    facts = _perfect(item)  # raises on an unknown field or bad value
    assert all(score_item(facts, item).values())


def test_tricky_indian_time_words_are_labelled():
    by_id = {i.id: i for i in GOLD}
    assert by_id["MSG003-hinglish"].expected["latest_finish"] == "13:30"  # dedh baje
    assert by_id["MSG016-hinglish"].expected["delay_minutes"] == 45  # pauna ghanta
    assert by_id["MSG018-hi"].expected["eta_time"] == "12:45"  # paune ek
    assert by_id["MSG009-hinglish"].expected["eta_time"] == "18:30"  # saade chhe, evening


def test_evaluate_perfect_and_imperfect():
    report = evaluate(FakeLLM(facts=[_perfect(i) for i in GOLD]), GOLD)
    assert report["accuracy"] == 1.0 and not report["misses"]

    wrong = [_perfect(i) for i in GOLD]
    first = GOLD[0]
    wrong[0] = DriverFacts(**{**first.expected, "eta_time": "09:00"}, intent="OTHER")
    report = evaluate(FakeLLM(facts=wrong), GOLD)
    assert report["accuracy"] < 1.0
    assert {(m["id"], m["field"]) for m in report["misses"]} == {
        (first.id, "eta_time"),
        (first.id, "intent"),
    }


def test_a_failed_call_counts_as_misses_not_a_crash():
    report = evaluate(FakeLLM(facts=[]), GOLD[:2])
    assert report["accuracy"] == 0.0 and len(report["errors"]) == 2
