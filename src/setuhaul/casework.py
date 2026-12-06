"""Human review actions on /cases (decision D26): take, release, book, message, resolve,
re-escalate. The write side of web/cases.py.

Rules (docs/specs/round6-human-review-spec.md):
  - Every action is one BEGIN IMMEDIATE transaction with its audit row in `case_actions`
    (migration 004), idempotent by the request's Idempotency-Key: the same key and body return the
    stored result and write nothing; the same key with another body is refused (409).
  - Take is a guarded `UPDATE handoffs SET taken_by … WHERE taken_by IS NULL`: of two reviewers one
    wins, the other gets 409 "Already taken by X". Every other action needs the case taken by the
    acting reviewer and not resolved (a resolved case cannot be booked, messaged, released,
    re-escalated or resolved again).
  - Book: a person picks the slot, code books it, through the same capacity.hold_option →
    confirm_hold path the driver uses (re-checked at commit against fresh rows, partial unique
    index as the last guard). NEEDS_APPROVAL needs the approved reasons and a note (manager
    approval, D26 sub-decision 1); INFEASIBLE is never booked. The booking is MANUAL_OVERRIDE and
    cancels the old appointment as "Replaced by coordinator booking …" (sub-decision 2). The
    capacity steps run in their own transactions, keyed from this request's key, so a retry after
    a failure part-way replays them and then writes the audit row: never a second booking.
  - A booking also sends the driver a code-built confirmation (dock, gate-by, slot time; 24h
    HH:MM digits; checked with agent.replies.check, D5/D8) and moves the driver's thread to
    CONFIRMED.
No LLM call anywhere here.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from setuhaul import capacity, planning, repo
from setuhaul.agent import replies
from setuhaul.agent.state import THREAD_STATUS
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.contracts import ConfirmOutcome, HoldOutcome, Reason, ThreadState, Verdict
from setuhaul.db import transaction
from setuhaul.domain.feasibility import APPROVAL_REASONS
from setuhaul.domain.review import AGENT_ACTOR
from setuhaul.log import bind, get_logger
from setuhaul.web import cases
from setuhaul.web import feasibility_view as views

log = get_logger(__name__)

ACTIONS = ("take", "release", "book", "message", "resolve", "reescalate")
OUTCOMES = ("BOOKED", "DRIVER_WILL_CALL", "NO_SLOT_TODAY", "CANCELLED_LOAD", "OTHER")
MAX_TEXT = 500
SOURCE = "MANUAL_OVERRIDE"
_SLOT_ID = re.compile(r"^SLOT-[A-Z0-9-]{1,40}$")
_VERB = {
    "release": "release",
    "book": "book a slot on",
    "message": "message the driver on",
    "resolve": "resolve",
    "reescalate": "re-escalate",
}


class CaseError(Exception):
    """A refused action: HTTP status, a message for the reviewer, extra fields for the UI."""

    def __init__(self, status: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


@dataclass
class Done:
    action: str
    action_id: str
    result: dict[str, Any]
    replayed: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _hhmm(dt: datetime) -> str:
    return f"{dt:%H:%M}"


def _digest(action: str, handoff_id: str, reviewer: str, body: Mapping[str, Any]) -> str:
    return planning.request_hash(
        {"action": action, "handoff_id": handoff_id, "reviewer": reviewer, "body": dict(body)}
    )


def _replay(conn: sqlite3.Connection, key: str, digest: str) -> Done | None:
    row = conn.execute(
        "SELECT action_id, action, result_json, request_hash FROM case_actions "
        "WHERE idempotency_key = ?",
        (key,),
    ).fetchone()
    if row is None:
        return None
    if row["request_hash"] != digest:
        raise CaseError(
            409,
            "This Idempotency-Key was already used for a different action or body.",
            action_id=row["action_id"],
        )
    return Done(row["action"].lower(), row["action_id"], json.loads(row["result_json"]), True)


def _case(conn: sqlite3.Connection, handoff_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT h.*, r.outcome FROM handoffs h "
        "LEFT JOIN case_resolutions r ON r.handoff_id = h.handoff_id WHERE h.handoff_id = ?",
        (handoff_id,),
    ).fetchone()
    if row is None:
        raise CaseError(404, f"Unknown case {handoff_id}.")
    return row


def _owner(case: sqlite3.Row, reviewer: str, names: Mapping[str, str], action: str) -> None:
    verb = _VERB[action]
    if case["outcome"] is not None:
        raise CaseError(409, f"This case is resolved ({case['outcome']}): you cannot {verb} it.")
    if case["taken_by"] is None:
        raise CaseError(409, f"Take the case first: nobody has it, so you cannot {verb} it.")
    if case["taken_by"] != reviewer:
        who = names.get(case["taken_by"], case["taken_by"])
        raise CaseError(409, f"This case is taken by {who}: only they can {verb} it.", taken_by=who)


def _record(
    conn: sqlite3.Connection,
    *,
    handoff_id: str,
    reviewer: str,
    action: str,
    payload: Mapping[str, Any],
    result: Mapping[str, Any],
    key: str,
    digest: str,
    now: datetime,
) -> str:
    action_id = "CA-" + uuid.uuid4().hex[:12].upper()
    conn.execute(
        "INSERT INTO case_actions (action_id, handoff_id, actor, action, payload_json, "
        "result_json, idempotency_key, request_hash, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            action_id,
            handoff_id,
            reviewer,
            action.upper(),
            json.dumps(dict(payload), sort_keys=True),
            json.dumps(dict(result), sort_keys=True),
            key,
            digest,
            _iso(now),
        ),
    )
    return action_id


def _text(body: Mapping[str, Any], name: str, required: bool, label: str) -> str:
    value = body.get(name)
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise CaseError(422, f"{label} must be text.", field=name)
    value = value.strip()
    if required and not value:
        raise CaseError(422, f"Write {label.lower()}.", field=name)
    if len(value) > MAX_TEXT:
        raise CaseError(422, f"{label} is longer than {MAX_TEXT} characters.", field=name)
    return value


# --------------------------------------------------------------------------- simple actions


def _take(conn, case, reviewer, body, names, now) -> tuple[dict, dict]:
    if case["outcome"] is not None:
        raise CaseError(409, f"This case is resolved ({case['outcome']}): it cannot be taken.")
    cur = conn.execute(
        "UPDATE handoffs SET taken_by = ?, taken_at = ? WHERE handoff_id = ? AND taken_by IS NULL",
        (reviewer, _iso(now), case["handoff_id"]),
    )
    if cur.rowcount == 0:
        who = names.get(case["taken_by"], case["taken_by"])
        raise CaseError(409, f"Already taken by {who}.", taken_by=who)
    return {}, {"taken_by": reviewer, "taken_at": _iso(now)}


def _release(conn, case, reviewer, body, names, now) -> tuple[dict, dict]:
    _owner(case, reviewer, names, "release")
    note = _text(body, "note", False, "The note")
    conn.execute(
        "UPDATE handoffs SET taken_by = NULL, taken_at = NULL "
        "WHERE handoff_id = ? AND taken_by = ?",
        (case["handoff_id"], reviewer),
    )
    return {"note": note}, {"released": True}


def _reescalate(conn, case, reviewer, body, names, now) -> tuple[dict, dict]:
    _owner(case, reviewer, names, "reescalate")
    note = _text(body, "note", True, "A note for the next person")
    # Back to the top of the queue as URGENT, for someone else to take.
    conn.execute(
        "UPDATE handoffs SET urgency = 'URGENT', taken_by = NULL, taken_at = NULL "
        "WHERE handoff_id = ? AND taken_by = ?",
        (case["handoff_id"], reviewer),
    )
    return {"note": note}, {"urgency_before": case["urgency"], "urgency": "URGENT"}


def _coordinator_message(
    conn: sqlite3.Connection, thread_id: str, reviewer: str, text: str, now: datetime, mid: str
) -> None:
    conn.execute(
        "INSERT INTO chat_messages (chat_message_id, thread_id, sender_type, sender_reference, "
        "message_text, message_ts, external_message_id) VALUES (?, ?, 'OPERATIONS', ?, ?, ?, ?)",
        (mid, thread_id, reviewer, text, now.isoformat(), mid),
    )


def _message(conn, case, reviewer, body, names, now) -> tuple[dict, dict]:
    _owner(case, reviewer, names, "message")
    text = _text(body, "text", True, "The message")
    if case["thread_id"] is None:
        raise CaseError(422, "This case has no chat thread: call the driver instead.")
    mid = "CO-" + uuid.uuid4().hex[:12].upper()
    _coordinator_message(conn, case["thread_id"], reviewer, text, now, mid)
    return {"text": text}, {"message_id": mid, "thread_id": case["thread_id"]}


def _resolve(conn, case, reviewer, body, names, now) -> tuple[dict, dict]:
    _owner(case, reviewer, names, "resolve")
    outcome = body.get("outcome")
    if outcome not in OUTCOMES:
        raise CaseError(422, f"Pick an outcome: {', '.join(OUTCOMES)}.", field="outcome")
    note = _text(body, "note", outcome == "OTHER", "The note")
    if outcome == "BOOKED":
        booked = conn.execute(
            "SELECT 1 FROM case_actions WHERE handoff_id = ? AND action = 'BOOK' LIMIT 1",
            (case["handoff_id"],),
        ).fetchone()
        if booked is None:
            raise CaseError(422, "Nothing was booked on this case: pick another outcome.")
    return {"outcome": outcome, "note": note}, {"outcome": outcome, "resolved_at": _iso(now)}


_SIMPLE = {
    "take": _take,
    "release": _release,
    "reescalate": _reescalate,
    "message": _message,
    "resolve": _resolve,
}


# --------------------------------------------------------------------------- book


@dataclass
class _BookIn:
    slot_id: str
    eta: str | None
    approved: frozenset[Reason] | None
    note: str


def _book_input(body: Mapping[str, Any], now: datetime) -> _BookIn:
    slot_id = body.get("slot_id")
    if not isinstance(slot_id, str) or not _SLOT_ID.match(slot_id):
        raise CaseError(422, "Pick a slot (slot_id).", field="slot_id")
    eta = body.get("eta")
    if eta is not None:
        try:
            views.what_if_time(eta, now)
        except ValueError:
            raise CaseError(422, "The gate time must be 24-hour HH:MM.", field="eta") from None
    raw = body.get("approved_reasons") or []
    if not isinstance(raw, list) or not all(isinstance(r, str) for r in raw):
        raise CaseError(422, "approved_reasons must be a list of reason codes.")
    allowed = {r.value for r in APPROVAL_REASONS}
    bad = [r for r in raw if r not in allowed]
    if bad:
        raise CaseError(
            422,
            f"Only {', '.join(sorted(allowed))} can be approved, not {', '.join(bad)}.",
            field="approved_reasons",
        )
    approved = frozenset(Reason(r) for r in raw) if raw else None
    note = _text(body, "approval_note", approved is not None, "The approval reason")
    return _BookIn(slot_id, eta, approved, note)


def confirmation_text(name: str, dock: str, slot_start: str, report_by: str) -> str:
    """The driver's confirmation, built by code (D5: the gate-by time; D8: 24h HH:MM digits)."""
    return (
        f"Your dock is booked by {name}. Dock {dock}, slot {slot_start}. "
        f"Reach the gate by {report_by}."
    )


