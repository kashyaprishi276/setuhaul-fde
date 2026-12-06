"""The conversation loop: one inbound driver message in, one reply out.

Per message (docs/state-model.md §3–4):
  1. Idempotency: the same external_message_id, or the same driver + normalised text within
     10 minutes (A20: a repeat under a new id, even in a new thread), returns the stored reply.
  2. The LLM extracts facts (structured, merged with earlier turns).
  3. Code-owned triggers first: safety → SAFETY, "talk to a person" → DRIVER_REQUEST. An
     escalated thread that gets new details (a time, a delay, a shipment reference, a delay or
     options request) may go back to the agent: code decides from its latest case (D27,
     domain/review.handback), and closes an untaken NO_FEASIBLE_SLOT / SHIPMENT_UNRESOLVED /
     LLM_FAILURE case itself, guarded and audited as /cases does.
  4. Up to MAX_STEPS tool steps: the LLM picks one tool; code refuses anything the thread state
     does not allow or the driver has not asked for (no hold without a pick, no booking without a
     yes, no escalation for a reason only code may give), fills every ID from thread state, runs
     the tool, moves the state.
  5. Code builds the reply content; the LLM words it; the D8 check rejects missing or invented
     docks/times (one re-word, then the deterministic template).
  6. Question limit (D12, D27): after the third clarifying question, code searches from the
     backend ETA (LOW) when the shipment is known and the driver reported a delay; an unknown
     shipment escalates SHIPMENT_UNRESOLVED; anything else (e.g. an unfixed breakdown) is asked.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from setuhaul import casework, repo, tools
from setuhaul.agent import extraction, replies
from setuhaul.agent import state as states
from setuhaul.agent.errors import LLMFailure
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.contracts import (
    ConfirmOutcome,
    ConfirmResult,
    DriverFacts,
    EscalationReason,
    HandoffRecord,
    HoldOutcome,
    HoldResult,
    LLMClient,
    SlotOption,
    ThreadState,
    ToolChoice,
)
from setuhaul.db import transaction
from setuhaul.domain import review
from setuhaul.escalation import recipient_label
from setuhaul.log import bind, get_logger

log = get_logger(__name__)

MAX_STEPS = 4
MAX_CLARIFICATIONS = 2  # the third question in a row hits the limit (decision 12, D27)
DUPLICATE_WINDOW_MIN = 10
AGENT_REF = review.AGENT_ACTOR  # "setuhaul-agent": chat sender and /cases actor (D27)

# The only hand-offs the model may start (D27). No feasible slot, approval needed, perishable,
# unidentified shipment and LLM failure come only from code, after a real search or check.
MODEL_ESCALATION_REASONS = frozenset(
    {
        EscalationReason.DRIVER_REQUEST.value,
        EscalationReason.SAFETY.value,
        EscalationReason.CONTRADICTORY_DATA.value,
    }
)
DELAY_INTENTS = ("REPORT_DELAY", "ASK_OPTIONS")


# --------------------------------------------------------------------------- state


@dataclass
class _Thread:
    thread_id: str
    driver_id: str
    state: ThreadState = ThreadState.NEW
    shipment_id: str | None = None
    hold_id: str | None = None
    facts: DriverFacts | None = None
    candidates: list[dict[str, str]] = field(default_factory=list)
    options: list[SlotOption] = field(default_factory=list)
    held: SlotOption | None = None
    language: str = "en"
    clarifications: int = 0
    turns: int = 0
    delay_reported: bool = False  # some turn reported a delay or asked for options (D27)


@dataclass
class _Turn:
    key: str
    text: str = ""  # the driver's message, for code-side identification (D15)
    selected: str | None = None  # the load open in the Driver app (D25), a tie-breaker only
    refused: list[str] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    searched: bool = False
    ambiguous: bool = False
    held: HoldResult | None = None
    confirmed: ConfirmResult | None = None
    lost: tuple[SlotOption, str] | None = None  # option that failed + reason in plain words
    released: bool = False
    status: tools.StatusOutput | None = None
    handoff: HandoffRecord | None = None
    # Per-turn trace for the UI (read-only): what the model picked, what code decided.
    steps: list[dict[str, Any]] = field(default_factory=list)
    lost_outcome: str | None = None
    reply_check: dict[str, Any] = field(default_factory=dict)
    backend_eta: bool = False  # options searched from the plan, without a time from the driver


def _hhmm(dt: datetime | None) -> str:
    return f"{dt:%H:%M}" if dt else ""


def _fingerprint(driver_id: str, text: str) -> str:
    norm = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return hashlib.sha256(f"{driver_id}|{norm}".encode()).hexdigest()


# --------------------------------------------------------------------------- persistence


def _stored_reply(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT result_json FROM idempotency WHERE idem_key = ?", (key,)).fetchone()
    return json.loads(row[0])["reply"] if row and row[0] else None


def _recent_duplicate(conn: sqlite3.Connection, fp: str, now: datetime) -> str | None:
    row = conn.execute(
        "SELECT result_json FROM idempotency WHERE scope = 'INBOUND_MESSAGE' AND fingerprint = ? "
        "AND julianday(created_at) >= julianday(?) - ? / 1440.0 "
        "ORDER BY created_at DESC LIMIT 1",
        (fp, now.isoformat(), DUPLICATE_WINDOW_MIN),
    ).fetchone()
    return json.loads(row[0])["reply"] if row and row[0] else None


def _ensure_thread(conn: sqlite3.Connection, thread_id: str, driver_id: str, now: datetime) -> None:
    row = conn.execute(
        "SELECT driver_id FROM chat_threads WHERE thread_id = ?", (thread_id,)
    ).fetchone()
    if row is not None and row[0] != driver_id:
        raise ValueError(f"thread {thread_id} belongs to another driver")
    if conn.execute("SELECT 1 FROM drivers WHERE driver_id = ?", (driver_id,)).fetchone() is None:
        raise ValueError(f"unknown driver {driver_id!r}")
    with transaction(conn):
        conn.execute(
            "INSERT INTO chat_threads (thread_id, driver_id, shipment_id, opened_at, "
            "thread_status, thread_intent) VALUES (?, ?, NULL, ?, 'OPEN', 'UNKNOWN') "
            "ON CONFLICT(thread_id) DO NOTHING",
            (thread_id, driver_id, now.isoformat()),
        )
        conn.execute(
            "INSERT INTO thread_state (thread_id, state, updated_at) VALUES (?, 'NEW', ?) "
            "ON CONFLICT(thread_id) DO NOTHING",
            (thread_id, now.isoformat()),
        )


def _insert_message(
    conn: sqlite3.Connection,
    *,
    message_id: str,
    thread_id: str,
    sender: str,
    ref: str,
    text: str,
    now: datetime,
    external_id: str | None = None,
    duplicate: bool = False,
    intent: str | None = None,
    eta: datetime | None = None,
    review: bool = False,
) -> None:
    conn.execute(
        "INSERT INTO chat_messages (chat_message_id, thread_id, sender_type, sender_reference, "
        "message_text, message_ts, external_message_id, is_duplicate, parsed_intent, "
        "extracted_eta_ts, requires_human_review) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(chat_message_id) DO NOTHING",
        (
            message_id,
            thread_id,
            sender,
            ref,
            text,
            now.isoformat(),
            external_id,
            int(duplicate),
            intent,
            eta.isoformat() if eta else None,
            int(review),
        ),
    )


def _load(conn: sqlite3.Connection, thread_id: str, driver_id: str) -> _Thread:
    r = conn.execute("SELECT * FROM thread_state WHERE thread_id = ?", (thread_id,)).fetchone()
    extra = json.loads(r["facts_json"] or "{}")
    th = _Thread(
        thread_id=thread_id,
        driver_id=driver_id,
        state=ThreadState(r["state"]),
        shipment_id=r["shipment_id"],
        hold_id=r["hold_id"],
        facts=DriverFacts.model_validate(extra["facts"]) if extra.get("facts") else None,
        candidates=extra.get("candidates", []),
        held=SlotOption.model_validate(extra["held"]) if extra.get("held") else None,
        options=[SlotOption.model_validate(o) for o in json.loads(r["options_json"] or "[]")],
        language=r["language"],
        clarifications=r["clarification_count"],
        turns=r["turn_count"],
        delay_reported=bool(extra.get("delay_reported", False)),
    )
    return th


def _history(conn: sqlite3.Connection, thread_id: str) -> list[dict[str, str]]:
    rows = conn.execute(
        "SELECT sender_type, message_text FROM chat_messages WHERE thread_id = ? "
        "ORDER BY message_ts, chat_message_id",
        (thread_id,),
    ).fetchall()
    return [{"role": "driver" if r[0] == "DRIVER" else "agent", "text": r[1]} for r in rows[-8:]]


def _save(
    conn: sqlite3.Connection,
    th: _Thread,
    *,
    reply: str,
    key: str,
    fp: str,
    now: datetime,
    trace: dict[str, Any] | None = None,
) -> None:
    extra = {
        "facts": th.facts.model_dump(mode="json") if th.facts else None,
        "candidates": th.candidates,
        "held": th.held.model_dump(mode="json") if th.held else None,
        "delay_reported": th.delay_reported,
    }
    with transaction(conn):
        conn.execute(
            "UPDATE thread_state SET state = ?, shipment_id = ?, hold_id = ?, facts_json = ?, "
            "options_json = ?, language = ?, clarification_count = ?, turn_count = ?, "
            "updated_at = ? WHERE thread_id = ?",
            (
                th.state.value,
                th.shipment_id,
                th.hold_id,
                json.dumps(extra),
                json.dumps([o.model_dump(mode="json") for o in th.options]),
                th.language,
                th.clarifications,
                th.turns,
                now.isoformat(),
                th.thread_id,
            ),
        )
        conn.execute(
            "UPDATE chat_threads SET thread_status = ?, "
            "shipment_id = COALESCE(?, shipment_id) WHERE thread_id = ?",
            (states.THREAD_STATUS[th.state], th.shipment_id, th.thread_id),
        )
        _insert_message(
            conn,
            message_id=f"CM-{key}-1A",
            thread_id=th.thread_id,
            sender="AGENT",
            ref=AGENT_REF,
            text=reply,
            now=now,
            review=th.state is ThreadState.ESCALATED,
        )
        conn.execute(
            "INSERT INTO idempotency (idem_key, scope, fingerprint, result_json, created_at) "
            "VALUES (?, 'INBOUND_MESSAGE', ?, ?, ?) ON CONFLICT(idem_key) DO NOTHING",
            (
                f"msg:{key}",
                fp,
                json.dumps({"reply": reply, "state": th.state.value, "trace": trace}),
                now.isoformat(),
            ),
        )


# --------------------------------------------------------------------------- steps


def _escalate(
    tctx: tools.ToolContext,
    th: _Thread,
    turn: _Turn,
    reason: EscalationReason,
    *,
    needs_approval: tuple[SlotOption, ...] = (),
) -> None:
    rec = tools.escalate(
        tctx,
        tools.EscalateInput(
            reason=reason,
            shipment_id=th.shipment_id,
            facts=th.facts,
            options_tried=tuple(th.options),
            needs_approval=needs_approval,
        ),
        key=f"{turn.key}:escalate:{reason.value}",
    )
    th.state = ThreadState.ESCALATED
    th.hold_id = None
    turn.handoff = rec
    turn.events.append({"tool": "escalate", "reason": reason.value, "to": rec.delivery_status})


def _guard(choice: ToolChoice, th: _Thread) -> str | None:
    """Refusal reason, or None when the step may run. Code, not the model, decides this."""
    facts = th.facts or DriverFacts()
    action = choice.action
    if action in (
        "get_current_appointment",
        "search_options",
        "check_status",
        "hold_option",
        "propose_sequence",
    ):
        if th.shipment_id is None:
            return "no shipment identified yet"
    if action == "search_options":
        if facts.delay_reason == "BREAKDOWN" and facts.cause_resolved is False:
            return "breakdown not fixed yet: ask the driver, a repair time is not an arrival time"
    if action == "hold_option":
        n = choice.arguments.get("option") or facts.chosen_option
        if facts.chosen_option is None and facts.intent != "CHOOSE_OPTION":
            return "the driver has not picked an option (showing is not holding)"
        if not isinstance(n, int) or not 1 <= n <= len(th.options):
            return "no such option number"
    if action == "confirm_hold":
        if th.hold_id is None:
            return "nothing is held"
        if facts.intent != "CONFIRM":
            return "the driver has not said yes (a hold is not a booking)"
    if action == "release_hold" and th.hold_id is None:
        return "nothing is held"
    if action == "escalate":
        raw = choice.arguments.get("reason")
        if raw not in MODEL_ESCALATION_REASONS:
            return (
                f"the model may not escalate as {raw!r}: only a driver request, a safety issue "
                "or contradictory records; capacity, approval, perishable, unidentified-shipment "
                "and LLM-failure hand-offs come from code after a real search or check"
            )
    return None


_LOST_REASON = {
    HoldOutcome.TAKEN_BY_OTHER: "another truck just took it",
    HoldOutcome.NO_LONGER_FEASIBLE: "it no longer works for your truck",
    ConfirmOutcome.EXPIRED: "your hold ran out",
    ConfirmOutcome.NO_LONGER_FEASIBLE: "it no longer works for your truck",
    ConfirmOutcome.NOT_FOUND: "the hold is no longer active",
}


def _search(
    tctx: tools.ToolContext, th: _Thread, turn: _Turn, key: str, *, backend_eta: bool = False
) -> bool:
    """Search, then show the options or (nothing FEASIBLE) hand off with the reason code finds:
    PERISHABLE_URGENT for a reefer, NEEDS_APPROVAL, else NO_FEASIBLE_SLOT. Always True."""
    facts = th.facts or DriverFacts()
    now = tctx.clock.now()
    shipment = th.shipment_id or ""
    out = tools.search_options(
        tctx,
        tools.SearchInput(
            shipment_id=shipment,
            facts=th.facts,
            latest_finish=extraction.to_local_datetime(facts.latest_finish, now),
            earliest_wanted=extraction.to_local_datetime(facts.earliest_wanted, now),
            backend_eta=backend_eta,
        ),
        key=key,
    )
    turn.searched = True
    turn.events.append(
        {
            "tool": "search_options",
            "options": len(out.options),
            "needs_approval": len(out.needs_approval),
        }
    )
    if out.options:
        th.options = list(out.options)
        th.state = ThreadState.OPTIONS_SHOWN
        th.clarifications = 0
        return True
    th.options = []
    sc = repo.load_shipment_context(tctx.conn, shipment)
    if sc is not None and sc.temperature_control_required:
        reason = EscalationReason.PERISHABLE_URGENT
    elif out.needs_approval:
        reason = EscalationReason.NEEDS_APPROVAL
    else:
        reason = EscalationReason.NO_FEASIBLE_SLOT
    _escalate(tctx, th, turn, reason, needs_approval=out.needs_approval)
    return True


def _execute(
    tctx: tools.ToolContext, choice: ToolChoice, th: _Thread, turn: _Turn, step: int
) -> bool:
    """Run one allowed, guarded tool. Returns True when the turn should stop and reply."""
    key = f"{turn.key}:{step}:{choice.action}"
    facts = th.facts or DriverFacts()
    now = tctx.clock.now()
    action = choice.action

    if action == "identify_shipment":
        hint = choice.arguments.get("hint") or facts.shipment_hint
        if th.candidates and facts.chosen_option and facts.chosen_option <= len(th.candidates):
            hint = th.candidates[facts.chosen_option - 1]["shipment_id"]
        out = tools.identify_shipment(
            tctx,
            tools.IdentifyInput(
                driver_id=th.driver_id,
                hint=hint,
                text=turn.text or None,
                eta_at=extraction.to_local_datetime(facts.eta_time, now),
                selected=turn.selected,
            ),
            key=key,
        )
        turn.events.append({"tool": action, "status": out.status})
        if out.status == "RESOLVED" and out.shipment is not None:
            th.shipment_id = out.shipment.shipment_id
            th.state = ThreadState.IDENTIFIED
            th.candidates = []
            return False
        if out.status == "AMBIGUOUS":
            th.candidates = [
                {
                    "n": str(i + 1),
                    "shipment_id": c.shipment_id,
                    "facility": c.facility_name,
                    "eta": _hhmm(c.latest_eta or c.original_eta),
                }
                for i, c in enumerate(out.candidates)
            ]
            turn.ambiguous = True
            return True
        _escalate(tctx, th, turn, EscalationReason.SHIPMENT_UNRESOLVED)
        return True

    shipment = th.shipment_id or ""
    if action == "get_current_appointment":
        out = tools.get_current_appointment(
            tctx, tools.ShipmentInput(shipment_id=shipment), key=key
        )
        appt = out.appointment
        turn.events.append(
            {
                "tool": action,
                "appointment": f"{appt.dock_code} {_hhmm(appt.slot_start)}" if appt else None,
            }
        )
        return False

    if action == "search_options":
        return _search(tctx, th, turn, key)

    if action == "hold_option":
        n = choice.arguments.get("option") or facts.chosen_option
        opt = th.options[int(n) - 1]
        res = tools.hold_option(tctx, tools.HoldInput(option=opt), key=key)
        turn.events.append({"tool": action, "outcome": res.outcome.value})
        if res.outcome is HoldOutcome.HELD:
            th.hold_id = res.hold_id
            th.held = res.option
            th.state = ThreadState.HELD
            turn.held = res
            return True
        turn.lost = (opt, _LOST_REASON[res.outcome])
        turn.lost_outcome = res.outcome.value
        turn.lost_outcome = res.outcome.value
        th.options = [o for o in th.options if o.option_id != opt.option_id]
        th.state = ThreadState.IDENTIFIED  # the agent must search again
        return False

    if action == "confirm_hold":
        res = tools.confirm_hold(tctx, tools.ConfirmInput(hold_id=th.hold_id or ""), key=key)
        turn.events.append({"tool": action, "outcome": res.outcome.value})
        if res.outcome is ConfirmOutcome.CONFIRMED:
            th.state = ThreadState.CONFIRMED
            th.hold_id = None
            turn.confirmed = res
            if res.option is not None:
                th.held = res.option
            return True
        lost = res.option or th.held
        if lost is not None:
            turn.lost = (lost, _LOST_REASON[res.outcome])
        th.hold_id = None
        th.held = None
        th.state = ThreadState.IDENTIFIED
        return False

    if action == "release_hold":
        out = tools.release_hold(tctx, tools.ConfirmInput(hold_id=th.hold_id or ""), key=key)
        turn.events.append({"tool": action, "released": out.released})
        th.hold_id = None
        th.held = None
        th.state = ThreadState.OPTIONS_SHOWN if th.options else ThreadState.IDENTIFIED
        turn.released = True
        return True

    if action == "check_status":
        out = tools.check_status(tctx, tools.ShipmentInput(shipment_id=shipment), key=key)
        turn.status = out
        turn.events.append({"tool": action, "status": out.current_status})
        return True

    if action == "escalate":  # _guard allowed only MODEL_ESCALATION_REASONS
        _escalate(tctx, th, turn, EscalationReason(str(choice.arguments.get("reason"))))
        return True

    if action == "propose_sequence":  # decision 8: proposes only, the state does not move
        sc = repo.load_shipment_context(tctx.conn, shipment)
        if sc is None:
            raise tools.ToolError(f"unknown shipment {shipment!r}")
        seq = tools.propose_sequence(
            tctx,
            tools.SequenceInput(facility_id=sc.facility_id, shipment_id=shipment, facts=th.facts),
            key=key,
        )
        mine = next((o for o in seq.assignments if o.shipment_id == shipment), None)
        turn.events.append(
            {
                "tool": action,
                "proposed": f"{mine.dock_code} {_hhmm(mine.slot_start)}" if mine else None,
                "unassigned": len(seq.unassigned),
            }
        )
        return False

    turn.refused.append(f"{action}: not available in chat")
    return False


def _choose_context(th: _Thread, turn: _Turn) -> dict[str, object]:
    return {
        "shipment_id": th.shipment_id,
        "options_shown": [
            {"n": i + 1, "dock": o.dock_code, "start": _hhmm(o.slot_start)}
            for i, o in enumerate(th.options)
        ],
        "held": {"dock": th.held.dock_code, "start": _hhmm(th.held.slot_start)}
        if th.hold_id and th.held
        else None,
        "candidates": th.candidates,
        "this_turn": turn.events,
        "refused": turn.refused,
    }


def _run_steps(llm: LLMClient, tctx: tools.ToolContext, th: _Thread, turn: _Turn) -> None:
    for step in range(MAX_STEPS):
        allowed = states.allowed(th.state)
        try:
            choice = llm.choose(
                state=th.state,
                allowed=allowed,
                facts=th.facts or DriverFacts(),
                context=_choose_context(th, turn),
            )
        except LLMFailure:
            _escalate(tctx, th, turn, EscalationReason.LLM_FAILURE)
            return
        if choice.action == "reply":
            return
        step_rec: dict[str, Any] = {
            "tool": choice.action,
            "picked_by": "model",
            "decided_by": "code",
        }
        turn.steps.append(step_rec)
        if not states.is_allowed(th.state, choice.action):
            step_rec |= {"verdict": "refused", "why": f"not allowed in {th.state.value}"}
            turn.refused.append(f"{choice.action}: not allowed in {th.state.value}")
            log.warning("refused tool %s in state %s", choice.action, th.state.value)
            continue
        why = _guard(choice, th)
        if why:
            step_rec |= {"verdict": "refused", "why": why}
            turn.refused.append(f"{choice.action}: {why}")
            log.warning("guarded tool %s: %s", choice.action, why)
            continue
        n_events = len(turn.events)
        try:
            done = _execute(tctx, choice, th, turn, step)
            step_rec["verdict"] = "ran"
            results = [{k: v for k, v in e.items() if k != "tool"} for e in turn.events[n_events:]]
            step_rec["result"] = results[0] if len(results) == 1 else results
            if done:
                return
        except tools.ToolError as exc:
            step_rec |= {"verdict": "refused", "why": str(exc)}
            turn.refused.append(f"{choice.action}: {exc}")
            log.warning("tool error %s: %s", choice.action, exc)


# --------------------------------------------------------------------------- code-owned steps (D27)


def _new_details(new: DriverFacts) -> bool:
    """This message tells code something a new search could use."""
    return (
        new.eta_time is not None
        or new.eta_window is not None
        or new.delay_minutes is not None
        or new.shipment_hint is not None
        or new.intent in DELAY_INTENTS
    )


def _details_note(new: DriverFacts) -> str:
    said = []
    if new.eta_time:
        said.append(f"arrival {new.eta_time}")
    if new.eta_window:
        said.append(f"window {new.eta_window[0]}-{new.eta_window[1]}")
    if new.delay_minutes is not None:
        said.append(f"late by {new.delay_minutes} min")
    if new.shipment_hint:
        said.append(f"shipment {new.shipment_hint}")
    if not said:
        said.append(new.intent.lower().replace("_", " "))
    return (
        "Driver sent new details in the chat (" + ", ".join(said) + "); "
        "the agent took the conversation back and searched again."
    )


def _reopen(
    conn: sqlite3.Connection, th: _Thread, turn: _Turn, new: DriverFacts, now: datetime
) -> None:
    """An escalated thread got new details: code decides from its latest case whether the agent
    takes the thread back (domain/review.handback). Recorded as a code step in the trace."""
    row = conn.execute(
        "SELECT h.handoff_id, h.reason_code, h.taken_by, r.outcome FROM handoffs h "
        "LEFT JOIN case_resolutions r ON r.handoff_id = h.handoff_id WHERE h.thread_id = ? "
        "ORDER BY julianday(h.created_at) DESC, h.rowid DESC LIMIT 1",
        (th.thread_id,),
    ).fetchone()
    decision = review.handback(
        row["reason_code"] if row else None,
        row["taken_by"] if row else None,
        row["outcome"] if row else None,
    )
    result: dict[str, Any] = {
        "case": row["handoff_id"] if row else None,
        "reason_code": row["reason_code"] if row else None,
        "decision": decision.verdict,
        "closed_by_agent": False,
    }
    step: dict[str, Any] = {"tool": "reopen", "picked_by": "code", "decided_by": "code"}
    turn.steps.append(step)
    if decision.verdict == "AGENT_CLOSE" and row is not None:
        closed = casework.agent_close(
            conn, row["handoff_id"], key=turn.key, note=_details_note(new), now=now
        )
        if not closed:
            step |= {"verdict": "refused", "why": "a person took the case first", "result": result}
            log.info("reopen refused: %s was taken first", row["handoff_id"])
            return
        result["closed_by_agent"] = True
    elif decision.verdict == "STAY":
        step |= {"verdict": "refused", "why": decision.why, "result": result}
        log.info("reopen refused: %s", decision.why)
        return
    th.state = ThreadState.IDENTIFIED if th.shipment_id else ThreadState.NEW
    th.options, th.candidates = [], []
    th.hold_id, th.held = None, None
    th.clarifications = 0
    step |= {"verdict": "ran", "why": decision.why, "result": result}
    turn.events.append({"tool": "reopen", **result})
    log.info("thread back with the agent: %s", decision.why)


def _driver_gave_time(facts: DriverFacts | None) -> bool:
    return facts is not None and (
        facts.eta_time is not None
        or facts.eta_window is not None
        or facts.delay_minutes is not None
    )


def _question_limit(tctx: tools.ToolContext, th: _Thread, turn: _Turn) -> None:
    """The third clarifying question in a row (D12, D27). Code, never the model, decides:
    shipment unknown → SHIPMENT_UNRESOLVED; shipment known, a delay reported and nothing that
    only the driver can answer (an unfixed breakdown) → search from the backend ETA, LOW; else
    the driver is asked again (the turn cap still ends the chat)."""
    if th.shipment_id is None:
        _escalate(tctx, th, turn, EscalationReason.SHIPMENT_UNRESOLVED)
        return
    if th.state is not ThreadState.IDENTIFIED or not th.delay_reported:
        return
    if _guard(ToolChoice(action="search_options", arguments={}), th) is not None:
        return
    step: dict[str, Any] = {
        "tool": "search_options",
        "picked_by": "code",
        "decided_by": "code",
        "why": "question limit: the shipment is known and the driver reported a delay, so code "
        "searches from the backend ETA (latest update or plan, never before now, LOW)",
    }
    turn.steps.append(step)
    n_events = len(turn.events)
    try:
        _search(tctx, th, turn, f"{turn.key}:limit:search_options", backend_eta=True)
    except tools.ToolError as exc:
        step |= {"verdict": "refused", "why": str(exc)}
        return
    turn.backend_eta = not _driver_gave_time(th.facts)
    results = [{k: v for k, v in e.items() if k != "tool"} for e in turn.events[n_events:]]
    step["verdict"] = "ran"
    step["result"] = results[0] if len(results) == 1 else results


# --------------------------------------------------------------------------- reply


def _option_rows(options: list[SlotOption]) -> list[dict[str, Any]]:
    return [
        {
            "n": i + 1,
            "dock": o.dock_code,
            "start": _hhmm(o.slot_start),
            "report_by": _hhmm(o.report_by),
        }
        for i, o in enumerate(options)
    ]


def _compose(conn: sqlite3.Connection, th: _Thread, turn: _Turn) -> dict[str, Any]:
    if th.state is ThreadState.ESCALATED:
        rec = turn.handoff
        if rec is None:
            row = conn.execute(
                "SELECT record_json FROM handoffs WHERE thread_id = ? "
                "ORDER BY created_at DESC LIMIT 1",
                (th.thread_id,),
            ).fetchone()
            rec = HandoffRecord.model_validate_json(row[0]) if row else None
        return {
            "kind": "escalated",
            "recipient": recipient_label(conn, rec) if rec else "our operations team",
            "urgent": bool(rec and rec.urgency.value == "URGENT"),
        }
    if turn.confirmed is not None and th.held is not None:
        o = th.held
        return {
            "kind": "confirmed",
            "dock": o.dock_code,
            "report_by": _hhmm(o.report_by),
            "start": _hhmm(o.unload_start),
        }
    if turn.held is not None:
        o = turn.held.option
        return {
            "kind": "held",
            "dock": o.dock_code,
            "start": _hhmm(o.slot_start),
            "report_by": _hhmm(o.report_by),
            "expires": _hhmm(turn.held.expires_at),
        }
    if turn.lost is not None:
        o, why = turn.lost
        content: dict[str, Any] = {
            "kind": "taken",
            "dock": o.dock_code,
            "start": _hhmm(o.slot_start),
            "reason": why,
        }
        if turn.searched and th.options:
            content["options"] = _option_rows(th.options)
        return content
    if (turn.searched or turn.released) and th.options:
        content = {"kind": "options", "options": _option_rows(th.options)}
        if turn.backend_eta:
            content["eta_basis"] = "planned_arrival"  # code appends the note (D27)
        return content
    if turn.ambiguous:
        return {"kind": "ask_shipment", "candidates": th.candidates}
    if turn.status is not None:
        appt = turn.status.appointment
        return {
            "kind": "status",
            "dock": appt.dock_code if appt else None,
            "start": _hhmm(appt.slot_start) if appt else None,
            "status": appt.status if appt else turn.status.current_status,
        }
    content = {"kind": "clarify", "refused": turn.refused}
    if th.shipment_id is not None:
        sc = repo.load_shipment_context(conn, th.shipment_id)
        appt = sc.current_appointment if sc else None
        if appt is not None:
            # Code-supplied, so the question may refer to it ("one hour after your 10:00 slot?").
            content["current_slot"] = {"dock": appt.dock_code, "start": _hhmm(appt.slot_start)}
    return content


def _driver_times(facts: DriverFacts | None, now: datetime) -> tuple[str, ...]:
    """Times the driver stated, as they said them and as code resolved them (06:30 said at 16:30
    is 18:30). The reply check compares exact 24h times (D8, P9), so both readings may appear."""
    if facts is None:
        return ()
    vals = [facts.eta_time, facts.latest_finish, facts.earliest_wanted]
    if facts.eta_window:
        vals += list(facts.eta_window)
    out: list[str] = []
    for v in vals:
        if not v:
            continue
        out.append(v)
        resolved = extraction.to_local_datetime(v, now)
        if resolved is not None:
            out.append(_hhmm(resolved))
    return tuple(dict.fromkeys(out))


def _content_strings(value: Any) -> list[str]:
    """Every string inside the content code built for a reply (nested dicts and lists)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [x for v in value.values() for x in _content_strings(v)]
    if isinstance(value, (list, tuple)):
        return [x for v in value for x in _content_strings(v)]
    return []


