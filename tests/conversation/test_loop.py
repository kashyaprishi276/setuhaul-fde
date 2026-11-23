"""The conversation loop with FakeLLM and a faked Track A (repo/domain/capacity).

Seed IDs: L1 THR011/DRV001/SHP1017 · L2 THR003/DRV013/SHP1013 and THR010/DRV004 (two live
shipments, A18) · A20 THR001→THR009 duplicate · L6 SHP1015 reefer."""

from datetime import timedelta

import pytest
import trackb_fakes as fakes

from setuhaul import capacity, repo
from setuhaul.agent import loop
from setuhaul.agent.errors import LLMFailure
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.contracts import (
    ConfirmOutcome,
    ConfirmResult,
    DriverFacts,
    HoldOutcome,
    HoldResult,
    ThreadState,
    ToolChoice,
    Verdict,
)
from setuhaul.domain import eta, feasibility, priority

pytestmark = pytest.mark.integration

NOON = SNAPSHOT_TS.replace(hour=12, minute=0)
ONE = SNAPSHOT_TS.replace(hour=13, minute=0)


class World:
    """Fake Track A: options to return, and what capacity does."""

    def __init__(self):
        self.options = []
        self.hold_outcomes = []  # pop per call; default HELD
        self.confirm_outcome = ConfirmOutcome.CONFIRMED
        self.hold_calls = []
        self.confirm_calls = []
        self.release_calls = []


@pytest.fixture
def world(monkeypatch, working_db):
    w = World()
    monkeypatch.setattr(repo, "load_shipment_context", fakes.shipment_context)
    monkeypatch.setattr(repo, "live_shipments_for_driver", fakes.live_shipments)
    monkeypatch.setattr(repo, "latest_eta_update", lambda conn, sid: None)
    monkeypatch.setattr(repo, "load_facility_snapshot", lambda conn, fid, as_of: "SNAP")
    monkeypatch.setattr(
        eta, "estimate_eta", lambda ctx, f, u, now, s: fakes.eta_estimate(ctx.shipment_id, now)
    )

    def evaluate(ctx, est, snap, now, settings, latest_finish=None):
        return [
            o.model_copy(
                update={
                    "shipment_id": ctx.shipment_id,
                    "option_id": f"{ctx.shipment_id}:{o.slot_ids[0]}",
                }
            )
            for o in w.options
        ]

    monkeypatch.setattr(feasibility, "evaluate_options", evaluate)
    monkeypatch.setattr(
        priority,
        "rank_options",
        lambda ctx, opts, snap: [o.model_copy(update={"rank": i + 1}) for i, o in enumerate(opts)],
    )

    def hold(conn, option, *, key, thread_id, clock, settings):
        w.hold_calls.append(option.option_id)
        outcome = w.hold_outcomes.pop(0) if w.hold_outcomes else HoldOutcome.HELD
        if outcome is HoldOutcome.HELD:
            hold_id = f"HOLD-{len(w.hold_calls)}"
            slot = conn.execute(
                "SELECT slot_id FROM appointment_slots WHERE dock_id = ? AND slot_start_ts = ?",
                (option.dock_id, option.slot_start.isoformat()),
            ).fetchone()[0]
            now = clock.now().isoformat()
            conn.execute(
                "INSERT INTO holds (hold_id, shipment_id, thread_id, dock_id, first_slot_id, "
                "unload_start_ts, unload_end_ts, hold_status, expires_at, idempotency_key, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?, 'ACTIVE', ?, ?, ?, ?)",
                (
                    hold_id,
                    option.shipment_id,
                    thread_id,
                    option.dock_id,
                    slot,
                    option.unload_start.isoformat(),
                    option.unload_end.isoformat(),
                    (clock.now() + timedelta(minutes=5)).isoformat(),
                    key,
                    now,
                    now,
                ),
            )
            return HoldResult(
                outcome=outcome,
                hold_id=hold_id,
                option=option,
                expires_at=clock.now() + timedelta(minutes=5),
            )
        return HoldResult(outcome=outcome, option=option)

    def confirm(conn, hold_id, *, key, clock, settings):
        w.confirm_calls.append(hold_id)
        if w.confirm_outcome is ConfirmOutcome.CONFIRMED:
            return ConfirmResult(outcome=w.confirm_outcome, appointment_id="APT-NEW")
        return ConfirmResult(outcome=w.confirm_outcome)

    monkeypatch.setattr(capacity, "hold_option", hold)
    monkeypatch.setattr(capacity, "confirm_hold", confirm)
    monkeypatch.setattr(
        capacity,
        "release_hold",
        lambda conn, hold_id, *, key, clock: w.release_calls.append(hold_id) or True,
    )
    return w


