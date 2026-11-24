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


def _item(item_id):
    return next(i for i in GOLD if i.id == item_id)


def test_time_fields_are_scored_as_code_resolves_them():
    # MSG009 "Evening traffic. ETA 6:30." at 16:24 (L6, SHP1015): the prompt tells the model to keep
    # "06:30" as said, and loop/eta resolve it to 18:30. That is correct behaviour, not a miss.
    item = _item("MSG009-en")
    pred = DriverFacts(**(item.expected | {"eta_time": "06:30"}), intent=item.intent_any[0])
    assert score_item(pred, item)["eta_time"] is True
    assert score_item(pred, item, resolve_times=False)["eta_time"] is False


def test_a_wrong_time_is_still_wrong_after_resolution():
    item = _item("MSG009-en")
    pred = DriverFacts(**(item.expected | {"eta_time": "07:30"}), intent=item.intent_any[0])
    assert score_item(pred, item)["eta_time"] is False


def test_report_carries_both_resolved_and_raw_accuracy():
    item = _item("MSG009-en")
    pred = DriverFacts(**(item.expected | {"eta_time": "06:30"}), intent=item.intent_any[0])
    report = evaluate(FakeLLM(facts=[pred]), [item])
    assert report["accuracy"] == 1.0
    assert report["raw_accuracy"] < 1.0
    assert report["scoring"].startswith("time fields compared after")
