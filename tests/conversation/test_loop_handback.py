"""Hand-offs are started by code, and an escalated thread can come back to the agent (D27).

Three causes of the "a person has your case" reply on a vague delay (live demo, Dec 2026):
  1. the model could escalate with a capacity reason it never checked (NO_FEASIBLE_SLOT on
     "I might be late"); only DRIVER_REQUEST, SAFETY and CONTRADICTORY_DATA are the model's;
  2. an escalated web thread never went back to the agent, even after the case was closed on
     /cases or the driver sent a new time;
  3. the question limit escalated as LLM_FAILURE even with the shipment known.

Seed IDs: THR003 / DRV013 / SHP1013 (one live shipment, plan 10:00, ETA008 11:00) · THR005 /
DRV015 / SHP1015 (L6 reefer) · THR010 / DRV004 (two live shipments, A18). Reviewers: DESK,
CON003 Anita Joshi."""

from __future__ import annotations

import json

import pytest
import trackb_fakes as fakes

from setuhaul import casework
from setuhaul.agent import loop
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import EVENING_TS, SNAPSHOT_TS, FixedClock
from setuhaul.contracts import DriverFacts, ThreadState, ToolChoice
from setuhaul.domain import review

pytestmark = pytest.mark.integration

NOON = SNAPSHOT_TS.replace(hour=12, minute=0)
ONE = SNAPSHOT_TS.replace(hour=13, minute=0)


@pytest.fixture
def world(monkeypatch, working_db):
    return fakes.install_world(monkeypatch)


@pytest.fixture
def clock():
    return FixedClock(SNAPSHOT_TS)


@pytest.fixture
def say(working_db, settings, clock):
    counter = {"n": 0}

    def _say(llm, text, *, thread="THR003", driver="DRV013", ext=None):
        counter["n"] += 1
        return loop.handle_message(
            working_db,
            thread_id=thread,
            driver_id=driver,
            text=text,
            external_message_id=ext or f"hb-{counter['n']}",
            llm=llm,
            clock=clock,
            settings=settings,
        )

    return _say


def c(action, **args):
    return ToolChoice(action=action, arguments=args)


def state_of(conn, thread="THR003"):
    return loop.thread_state_of(conn, thread)


def handoffs(conn):
    return conn.execute(
        "SELECT handoff_id, reason_code, taken_by FROM handoffs ORDER BY created_at, rowid"
    ).fetchall()


def actions(conn, handoff_id):
    return [
        (r["actor"], r["action"])
        for r in conn.execute(
            "SELECT actor, action FROM case_actions WHERE handoff_id = ? ORDER BY rowid",
            (handoff_id,),
        )
    ]


def resolution(conn, handoff_id):
    return conn.execute(
        "SELECT outcome, note, resolved_by FROM case_resolutions WHERE handoff_id = ?",
        (handoff_id,),
    ).fetchone()


def act(conn, clock, settings, action, handoff_id, reviewer="DESK", **body):
    return casework.run(
        conn, action, handoff_id, reviewer, body, f"test-{action}-{handoff_id}", clock, settings
    )


def escalate_no_slot(world, say, llm_facts=(), choices=()):
    """THR003 escalates as NO_FEASIBLE_SLOT after a real search at 20:30 finds nothing."""
    world.options = []
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="20:30", intent="REPORT_DELAY"), *llm_facts],
        choices=[c("identify_shipment"), c("search_options"), *choices],
    )
    say(llm, "ETA 8:30 pm", ext="hb-esc")
    return llm


# --------------------------------------------------------------------------- 1. model reasons


def test_model_escalating_no_feasible_slot_is_refused_and_search_shows_options(
    world, say, working_db
):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="REPORT_DELAY")],
        choices=[
            c("identify_shipment"),
            c("escalate", reason="NO_FEASIBLE_SLOT"),
            c("search_options"),
        ],
    )
    reply = say(llm, "Reaching 11:20", ext="hb-m1")
    assert handoffs(working_db) == []
    assert state_of(working_db) is ThreadState.OPTIONS_SHOWN and "D4" in reply
    steps = loop.turn_trace(working_db, "hb-m1")["steps"]
    esc = next(s for s in steps if s["tool"] == "escalate")
    assert esc["verdict"] == "refused" and "NO_FEASIBLE_SLOT" in esc["why"]