def _word(llm: LLMClient, th: _Thread, content: dict[str, Any], now: datetime, turn: _Turn) -> str:
    must = replies.required_facts(content)
    # D8: every value code put in `content` is supplied (e.g. a hold's report_by), not only the
    # required ones; plus the times the driver stated.
    extra = _driver_times(th.facts, now) + tuple(_content_strings(content))
    slot = content.get("current_slot")
    if slot:
        extra += (slot["dock"], slot["start"])
    seen: list[str] = []
    for attempt in (1, 2):
        try:
            text = llm.word(
                state=th.state, language=th.language, content=content, must_include=must
            )
        except LLMFailure:
            seen.append("LLM unavailable")
            break
        problems = replies.check(text, must, extra)
        if not problems:
            turn.reply_check = {
                "result": "passed" if attempt == 1 else "reworded",
                "problems": seen,
            }
            return text
        seen += problems
        log.warning("reply rejected by D8 check: %s", "; ".join(problems))
    turn.reply_check = {"result": "template", "problems": seen}
    return replies.template(content, th.language)


# --------------------------------------------------------------------------- entry point


def _slot(o: SlotOption | None) -> dict[str, Any]:
    if o is None:
        return {}
    return {"slot_id": o.slot_ids[0], "dock": o.dock_code, "start": _hhmm(o.slot_start)}