def _book(
    conn: sqlite3.Connection,
    handoff_id: str,
    reviewer: str,
    body: Mapping[str, Any],
    key: str,
    digest: str,
    clock: Clock,
    settings: Settings,
    names: Mapping[str, str],
) -> Done:
    now = clock.now()
    case = _case(conn, handoff_id)
    _owner(case, reviewer, names, "book")
    if case["shipment_id"] is None:
        raise CaseError(422, "This case has no shipment, so there is nothing to book.")
    inp = _book_input(body, now)
    sc = repo.load_shipment_context(conn, case["shipment_id"])
    if sc is None:
        raise CaseError(422, f"Shipment {case['shipment_id']} is not in the database.")

    # The same inputs the case view ranked, for the ETA the reviewer used (D26 sub-decision 3).
    what_if = views.what_if_time(inp.eta, now) if inp.eta else None
    th = views.thread_for(conn, case["thread_id"], sc.shipment_id)
    ev = views.evaluate_for(conn, sc, th, now, settings, what_if)
    option = next((o for o in ev.evaluated if o.slot_ids[0] == inp.slot_id), None)
    if option is None:
        raise CaseError(422, f"{inp.slot_id} is not a slot at {sc.facility_name}.")
    if option.verdict is Verdict.NEEDS_APPROVAL and inp.approved is None:
        raise CaseError(
            422,
            "This slot needs a manager's approval: tick the approval and give a reason.",
            reasons=[r.value for r in option.reasons],
        )

    name = names.get(reviewer, reviewer)
    hold = capacity.hold_option(
        conn,
        option,
        key=f"case:{key}:hold",
        thread_id=case["thread_id"],
        clock=clock,
        settings=settings,
        approved_reasons=inp.approved,
    )
    slot = f"{option.dock_code} {_hhmm(option.slot_start)}"
    if hold.outcome is not HoldOutcome.HELD or hold.hold_id is None:
        taken = hold.outcome is HoldOutcome.TAKEN_BY_OTHER
        raise CaseError(
            409,
            f"{slot} was taken a moment ago. The list is refreshed: pick another slot."
            if taken
            else f"{slot} cannot be booked: code refused it "
            f"({', '.join(r.value for r in hold.reasons) or 'no longer feasible'}).",
            outcome=hold.outcome.value,
            reasons=[r.value for r in hold.reasons],
        )
    done = capacity.confirm_hold(
        conn,
        hold.hold_id,
        key=f"case:{key}:confirm",
        clock=clock,
        settings=settings,
        approved_reasons=inp.approved,
        source=SOURCE,
        replaced_by="coordinator booking",
        replaced_note=name,
    )
    if done.outcome is not ConfirmOutcome.CONFIRMED or done.option is None:
        raise CaseError(
            409,
            f"{slot} failed the re-check at commit ({done.outcome.value}): nothing was booked.",
            outcome=done.outcome.value,
            reasons=[r.value for r in done.reasons],
        )

    fresh = done.option
    start, gate = _hhmm(fresh.slot_start), _hhmm(fresh.report_by)
    text = confirmation_text(name, fresh.dock_code, start, gate)
    problems = replies.check(text, must_include=(fresh.dock_code, start, gate))
    if problems:  # code built it; a failure here is a bug, never sent
        raise CaseError(500, f"Confirmation failed the D8 check: {problems}")

    with transaction(conn):
        replay = _replay(conn, key, digest)  # a concurrent identical request finished first
        if replay is not None:
            return replay
        now = clock.now()
        mid = None
        if case["thread_id"] is not None:
            mid = "CO-" + uuid.uuid4().hex[:12].upper()
            _coordinator_message(conn, case["thread_id"], reviewer, text, now, mid)
            conn.execute(
                "UPDATE thread_state SET state = ?, shipment_id = ?, hold_id = ?, updated_at = ? "
                "WHERE thread_id = ?",
                (
                    ThreadState.CONFIRMED.value,
                    sc.shipment_id,
                    hold.hold_id,
                    now.isoformat(),
                    case["thread_id"],
                ),
            )
            conn.execute(
                "UPDATE chat_threads SET thread_status = ? WHERE thread_id = ?",
                (THREAD_STATUS[ThreadState.CONFIRMED], case["thread_id"]),
            )
        eta_update_id = None
        if what_if is not None:
            # D26: booking on a typed ETA means the coordinator agreed it with the driver, so it
            # becomes the shipment's latest ETA (the Driver app and every later re-rank read it).
            eta_update_id = "ETA-CO-" + uuid.uuid4().hex[:10].upper()
            conn.execute(
                "INSERT INTO eta_updates (eta_update_id, shipment_id, source_type, "
                "reported_by_driver_id, declared_eta_ts, confidence_code, delay_reason_code, "
                "note, created_at) "
                "VALUES (?, ?, 'OPERATIONS_OVERRIDE', NULL, ?, 'HIGH', NULL, ?, ?)",
                (
                    eta_update_id,
                    sc.shipment_id,
                    _iso(what_if),
                    f"ETA agreed by {name} on case {handoff_id}",
                    _iso(now),
                ),
            )
            conn.execute(
                "UPDATE shipments SET latest_eta_ts = ?, updated_at = ? WHERE shipment_id = ?",
                (_iso(what_if), _iso(now), sc.shipment_id),
            )
        payload = {
            "slot_id": inp.slot_id,
            "eta": inp.eta,
            "eta_update_id": eta_update_id,
            "eta_used": views.eta_used(ev),
            "verdict_shown": option.verdict.value,
            "reasons_shown": [r.value for r in option.reasons],
            "approved_reasons": sorted(r.value for r in inp.approved) if inp.approved else [],
            "approval_note": inp.note,
        }
        result = {
            "outcome": ConfirmOutcome.CONFIRMED.value,
            "appointment_id": done.appointment_id,
            "replaced_appointment_id": done.replaced_appointment_id,
            "hold_id": hold.hold_id,
            "slot_id": fresh.slot_ids[0],
            "slot_ids": list(fresh.slot_ids),
            "dock_code": fresh.dock_code,
            "slot_start": _iso(fresh.slot_start),
            "report_by": _iso(fresh.report_by),
            "unload_start": _iso(fresh.unload_start),
            "unload_end": _iso(fresh.unload_end),
            "verdict": fresh.verdict.value,
            "reasons": [r.value for r in fresh.reasons],
            "booking_source": SOURCE,
            "message_id": mid,
            "message_text": text,
        }
        action_id = _record(
            conn,
            handoff_id=handoff_id,
            reviewer=reviewer,
            action="book",
            payload=payload,
            result=result,
            key=key,
            digest=digest,
            now=now,
        )
    log.info("coordinator booked %s %s", fresh.dock_code, done.appointment_id)
    return Done("book", action_id, result)