@pytest.mark.parametrize(
    "reason",
    [
        "NO_FEASIBLE_SLOT",
        "NEEDS_APPROVAL",
        "PERISHABLE_URGENT",
        "SHIPMENT_UNRESOLVED",
        "LLM_FAILURE",
        "MADE_UP",
        None,
    ],
)
def test_every_reason_the_model_may_not_use_is_refused(world, say, working_db, reason):
    args = {"reason": reason} if reason is not None else {}
    llm = FakeLLM(
        facts=[DriverFacts(intent="REPORT_DELAY", vague_time=True)],
        choices=[c("identify_shipment"), c("escalate", **args), c("reply")],
    )
    say(llm, "I might be late", ext="hb-r")
    assert handoffs(working_db) == []
    assert state_of(working_db) is ThreadState.IDENTIFIED
    (esc,) = [s for s in loop.turn_trace(working_db, "hb-r")["steps"] if s["tool"] == "escalate"]
    assert esc["verdict"] == "refused" and esc["decided_by"] == "code"


@pytest.mark.parametrize("reason", ["DRIVER_REQUEST", "SAFETY", "CONTRADICTORY_DATA"])
def test_the_models_own_reasons_still_escalate(world, say, working_db, reason):
    llm = FakeLLM(
        facts=[DriverFacts(intent="OTHER")],
        choices=[c("identify_shipment"), c("escalate", reason=reason)],
    )
    say(llm, "the paperwork says another warehouse")
    assert [h["reason_code"] for h in handoffs(working_db)] == [reason]
    assert state_of(working_db) is ThreadState.ESCALATED


def test_tool_choice_prompt_offers_only_the_models_reasons():
    from setuhaul.agent import prompts

    enum = prompts.TOOL_SPECS["escalate"]["input_schema"]["properties"]["reason"]["enum"]
    assert set(enum) == {"DRIVER_REQUEST", "SAFETY", "CONTRADICTORY_DATA"}
    assert "never escalate for capacity" in " ".join(prompts.CHOOSE_SYSTEM.lower().split())


# --------------------------------------------------------------------------- 2. hand-back


def test_no_slot_thread_reopens_on_a_new_time_with_audit_entries(world, say, working_db):
    llm = escalate_no_slot(
        world,
        say,
        llm_facts=[DriverFacts(eta_time="13:00", intent="REPORT_DELAY")],
        choices=[c("search_options")],
    )
    assert state_of(working_db) is ThreadState.ESCALATED
    ((hid, reason, _),) = handoffs(working_db)
    assert reason == "NO_FEASIBLE_SLOT"

    world.options = [fakes.option("X", "D4", ONE)]
    reply = say(llm, "actually I can reach by 13:00", ext="hb-new")
    assert state_of(working_db) is ThreadState.OPTIONS_SHOWN and "D4" in reply
    assert actions(working_db, hid) == [
        (review.AGENT_ACTOR, "TAKE"),
        (review.AGENT_ACTOR, "RESOLVE"),
    ]
    out = resolution(working_db, hid)
    assert out["outcome"] == "OTHER" and out["resolved_by"] == review.AGENT_ACTOR
    assert "new details" in out["note"]
    assert handoffs(working_db)[0]["taken_by"] == review.AGENT_ACTOR
    trace = loop.turn_trace(working_db, "hb-new")
    step = trace["steps"][0]
    assert step["tool"] == "reopen" and step["picked_by"] == "code"
    assert step["decided_by"] == "code" and step["verdict"] == "ran"
    assert step["result"]["case"] == hid and step["result"]["closed_by_agent"] is True
    assert (trace["state_before"], trace["state_after"]) == ("ESCALATED", "OPTIONS_SHOWN")


def test_agent_close_is_idempotent_on_a_replayed_message(world, say, working_db):
    llm = escalate_no_slot(
        world,
        say,
        llm_facts=[DriverFacts(eta_time="13:00", intent="REPORT_DELAY")],
        choices=[c("search_options")],
    )
    world.options = [fakes.option("X", "D4", ONE)]
    a = say(llm, "reach 13:00", ext="hb-dup")
    b = say(llm, "reach 13:00", ext="hb-dup")
    ((hid, _, _),) = handoffs(working_db)
    assert a == b and len(actions(working_db, hid)) == 2