def _trace(
    th: _Thread,
    turn: _Turn,
    facts: DriverFacts | None,
    state_before: ThreadState,
    now: datetime,
    input_mode: str = "text",
) -> dict[str, Any]:
    """What happened this turn, for the UI's trace panel. Display only: built from what the loop
    already did, after the fact. The model's parts are `facts` and each step's `tool`; everything
    under `verdict`, `result`, `outcome`, `lost` and `reply_check` was decided by code."""
    if turn.confirmed is not None and turn.confirmed.option is not None:
        outcome = {"result": "CONFIRMED", **_slot(turn.confirmed.option)}
    elif turn.held is not None:
        outcome = {"result": "HELD", **_slot(turn.held.option)}
        if turn.held.expires_at:
            outcome["expires_at"] = turn.held.expires_at.isoformat()
    elif turn.handoff is not None:
        outcome = {
            "result": "ESCALATED",
            "reason_code": turn.handoff.reason.value,
            "urgency": turn.handoff.urgency.value,
        }
    elif th.state is ThreadState.OPTIONS_SHOWN and turn.searched:
        outcome = {"result": "OPTIONS_SHOWN", "options": len(th.options)}
    else:
        outcome = {"result": th.state.value}
    lost = None
    if turn.lost is not None:
        lost = {"result": turn.lost_outcome, **_slot(turn.lost[0]), "reason": turn.lost[1]}
    return {
        "at": now.isoformat(),
        "input_mode": input_mode,  # D18: label only; the loop never reads it
        "state_before": state_before.value,
        "state_after": th.state.value,
        "facts": facts.model_dump(mode="json", exclude_defaults=True) if facts else None,
        "steps": turn.steps,
        "outcome": outcome,
        "lost": lost,
        "reply_check": turn.reply_check or {"result": "not_worded", "problems": []},
    }