@pytest.fixture
def say(working_db, settings):
    clock = FixedClock(SNAPSHOT_TS)
    counter = {"n": 0}

    def _say(llm, text, *, thread="THR011", driver="DRV001", ext=None):
        counter["n"] += 1
        return loop.handle_message(
            working_db,
            thread_id=thread,
            driver_id=driver,
            text=text,
            external_message_id=ext or f"test-{counter['n']}",
            llm=llm,
            clock=clock,
            settings=settings,
        )

    _say.clock = clock
    return _say


def state_of(conn, thread):
    return loop.thread_state_of(conn, thread)


def c(action, **args):
    return ToolChoice(action=action, arguments=args)


# --------------------------------------------------------------------------- L1


def test_l1_asking_shows_options_and_holds_nothing(world, say, working_db):
    world.options = [fakes.option("X", "D4", ONE), fakes.option("X", "D1", ONE)]
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="12:45", earliest_wanted="13:00", intent="ASK_OPTIONS")],
        choices=[c("identify_shipment"), c("search_options")],
    )
    reply = say(llm, "What slots are possible after 1 PM if I reach around 12:45?")
    assert state_of(working_db, "THR011") is ThreadState.OPTIONS_SHOWN
    assert "D4" in reply and "D1" in reply and "12:50" in reply  # report-by times
    assert world.hold_calls == []


def test_l1_model_cannot_hold_without_a_pick(world, say, working_db):
    world.options = [fakes.option("X", "D4", ONE)]
    llm = FakeLLM(
        facts=[DriverFacts(intent="ASK_OPTIONS", eta_time="12:45"), DriverFacts(intent="OTHER")],
        choices=[
            c("identify_shipment"),
            c("search_options"),
            c("hold_option", option=1),
            c("reply"),
        ],
    )
    say(llm, "What slots after 1 PM?")
    say(llm, "ok thanks")
    assert world.hold_calls == []
    assert state_of(working_db, "THR011") is ThreadState.OPTIONS_SHOWN


def test_pick_hold_then_yes_books_with_gate_time(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON), fakes.option("X", "D1", ONE)]
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="11:20", intent="REPORT_DELAY"),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=2),
            DriverFacts(intent="CONFIRM"),
        ],
        choices=[
            c("identify_shipment"),
            c("search_options"),
            c("hold_option", option=2),
            c("confirm_hold"),
        ],
    )
    say(llm, "Reaching 11:20")
    held = say(llm, "2")
    assert state_of(working_db, "THR011") is ThreadState.HELD
    assert world.hold_calls == ["SHP1017:SLOT-D1-1300"] and "10:20" in held  # expires
    booked = say(llm, "yes book it")
    assert state_of(working_db, "THR011") is ThreadState.CONFIRMED
    assert world.confirm_calls == ["HOLD-1"]
    assert "D1" in booked and "12:50" in booked and "13:00" in booked


def test_no_booking_without_a_clear_yes(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="11:20", intent="REPORT_DELAY"),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
            DriverFacts(intent="OTHER"),
        ],
        choices=[
            c("identify_shipment"),
            c("search_options"),
            c("hold_option"),
            c("confirm_hold"),
            c("reply"),
        ],
    )
    say(llm, "Reaching 11:20")
    say(llm, "1")
    say(llm, "hmm let me think")
    assert world.confirm_calls == []
    assert state_of(working_db, "THR011") is ThreadState.HELD


# --------------------------------------------------------------------------- L2


def test_l2_two_live_shipments_asks_which_thr010(world, say, working_db):
    llm = FakeLLM(
        facts=[
            DriverFacts(delay_minutes=45, vague_time=True, intent="REPORT_DELAY"),
            DriverFacts(intent="OTHER", chosen_option=1),
        ],
        choices=[c("identify_shipment"), c("identify_shipment"), c("reply")],
    )
    reply = say(llm, "I will be late by 45 minutes.", thread="THR010", driver="DRV004")
    assert "SHP1004" in reply and "SHP1020" in reply
    assert state_of(working_db, "THR010") is ThreadState.NEW
    say(llm, "the first one", thread="THR010", driver="DRV004")
    row = working_db.execute(
        "SELECT state, shipment_id FROM thread_state WHERE thread_id='THR010'"
    ).fetchone()
    assert (row[0], row[1]) == ("IDENTIFIED", "SHP1004")
    assert world.hold_calls == []