@pytest.mark.parametrize(
    ("first", "reason"),
    [
        (DriverFacts(safety_concern=True), "SAFETY"),
        (DriverFacts(intent="TALK_TO_PERSON"), "DRIVER_REQUEST"),
    ],
)
def test_safety_and_talk_to_a_person_stay_escalated(world, say, working_db, first, reason):
    world.options = [fakes.option("X", "D4", ONE)]
    llm = FakeLLM(
        facts=[first, DriverFacts(eta_time="13:00", intent="REPORT_DELAY")],
        choices=[c("reply")],
    )
    say(llm, "first message")
    say(llm, "I can reach by 13:00", ext="hb-stay")
    ((hid, got, taken_by),) = handoffs(working_db)
    assert got == reason and taken_by is None
    assert state_of(working_db) is ThreadState.ESCALATED
    assert actions(working_db, hid) == [] and resolution(working_db, hid) is None
    step = loop.turn_trace(working_db, "hb-stay")["steps"][0]
    assert step["tool"] == "reopen" and step["verdict"] == "refused"
    assert step["decided_by"] == "code"


def test_case_a_person_has_taken_stays_with_that_person(world, say, working_db, clock, settings):
    llm = escalate_no_slot(
        world,
        say,
        llm_facts=[DriverFacts(eta_time="13:00", intent="REPORT_DELAY")],
        choices=[c("reply")],
    )
    ((hid, _, _),) = handoffs(working_db)
    act(working_db, clock, settings, "take", hid, reviewer="CON003")
    world.options = [fakes.option("X", "D4", ONE)]
    say(llm, "I can reach by 13:00")
    assert state_of(working_db) is ThreadState.ESCALATED
    assert handoffs(working_db)[0]["taken_by"] == "CON003"
    assert actions(working_db, hid) == [("CON003", "TAKE")]
    assert resolution(working_db, hid) is None


def test_driver_will_call_returns_the_thread_and_the_agent_writes_nothing(
    world, say, working_db, clock, settings
):
    # A person-only reason (the driver asked for a person), closed on /cases as DRIVER_WILL_CALL.
    world.options = [fakes.option("X", "D4", ONE)]
    llm = FakeLLM(
        facts=[
            DriverFacts(intent="TALK_TO_PERSON"),
            DriverFacts(eta_time="13:00", intent="REPORT_DELAY"),
        ],
        choices=[c("identify_shipment"), c("search_options")],
    )
    say(llm, "connect me to the manager")
    ((hid, _, _),) = handoffs(working_db)
    act(working_db, clock, settings, "take", hid)
    act(working_db, clock, settings, "resolve", hid, outcome="DRIVER_WILL_CALL")
    before = actions(working_db, hid)

    reply = say(llm, "ok I reach 13:00, any slot?", ext="hb-back")
    assert state_of(working_db) is ThreadState.OPTIONS_SHOWN and "D4" in reply
    assert actions(working_db, hid) == before == [("DESK", "TAKE"), ("DESK", "RESOLVE")]
    assert resolution(working_db, hid)["resolved_by"] == "DESK"
    step = loop.turn_trace(working_db, "hb-back")["steps"][0]
    assert step["tool"] == "reopen" and step["result"]["closed_by_agent"] is False


def test_cancelled_load_stays_closed(world, say, working_db, clock, settings):
    llm = escalate_no_slot(
        world,
        say,
        llm_facts=[DriverFacts(eta_time="13:00", intent="REPORT_DELAY")],
        choices=[c("reply")],
    )
    ((hid, _, _),) = handoffs(working_db)
    act(working_db, clock, settings, "take", hid)
    act(working_db, clock, settings, "resolve", hid, outcome="CANCELLED_LOAD")
    world.options = [fakes.option("X", "D4", ONE)]
    say(llm, "I can reach by 13:00")
    assert state_of(working_db) is ThreadState.ESCALATED
    assert len(actions(working_db, hid)) == 2


def test_coordinator_cannot_take_a_case_the_agent_closed(world, say, working_db, clock, settings):
    llm = escalate_no_slot(
        world,
        say,
        llm_facts=[DriverFacts(eta_time="13:00", intent="REPORT_DELAY")],
        choices=[c("search_options")],
    )
    world.options = [fakes.option("X", "D4", ONE)]
    say(llm, "I can reach by 13:00")
    ((hid, _, _),) = handoffs(working_db)
    with pytest.raises(casework.CaseError) as err:
        act(working_db, clock, settings, "take", hid, reviewer="CON003")
    assert err.value.status == 409 and "resolved" in err.value.message