def turn_trace(conn: sqlite3.Connection, external_message_id: str) -> dict[str, Any] | None:
    """The stored trace of one handled message (read-only; replays return the same one)."""
    row = conn.execute(
        "SELECT result_json FROM idempotency WHERE idem_key = ?", (f"msg:{external_message_id}",)
    ).fetchone()
    if not row or not row[0]:
        return None
    trace: dict[str, Any] | None = json.loads(row[0]).get("trace")
    return trace


def handle_message(
    conn: sqlite3.Connection,
    *,
    thread_id: str,
    driver_id: str,
    text: str,
    external_message_id: str,
    llm: LLMClient,
    clock: Clock,
    settings: Settings,
    input_mode: str = "text",
    selected_shipment_id: str | None = None,
) -> str:
    """Handle one inbound driver message and return the reply text. Creates the chat_threads and
    thread_state rows when missing (web threads: WEB-<8hex>-DRV013). Idempotent per message.
    `selected_shipment_id` is the load the driver has open in the Driver app (D25): identify uses
    it only to break a tie between the driver's own live shipments."""
    key = external_message_id
    with bind(thread_id=thread_id, request_id=key):
        stored = _stored_reply(conn, f"msg:{key}")
        if stored is not None:
            log.info("inbound replayed")
            return stored
        now = clock.now()
        _ensure_thread(conn, thread_id, driver_id, now)
        fp = _fingerprint(driver_id, text)
        duplicate_of = _recent_duplicate(conn, fp, now)
        with transaction(conn):
            _insert_message(
                conn,
                message_id=f"CM-{key}-0D",
                thread_id=thread_id,
                sender="DRIVER",
                ref=driver_id,
                text=text,
                now=now,
                external_id=key,
                duplicate=duplicate_of is not None,
            )
            if duplicate_of is not None:
                conn.execute(
                    "INSERT INTO idempotency (idem_key, scope, fingerprint, result_json, "
                    "created_at) VALUES (?, 'INBOUND_MESSAGE', NULL, ?, ?) "
                    "ON CONFLICT(idem_key) DO NOTHING",
                    (f"msg:{key}", json.dumps({"reply": duplicate_of}), now.isoformat()),
                )
        if duplicate_of is not None:
            log.info("duplicate message (A20): replaying earlier reply")
            return duplicate_of

        th = _load(conn, thread_id, driver_id)
        tctx = tools.ToolContext(conn=conn, clock=clock, settings=settings, thread_id=thread_id)
        turn = _Turn(key=key, text=text, selected=selected_shipment_id)
        state_before = th.state
        with bind(shipment_id=th.shipment_id):
            if th.turns >= settings.max_turns_per_session:
                reply = replies.template({"kind": "limit"}, th.language)
                _save(conn, th, reply=reply, key=key, fp=fp, now=now)
                return reply
            th.turns += 1
            new: DriverFacts | None = None
            try:
                new = llm.extract(message=text, history=_history(conn, thread_id), now=now)
            except LLMFailure:
                new = None
                _escalate(tctx, th, turn, EscalationReason.LLM_FAILURE)
            if new is not None:
                th.facts = extraction.merge(th.facts, new)
                th.language = new.language
                if new.intent in DELAY_INTENTS or _driver_gave_time(new):
                    th.delay_reported = True
                if new.safety_concern:
                    _escalate(tctx, th, turn, EscalationReason.SAFETY)
                elif new.intent == "TALK_TO_PERSON" and th.state is not ThreadState.ESCALATED:
                    _escalate(tctx, th, turn, EscalationReason.DRIVER_REQUEST)
                else:
                    if (
                        th.state is ThreadState.ESCALATED
                        and new.intent != "TALK_TO_PERSON"
                        and _new_details(new)
                    ):
                        _reopen(conn, th, turn, new, now)
                    _run_steps(llm, tctx, th, turn)

            content = _compose(conn, th, turn)
            if content["kind"] in ("clarify", "ask_shipment"):
                th.clarifications += 1
                if th.clarifications > MAX_CLARIFICATIONS:
                    _question_limit(tctx, th, turn)
                    content = _compose(conn, th, turn)
            reply = _word(llm, th, content, now, turn)
            if content.get("eta_basis") == "planned_arrival":
                reply += "\n" + replies.planned_arrival_note(th.language)
            with transaction(conn):
                conn.execute(
                    "UPDATE chat_messages SET parsed_intent = ?, extracted_eta_ts = ? "
                    "WHERE chat_message_id = ?",
                    (
                        th.facts.intent if th.facts else None,
                        (
                            extraction.to_local_datetime(th.facts.eta_time, now).isoformat()
                            if th.facts and th.facts.eta_time
                            else None
                        ),
                        f"CM-{key}-0D",
                    ),
                )
            trace = _trace(th, turn, new, state_before, now, input_mode)
            _save(conn, th, reply=reply, key=key, fp=fp, now=now, trace=trace)
            log.info("turn done state=%s kind=%s", th.state.value, content["kind"])
            return reply


def thread_state_of(conn: sqlite3.Connection, thread_id: str) -> ThreadState | None:
    row = conn.execute(
        "SELECT state FROM thread_state WHERE thread_id = ?", (thread_id,)
    ).fetchone()
    return ThreadState(row[0]) if row else None