def test_l2_missing_fact_is_asked_before_search_thr003(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[DriverFacts(delay_minutes=60, vague_time=True, intent="REPORT_DELAY")],
        choices=[c("identify_shipment"), c("reply")],
        words=[
            "Is the hour counted from now or from your slot? What time will you reach the gate?"
        ],
    )
    reply = say(llm, "I am late by one hour.", thread="THR003", driver="DRV013")
    assert state_of(working_db, "THR003") is ThreadState.IDENTIFIED
    assert "?" in reply
    (searches,) = working_db.execute(
        "SELECT COUNT(*) FROM idempotency WHERE idem_key LIKE 'tool:search_options:%'"
    ).fetchone()
    assert searches == 0


def test_unfixed_breakdown_blocks_search(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[DriverFacts(delay_reason="BREAKDOWN", cause_resolved=False, intent="REPORT_DELAY")],
        choices=[c("identify_shipment"), c("search_options"), c("reply")],
    )
    say(llm, "Tyre burst, mechanic coming", thread="THR003", driver="DRV013")
    assert state_of(working_db, "THR003") is ThreadState.IDENTIFIED


# --------------------------------------------------------------------------- guards


def test_disallowed_tool_is_refused(world, say, working_db):
    llm = FakeLLM(
        facts=[DriverFacts(intent="CONFIRM")],
        choices=[c("confirm_hold"), c("reply")],
    )
    say(llm, "yes")
    assert world.confirm_calls == []
    assert state_of(working_db, "THR011") is ThreadState.NEW


def test_reply_check_falls_back_to_template(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="REPORT_DELAY")],
        choices=[c("identify_shipment"), c("search_options")],
        words=["Go to D2 at 12:00", "Go to D9 at 14:15"],  # invented docks and times
    )
    reply = say(llm, "Reaching 11:20")
    assert "D4" in reply and "11:50" in reply and "D2" not in reply and "D9" not in reply


# --------------------------------------------------------------------------- duplicates


def test_same_external_id_replays_without_llm(world, say):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="REPORT_DELAY")],
        choices=[c("identify_shipment"), c("search_options")],
    )
    a = say(llm, "Reaching 11:20", ext="wa-9001")
    n = len(llm.calls)
    b = say(llm, "Reaching 11:20", ext="wa-9001")
    assert a == b and len(llm.calls) == n


def test_a20_resend_under_new_id_in_new_thread_is_a_duplicate(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="ASK_OPTIONS")],
        choices=[c("identify_shipment"), c("search_options")],
    )
    text = "Traffic after Shahpura. Reaching around 11:20. Any slot after 12?"
    a = say(llm, text, thread="THR001", driver="DRV006", ext="wa-9001")
    b = say(llm, text + "  ", thread="THR009", driver="DRV006", ext="wa-9009")
    assert a == b
    dup = working_db.execute(
        "SELECT is_duplicate FROM chat_messages WHERE external_message_id = 'wa-9009' "
        "AND sender_type = 'DRIVER' AND thread_id = 'THR009' AND chat_message_id LIKE 'CM-%'"
    ).fetchone()
    assert dup[0] == 1


def test_duplicate_window_expires(world, say):
    world.options = [fakes.option("X", "D4", NOON)]
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="11:20", intent="ASK_OPTIONS")] * 2,
        choices=[c("identify_shipment"), c("search_options"), c("search_options")],
    )
    say(llm, "Reaching 11:20", ext="a")
    say.clock.advance(timedelta(minutes=11))
    say(llm, "Reaching 11:20", ext="b")
    assert sum(1 for k, _ in llm.calls if k == "extract") == 2


# --------------------------------------------------------------------------- escalation


class FailingLLM(FakeLLM):
    def extract(self, **kw):
        raise LLMFailure("timeout")


def test_llm_failure_escalates(world, say, working_db):
    reply = say(FailingLLM(), "anything")
    assert state_of(working_db, "THR011") is ThreadState.ESCALATED
    (reason,) = working_db.execute("SELECT reason_code FROM handoffs").fetchone()
    assert reason == "LLM_FAILURE" and reply


def test_safety_escalates_urgently(world, say, working_db):
    llm = FakeLLM(facts=[DriverFacts(safety_concern=True)])
    say(llm, "accident on highway, I am hurt", thread="THR003", driver="DRV013")
    row = working_db.execute("SELECT reason_code, urgency FROM handoffs").fetchone()
    assert tuple(row) == ("SAFETY", "URGENT")


def test_talk_to_person_escalates(world, say, working_db):
    llm = FakeLLM(facts=[DriverFacts(intent="TALK_TO_PERSON")])
    say(llm, "connect me to the manager")
    assert working_db.execute("SELECT reason_code FROM handoffs").fetchone()[0] == "DRIVER_REQUEST"