def test_nobody_can_act_as_the_agent_on_cases(world, say, working_db, clock, settings):
    escalate_no_slot(world, say)
    ((hid, _, _),) = handoffs(working_db)
    with pytest.raises(casework.CaseError) as err:
        act(working_db, clock, settings, "take", hid, reviewer=review.AGENT_ACTOR)
    assert err.value.status == 422
    assert actions(working_db, hid) == []


def test_message_without_new_details_does_not_reopen(world, say, working_db):
    llm = escalate_no_slot(
        world, say, llm_facts=[DriverFacts(intent="OTHER")], choices=[c("reply")]
    )
    say(llm, "ok thanks", ext="hb-thanks")
    assert state_of(working_db) is ThreadState.ESCALATED
    assert loop.turn_trace(working_db, "hb-thanks")["steps"] == []


# --------------------------------------------------------------------------- 3. question limit


VAGUE = [
    DriverFacts(intent="REPORT_DELAY", vague_time=True),
    DriverFacts(intent="OTHER", vague_time=True),
    DriverFacts(intent="OTHER"),
]


def test_driver_vague_three_times_gets_slots_from_the_backend_eta(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=VAGUE,
        choices=[c("identify_shipment"), c("reply"), c("reply"), c("reply")],
    )
    first = say(llm, "I might be late", ext="hb-v1")
    assert state_of(working_db) is ThreadState.IDENTIFIED and "D4" not in first
    say(llm, "not sure", ext="hb-v2")
    reply = say(llm, "don't know yet", ext="hb-v3")
    assert handoffs(working_db) == []
    assert state_of(working_db) is ThreadState.OPTIONS_SHOWN and "D4" in reply
    assert "planned arrival" in reply and "?" in reply.splitlines()[-1]
    step = loop.turn_trace(working_db, "hb-v3")["steps"][-1]
    assert (step["tool"], step["picked_by"], step["decided_by"]) == (
        "search_options",
        "code",
        "code",
    )
    (raw,) = working_db.execute(
        "SELECT result_json FROM idempotency WHERE idem_key LIKE 'tool:search_options:%'"
    ).fetchone()
    assert json.loads(raw)["eta"]["confidence"] == "LOW"


def test_question_limit_search_with_nothing_escalates_no_feasible_slot(world, say, working_db):
    world.options = []
    llm = FakeLLM(facts=VAGUE, choices=[c("identify_shipment"), c("reply"), c("reply"), c("reply")])
    for i, text in enumerate(("I might be late", "not sure", "don't know")):
        say(llm, text, ext=f"hb-n{i}")
    assert [h["reason_code"] for h in handoffs(working_db)] == ["NO_FEASIBLE_SLOT"]