# --------------------------------------------------------------------------- the agent (D27)


def agent_close(
    conn: sqlite3.Connection, handoff_id: str, *, key: str, note: str, now: datetime
) -> bool:
    """Close an untaken case for the agent, the way /cases does: one BEGIN IMMEDIATE
    transaction, a guarded take (`WHERE taken_by IS NULL`: a person who took it first keeps it),
    TAKE and RESOLVE audit rows and a case_resolutions row (outcome OTHER) under AGENT_ACTOR.
    True when the agent closed it (or had already, on a retry of the same key); False when a
    person had it or it was already resolved, and then nothing is written. Called only by the
    conversation loop after domain/review.handback said AGENT_CLOSE."""
    take_key, resolve_key = f"agent:{key}:take", f"agent:{key}:resolve"
    with transaction(conn):
        done = conn.execute(
            "SELECT 1 FROM case_actions WHERE idempotency_key = ?", (resolve_key,)
        ).fetchone()
        if done is not None:
            return True
        cur = conn.execute(
            "UPDATE handoffs SET taken_by = ?, taken_at = ? WHERE handoff_id = ? "
            "AND taken_by IS NULL AND NOT EXISTS "
            "(SELECT 1 FROM case_resolutions r WHERE r.handoff_id = handoffs.handoff_id)",
            (AGENT_ACTOR, _iso(now), handoff_id),
        )
        if cur.rowcount == 0:
            return False
        _record(
            conn,
            handoff_id=handoff_id,
            reviewer=AGENT_ACTOR,
            action="take",
            payload={},
            result={"taken_by": AGENT_ACTOR, "taken_at": _iso(now)},
            key=take_key,
            digest=_digest("take", handoff_id, AGENT_ACTOR, {}),
            now=now,
        )
        body = {"outcome": "OTHER", "note": note}
        action_id = _record(
            conn,
            handoff_id=handoff_id,
            reviewer=AGENT_ACTOR,
            action="resolve",
            payload=body,
            result={"outcome": "OTHER", "resolved_at": _iso(now)},
            key=resolve_key,
            digest=_digest("resolve", handoff_id, AGENT_ACTOR, body),
            now=now,
        )
        conn.execute(
            "INSERT INTO case_resolutions (handoff_id, outcome, note, resolved_by, resolved_at, "
            "action_id) VALUES (?, 'OTHER', ?, ?, ?, ?)",
            (handoff_id, note, AGENT_ACTOR, _iso(now), action_id),
        )
    log.info("case %s closed by the agent: %s", handoff_id, note)
    return True