def test_only_approval_options_escalates_needs_approval(world, say, working_db):
    world.options = [fakes.option("X", "D2", NOON.replace(hour=21), verdict=Verdict.NEEDS_APPROVAL)]
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="20:30", intent="REPORT_DELAY")],
        choices=[c("identify_shipment"), c("search_options")],
    )
    say(llm, "ETA 8:30 pm", thread="THR003", driver="DRV013")
    row = working_db.execute("SELECT reason_code, record_json FROM handoffs").fetchone()
    assert row[0] == "NEEDS_APPROVAL" and "D2 21:00" in row[1]


def test_l6_reefer_with_no_slot_is_perishable_urgent(world, say, working_db):
    world.options = []
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="06:30", delay_reason="TRAFFIC", intent="REPORT_DELAY")],
        choices=[c("identify_shipment"), c("search_options")],
    )
    say(
        llm,
        "Evening traffic. ETA 6:30. Can the reefer unload tonight?",
        thread="THR005",
        driver="DRV015",
    )
    row = working_db.execute("SELECT reason_code, urgency FROM handoffs").fetchone()
    assert tuple(row) == ("PERISHABLE_URGENT", "URGENT")
    assert state_of(working_db, "THR005") is ThreadState.ESCALATED


def test_third_unanswered_question_escalates(world, say, working_db):
    llm = FakeLLM(
        facts=[DriverFacts(intent="OTHER")] * 3,
        choices=[c("identify_shipment"), c("identify_shipment"), c("identify_shipment")],
    )
    for text in ("late", "I said late", "running late today"):
        say(llm, text, thread="THR010", driver="DRV004")
    assert working_db.execute("SELECT reason_code FROM handoffs").fetchone()[0] == (
        "SHIPMENT_UNRESOLVED"
    )


# --------------------------------------------------------------------------- world changes


def test_hold_taken_by_other_shows_fresh_options(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON), fakes.option("X", "D1", ONE)]
    world.hold_outcomes = [HoldOutcome.TAKEN_BY_OTHER]
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="11:20", intent="REPORT_DELAY"),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
        ],
        choices=[
            c("identify_shipment"),
            c("search_options"),
            c("hold_option"),
            c("search_options"),
        ],
    )
    say(llm, "Reaching 11:20")
    world.options = [fakes.option("X", "D1", ONE)]
    reply = say(llm, "1")
    assert "D4" in reply and "D1" in reply  # the lost slot and the fresh option
    assert state_of(working_db, "THR011") is ThreadState.OPTIONS_SHOWN


def test_expired_hold_on_confirm_is_explained(world, say, working_db):
    world.options = [fakes.option("X", "D4", NOON)]
    world.confirm_outcome = ConfirmOutcome.EXPIRED
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="11:20", intent="REPORT_DELAY"),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
            DriverFacts(intent="CONFIRM"),
        ],
        choices=[
            c("identify_shipment"),
            c("search_options"),
            c("hold_option"),
            c("confirm_hold"),
            c("reply"),
        ],
    )
    say(llm, "Reaching 11:20")
    say(llm, "1")
    reply = say(llm, "yes")
    assert "D4" in reply and state_of(working_db, "THR011") is ThreadState.IDENTIFIED


# --------------------------------------------------------------------------- web threads, cap


def test_web_thread_rows_are_created(world, say, working_db):
    llm = FakeLLM(facts=[DriverFacts(intent="OTHER")], choices=[c("identify_shipment"), c("reply")])
    say(llm, "hello", thread="WEB-1a2b3c4d-DRV013", driver="DRV013")
    t = working_db.execute(
        "SELECT driver_id, thread_status FROM chat_threads WHERE thread_id='WEB-1a2b3c4d-DRV013'"
    ).fetchone()
    assert t[0] == "DRV013"
    assert state_of(working_db, "WEB-1a2b3c4d-DRV013") is ThreadState.IDENTIFIED


def test_thread_of_another_driver_is_rejected(world, say):
    with pytest.raises(ValueError):
        say(FakeLLM(), "hi", thread="THR011", driver="DRV013")


def test_turn_cap(world, working_db, settings):
    from dataclasses import replace

    capped = replace(settings, max_turns_per_session=1)
    llm = FakeLLM(facts=[DriverFacts(intent="OTHER")], choices=[c("reply")])
    kw = dict(
        thread_id="THR011",
        driver_id="DRV001",
        llm=llm,
        clock=FixedClock(SNAPSHOT_TS),
        settings=capped,
    )
    loop.handle_message(working_db, text="a", external_message_id="x1", **kw)
    reply = loop.handle_message(working_db, text="b", external_message_id="x2", **kw)
    assert "limit" in reply