def test_question_limit_never_searches_an_unfixed_breakdown(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    broken = DriverFacts(delay_reason="BREAKDOWN", cause_resolved=False, intent="REPORT_DELAY")
    llm = FakeLLM(
        facts=[broken, broken, broken],
        choices=[c("identify_shipment"), c("reply"), c("reply"), c("reply")],
    )
    for i, text in enumerate(("tyre burst", "mechanic coming", "still waiting")):
        reply = say(llm, text, ext=f"hb-b{i}")
    assert "D4" not in reply
    assert state_of(working_db) is ThreadState.IDENTIFIED
    (searches,) = working_db.execute(
        "SELECT COUNT(*) FROM idempotency WHERE idem_key LIKE 'tool:search_options:%'"
    ).fetchone()
    assert searches == 0
    assert all(h["reason_code"] != "LLM_FAILURE" for h in handoffs(working_db))


def test_question_limit_with_unknown_shipment_still_escalates_unresolved(world, say, working_db):
    llm = FakeLLM(
        facts=[DriverFacts(intent="REPORT_DELAY")] * 3,
        choices=[c("identify_shipment")] * 3,
    )
    for text in ("late", "I said late", "running late today"):
        say(llm, text, thread="THR010", driver="DRV004")
    assert [h["reason_code"] for h in handoffs(working_db)] == ["SHIPMENT_UNRESOLVED"]


# --------------------------------------------------------------------------- real seed data


@pytest.fixture
def real(working_db, settings):
    """The real repo/domain/capacity on the seed (no fakes): what the demo runs."""

    def _say(llm, text, *, thread, driver, ext, at=SNAPSHOT_TS):
        return loop.handle_message(
            working_db,
            thread_id=thread,
            driver_id=driver,
            text=text,
            external_message_id=ext,
            llm=llm,
            clock=FixedClock(at),
            settings=settings,
        )

    return _say


def test_drv013_vague_three_times_gets_real_slots_from_the_backend_eta(real, working_db):
    # SHP1013: ETA008 (11:00) on record; at 10:15 code searches from it, LOW, and finds slots.
    t = "WEB-0000aaaa-DRV013"
    llm = FakeLLM(facts=VAGUE, choices=[c("identify_shipment"), c("reply"), c("reply"), c("reply")])
    real(llm, "I might be late", thread=t, driver="DRV013", ext="r-v1")
    real(llm, "not sure", thread=t, driver="DRV013", ext="r-v2")
    reply = real(llm, "no idea yet", thread=t, driver="DRV013", ext="r-v3")
    assert handoffs(working_db) == []
    assert state_of(working_db, t) is ThreadState.OPTIONS_SHOWN
    assert "planned arrival" in reply
    (raw,) = working_db.execute(
        "SELECT result_json FROM idempotency WHERE idem_key LIKE 'tool:search_options:%'"
    ).fetchone()
    out = json.loads(raw)
    assert out["eta"]["confidence"] == "LOW" and out["options"]


def test_drv015_reefer_escalates_perishable_and_stays_after_a_new_time(real, working_db):
    # L6 at 16:30: SHP1015's reefer dock is unavailable after 18:30, so code hands off.
    t = "WEB-0000bbbb-DRV015"
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="18:30", delay_reason="TRAFFIC", intent="REPORT_DELAY"),
            DriverFacts(eta_time="17:00", intent="REPORT_DELAY"),
        ],
        choices=[c("identify_shipment"), c("search_options"), c("reply")],
    )
    real(
        llm,
        "ETA 6:30, can the reefer unload?",
        thread=t,
        driver="DRV015",
        ext="r-l6",
        at=EVENING_TS,
    )
    ((hid, reason, _),) = handoffs(working_db)
    assert reason == "PERISHABLE_URGENT"
    real(llm, "now I can reach 17:00", thread=t, driver="DRV015", ext="r-l6b", at=EVENING_TS)
    assert state_of(working_db, t) is ThreadState.ESCALATED
    assert actions(working_db, hid) == [] and resolution(working_db, hid) is None


def test_timeline_shows_the_reopen_and_the_agents_close_as_code(real, working_db):
    # SHP1013 at 20:30: nothing fits today, so code hands off; at 11:30 (a new time) the agent
    # closes the untaken case and searches again.
    from setuhaul.web import timeline

    t = "WEB-0000cccc-DRV013"
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="23:30", intent="REPORT_DELAY"),
            DriverFacts(eta_time="11:30", intent="REPORT_DELAY"),
        ],
        choices=[c("identify_shipment"), c("search_options"), c("search_options")],
    )
    real(llm, "reaching 23:30", thread=t, driver="DRV013", ext="r-t1")
    ((hid, reason, _),) = handoffs(working_db)
    assert reason == "NO_FEASIBLE_SLOT"
    real(llm, "sorry, 11:30", thread=t, driver="DRV013", ext="r-t2")
    assert state_of(working_db, t) is ThreadState.OPTIONS_SHOWN

    events = timeline.build(working_db, shipment_id="SHP1013")["events"]
    reopen = [e for e in events if e.get("tool") == "reopen"]
    assert [e["tag"] for e in reopen] == ["Code"]  # no "AI picked" event for a code step
    assert "Took the chat back" in reopen[0]["text"] and hid in reopen[0]["text"]
    agent = [e for e in events if e["kind"] in ("case_take", "case_resolve")]
    assert agent and all(e["tag"] == "Code" for e in agent)
    assert all("the SetuHaul agent" in e["text"] for e in agent)


def test_agent_close_loses_to_a_person_who_took_the_case_first(
    world, say, working_db, clock, settings
):
    # The race inside agent_close: the guarded UPDATE finds taken_by set and writes nothing.
    escalate_no_slot(world, say)
    ((hid, _, _),) = handoffs(working_db)
    act(working_db, clock, settings, "take", hid, reviewer="CON003")
    closed = casework.agent_close(working_db, hid, key="race", note="x", now=SNAPSHOT_TS)
    assert closed is False
    assert actions(working_db, hid) == [("CON003", "TAKE")] and resolution(working_db, hid) is None