# --------------------------------------------------------------------------- entry point


def run(
    conn: sqlite3.Connection,
    action: str,
    handoff_id: str,
    reviewer: str | None,
    body: Mapping[str, Any],
    key: str | None,
    clock: Clock,
    settings: Settings,
) -> Done:
    """Apply one reviewer action. Raises CaseError (400 bad key, 404 unknown case, 409 state or
    key conflict, 422 bad input) and writes nothing then."""
    if action not in ACTIONS:
        raise CaseError(404, f"Unknown action {action}.")
    if not key or not planning.KEY_PATTERN.match(key):
        raise CaseError(400, "Send an Idempotency-Key header (8-128 characters, one per action).")
    names = cases.reviewer_names(conn)
    if not reviewer or reviewer not in names:
        raise CaseError(422, "Pick who you are (reviewer) from the list.", field="reviewer")
    digest = _digest(action, handoff_id, reviewer, body)
    with bind(request_id=key, handoff_id=handoff_id):
        replay = _replay(conn, key, digest)
        if replay is not None:
            return replay
        if action == "book":
            return _book(conn, handoff_id, reviewer, body, key, digest, clock, settings, names)
        with transaction(conn):
            replay = _replay(conn, key, digest)
            if replay is not None:
                return replay
            now = clock.now()
            case = _case(conn, handoff_id)
            payload, result = _SIMPLE[action](conn, case, reviewer, body, names, now)
            action_id = _record(
                conn,
                handoff_id=handoff_id,
                reviewer=reviewer,
                action=action,
                payload=payload,
                result=result,
                key=key,
                digest=digest,
                now=now,
            )
            if action == "resolve":  # the primary key makes a second resolution impossible
                conn.execute(
                    "INSERT INTO case_resolutions (handoff_id, outcome, note, resolved_by, "
                    "resolved_at, action_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        handoff_id,
                        payload["outcome"],
                        payload["note"],
                        reviewer,
                        _iso(now),
                        action_id,
                    ),
                )
        log.info("case %s %s by %s", handoff_id, action, reviewer)
        return Done(action, action_id, result)
