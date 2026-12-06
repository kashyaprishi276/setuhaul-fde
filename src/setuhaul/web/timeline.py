"""Booking timeline (round 3 WP4, feature #2): one booking or hand-off replayed from stored rows.

Display only, built after the fact (the D14 rule: faithful by construction). Sources:
  - each handled driver message: chat_messages (CM-<key>-0D, the reply CM-<key>-1A) and its D14
    trace in idempotency `msg:<key>` (loop.turn_trace): the extraction, each tool step (picked by
    the model, decided by code), the reply check
  - holds, slot_claims, appointments and handoffs, linked to the exact tool step that wrote them
    through their idempotency keys (`<key>:<step>:hold_option`, `confirm_hold:<key>:<step>:…`,
    `<key>:escalate:<reason>`)
  - a shipment planned on the portal (D25): its shipment_events CREATED row, shown first as
    "Shipment created" (Person: the Demo desk; Database: the shipments row inserted)
  - seed rows from before the snapshot (appointments, chat_messages of seed threads), labelled
    `seed`. The seed keeps no status history (A25, A26): only booked/confirmed/cancelled times.

Every event is tagged Driver / AI / Code / Database / Person. AI events are reads and picks only.
Nothing here writes, calls a model or decides anything.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from setuhaul.domain import review

TAGS = ("Driver", "AI", "Code", "Database", "Person")
SOURCES = (
    "loop.turn_trace (idempotency msg:*), chat_messages, holds, slot_claims, appointments, "
    "handoffs, shipment_events, case_actions"
)
CREATED_NOTE = (
    "Planned on the portal by {actor} at {time}. {booking} Open the driver app for this load to "
    "report a delay: code offers new slots and rebooks only after the driver's YES."
)
PLAN_PREFIX = "plan:"  # D29: idempotency keys of code's booking or hand-off at creation
FINISHED = ("COMPLETED", "CANCELLED")
SEED_NOTE = (
    "Seed history only: no conversation with this service touched {what}. The seed keeps no "
    "status history (A25, A26), so only its booked, confirmed and cancelled times are known."
)
HIDDEN_TEXT = "Message text hidden: this chat belongs to another demo session."

_FACT_LABELS = {
    "eta_time": "ETA {}",
    "eta_window": "ETA window {}",
    "delay_minutes": "late by {} min",
    "delay_reason": "cause {}",
    "cause_resolved": "cause resolved: {}",
    "earliest_wanted": "wants a slot after {}",
    "latest_finish": "must finish by {}",
    "chosen_option": "picked option {}",
    "shipment_hint": "mentions {}",
    "intent": "intent {}",
    "language": "language {}",
    "safety_concern": "safety concern: {}",
    "vague_time": "vague time: {}",
}


# --------------------------------------------------------------------------- helpers


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _hhmm(value: str | None) -> str:
    d = _dt(value)
    return f"{d:%H:%M}" if d else ""


def _hms(value: str | None) -> str:
    d = _dt(value)
    return f"{d:%H:%M:%S}" if d else ""


def _visible(thread_id: str | None, sid: str | None) -> bool:
    """Web threads (WEB-<sid8>-DRV006) show their words to their own session only, like
    /api/thread; seed and scenario threads have no session."""
    if not thread_id or not thread_id.startswith("WEB-"):
        return True
    return bool(sid) and thread_id.startswith(f"WEB-{(sid or '')[:8]}-")


@dataclass
class _Event:
    ts: str
    tag: str
    kind: str
    text: str
    source: str  # conversation | seed | database | portal | review (D26)
    rows: list[str] = field(default_factory=list)
    thread_id: str | None = None
    turn: int | None = None
    tool: str | None = None
    hidden: bool = False
    refs: set[str] = field(default_factory=set)  # row ids this event is about (scope filter)

    def out(self, n: int) -> dict[str, Any]:
        d = _dt(self.ts)
        o: dict[str, Any] = {
            "n": n,
            "ts": d.isoformat(timespec="seconds") if d else self.ts,
            "day": f"{d:%Y-%m-%d}" if d else None,
            "time": f"{d:%H:%M:%S}" if d else "",
            "tag": self.tag,
            "kind": self.kind,
            "text": self.text,
            "rows": self.rows,
            "source": self.source,
            "thread_id": self.thread_id,
            "turn": self.turn,
        }
        if self.tool:
            o["tool"] = self.tool
        if self.hidden:
            o["hidden"] = True
        return o


@dataclass
class _Rows:
    """Every row about one shipment, read once."""

    shipment_id: str
    driver_id: str
    status: str
    appointments: dict[str, sqlite3.Row]
    holds: dict[str, sqlite3.Row]
    claims: list[sqlite3.Row]
    handoffs: list[sqlite3.Row]
    slots: dict[str, sqlite3.Row]
    confirms: dict[str, tuple[str, int]]  # appointment_id -> (turn key, step)
    confirm_fail: dict[tuple[str, int], str]  # (turn key, step) -> created_at of a failed confirm
    releases: dict[tuple[str, int], str]  # (turn key, step) -> created_at of release_hold
    threads: list[str]


def _slot_label(r: _Rows, slot_id: str) -> str:
    s = r.slots.get(slot_id)
    return f"{slot_id} ({s['dock_code']} {_hhmm(s['slot_start_ts'])})" if s else slot_id


def _load(conn: sqlite3.Connection, shipment_id: str) -> _Rows | None:
    sh = conn.execute(
        "SELECT shipment_id, driver_id, destination_facility_id, current_status FROM shipments "
        "WHERE shipment_id = ?",
        (shipment_id,),
    ).fetchone()
    if sh is None:
        return None
    appts = {
        a["appointment_id"]: a
        for a in conn.execute(
            "SELECT * FROM appointments WHERE shipment_id = ? ORDER BY booked_at, rowid",
            (shipment_id,),
        )
    }
    holds = {
        h["hold_id"]: h
        for h in conn.execute(
            "SELECT * FROM holds WHERE shipment_id = ? ORDER BY created_at, rowid", (shipment_id,)
        )
    }
    claims = conn.execute(
        "SELECT * FROM slot_claims WHERE shipment_id = ? ORDER BY created_at, seq, rowid",
        (shipment_id,),
    ).fetchall()
    handoffs = conn.execute(
        "SELECT * FROM handoffs WHERE shipment_id = ? ORDER BY created_at, rowid", (shipment_id,)
    ).fetchall()
    slots = {
        s["slot_id"]: s
        for s in conn.execute(
            "SELECT s.slot_id, s.slot_start_ts, d.dock_code FROM appointment_slots s "
            "JOIN docks d ON d.dock_id = s.dock_id WHERE s.facility_id = ?",
            (sh["destination_facility_id"],),
        )
    }
    threads: list[str] = []
    for (tid,) in conn.execute(
        "SELECT thread_id FROM chat_threads WHERE shipment_id = ? "
        "UNION SELECT thread_id FROM thread_state WHERE shipment_id = ? "
        "UNION SELECT thread_id FROM holds WHERE shipment_id = ? AND thread_id IS NOT NULL "
        "UNION SELECT thread_id FROM handoffs WHERE shipment_id = ? AND thread_id IS NOT NULL",
        (shipment_id,) * 4,
    ):
        threads.append(tid)

    # Capacity-level idempotency rows name the tool step that wrote them (capacity.py).
    confirms: dict[str, tuple[str, int]] = {}
    confirm_fail: dict[tuple[str, int], str] = {}
    releases: dict[tuple[str, int], str] = {}
    marks = ",".join("?" * len(threads))
    keys = [
        k
        for (k,) in conn.execute(
            f"SELECT external_message_id FROM chat_messages WHERE thread_id IN ({marks}) "
            "AND chat_message_id LIKE 'CM-%-0D' AND external_message_id IS NOT NULL",
            threads,
        )
    ]
    for turn_key in keys:
        for row in conn.execute(
            "SELECT idem_key, result_json, created_at FROM idempotency "
            "WHERE substr(idem_key, 1, ?) = ? OR substr(idem_key, 1, ?) = ?",
            (
                len(turn_key) + 14,
                f"confirm_hold:{turn_key}:",
                len(turn_key) + 14,
                f"release_hold:{turn_key}:",
            ),
        ):
            op, _, rest = row["idem_key"].partition(":")
            key, step = _split_step(rest)
            if key != turn_key:
                continue
            if op == "confirm_hold":
                res = json.loads(row["result_json"] or "{}")
                if res.get("appointment_id"):
                    confirms[res["appointment_id"]] = (key, step)
                else:
                    confirm_fail[(key, step)] = row["created_at"]
            else:
                releases[(key, step)] = row["created_at"]
    return _Rows(
        shipment_id=sh["shipment_id"],
        driver_id=sh["driver_id"],
        status=sh["current_status"],
        appointments=appts,
        holds=holds,
        claims=claims,
        handoffs=handoffs,
        slots=slots,
        confirms=confirms,
        confirm_fail=confirm_fail,
        releases=releases,
        threads=threads,
    )


def _split_step(tool_key: str) -> tuple[str | None, int]:
    """`<turn key>:<step>:<tool>` (loop._execute) -> (turn key, step)."""
    parts = tool_key.rsplit(":", 2)
    if len(parts) != 3 or not parts[1].isdigit():
        return None, -1
    return parts[0], int(parts[1])


# --------------------------------------------------------------------------- wording (code's)


def _facts_text(facts: dict[str, Any] | None) -> str:
    if not facts:
        return "Read nothing it could use from the message."
    bits = []
    for k, v in facts.items():
        if v in (None, "", [], False) and k != "cause_resolved":
            continue
        if isinstance(v, list):
            v = "-".join(str(x) for x in v)
        if isinstance(v, str) and k in ("delay_reason",):
            v = v.lower()
        bits.append(_FACT_LABELS.get(k, k + " {}").format(v))
    return "Read: " + " · ".join(bits) + ". Facts only, not a decision."


def _one(result: Any) -> dict[str, Any]:
    if isinstance(result, list):
        return result[0] if result else {}
    return result if isinstance(result, dict) else {}


def _verdict_text(step: dict[str, Any], trace: dict[str, Any], shipment_id: str) -> str:
    tool = step.get("tool", "?")
    if tool == "reopen":  # D27: code decides who owns an escalated thread
        res = step.get("result") or {}
        if step.get("verdict") != "ran":
            return f"Kept case {res.get('case')} with a person: {step.get('why', '')}."
        if res.get("closed_by_agent"):
            return (
                f"Took the chat back from the queue: {step.get('why', '')}. Closed case "
                f"{res.get('case')} as the agent (outcome OTHER), guarded and audited."
            )
        return f"Gave the chat back to the agent: {step.get('why', '')}."
    if step.get("picked_by") == "code" and step.get("verdict") == "ran":
        prefix = "Question limit, so code searched from the backend ETA (LOW). "
        return prefix + _verdict_text({**step, "picked_by": "model"}, trace, shipment_id)
    if step.get("verdict") != "ran":
        return f"Refused {tool}: {step.get('why', 'not allowed')}."
    res = _one(step.get("result"))
    esc = (
        next(
            (x for x in step.get("result", []) if isinstance(x, dict) and "reason" in x),
            None,
        )
        if isinstance(step.get("result"), list)
        else None
    )
    lost = trace.get("lost") or {}
    where = f"{lost.get('dock', '')} {lost.get('start', '')}".strip()
    if tool == "identify_shipment":
        status = res.get("status")
        if status == "RESOLVED":
            return (
                f"Identified {shipment_id} from the driver's live shipments in the database, "
                "without asking."
            )
        if status == "AMBIGUOUS":
            return "Found more than one live shipment for this driver: asked which one (A18)."
        return f"Could not identify the shipment ({status})."
    if tool == "get_current_appointment":
        return f"Looked up the current appointment: {res.get('appointment') or 'none'}."
    if tool == "search_options":
        n, appr = res.get("options", 0), res.get("needs_approval", 0)
        if n:
            text = f"Checked every slot at the facility: showed {n} that fit (shown is not held)"
        else:
            text = "Checked every slot at the facility: none fits"
        if appr:
            text += f"; {appr} need a person's approval"
        if esc:
            text += f". Escalated {esc['reason']} ({esc.get('to', '')})"
        return text + "."
    if tool == "hold_option":
        out = res.get("outcome")
        if out == "HELD":
            return "Re-checked the option inside the transaction: still feasible. Held it."
        return f"Re-checked the option: {where} {out} ({lost.get('reason', '')}). Nothing held."
    if tool == "confirm_hold":
        out = res.get("outcome")
        if out == "CONFIRMED":
            return "Re-checked at commit against fresh rows: still feasible. Booked."
        return f"Re-checked at commit: {out} ({lost.get('reason', '')}). Nothing booked."
    if tool == "release_hold":
        return "Released the hold." if res.get("released") else "No active hold to release."
    if tool == "check_status":
        return f"Read the shipment status: {res.get('status')}."
    if tool == "escalate":
        return f"Escalated: {res.get('reason')} ({res.get('to')})."
    if tool == "propose_sequence":
        return (
            f"Facility scheduler proposed {res.get('proposed') or 'no slot'} "
            "(a proposal only: nothing held or booked)."
        )
    return f"Ran {tool}."


def _check_text(check: dict[str, Any]) -> str:
    result = check.get("result")
    if result == "passed":
        return "Reply check passed: every dock and time in the reply was supplied by code (D8)."
    if result == "reworded":
        return (
            "Reply check rejected the first wording ("
            + "; ".join(check.get("problems", []))
            + "); the re-worded reply passed (D8)."
        )
    if result == "template":
        return (
            "Reply check rejected the model's wording twice ("
            + "; ".join(check.get("problems", []))
            + "): code's template was sent instead (D8)."
        )
    return "No reply wording this turn."


# --------------------------------------------------------------------------- row events


def _claim_rows(claims: list[sqlite3.Row]) -> list[str]:
    return [f"slot_claims {c['claim_id']}" for c in claims]


def _hold_created(
    r: _Rows, h: sqlite3.Row, source: str = "conversation", **kw: Any
) -> list[_Event]:
    ev = [
        _Event(
            ts=h["created_at"],
            tag="Database",
            kind="hold",
            text=(
                f"Hold {h['hold_id']} ACTIVE on {_slot_label(r, h['first_slot_id'])}, "
                f"expires {_hms(h['expires_at'])}."
            ),
            source=source,
            rows=[f"holds {h['hold_id']}"],
            refs={h["hold_id"]},
            **kw,
        )
    ]
    for c in r.claims:
        if c["hold_id"] == h["hold_id"] and c["created_at"] == h["created_at"]:
            ev.append(
                _Event(
                    ts=c["created_at"],
                    tag="Database",
                    kind="claim",
                    text=f"Claim {c['claim_id']} HOLD ACTIVE on {_slot_label(r, c['slot_id'])}.",
                    source=source,
                    rows=[f"slot_claims {c['claim_id']}"],
                    refs={h["hold_id"]},
                    **kw,
                )
            )
    return ev


def _hold_ended(r: _Rows, h: sqlite3.Row, why: str, source: str, **kw: Any) -> list[_Event]:
    status = h["hold_status"]
    ended = [c for c in r.claims if c["hold_id"] == h["hold_id"] and c["claim_status"] == status]
    return [
        _Event(
            ts=h["updated_at"],
            tag="Database",
            kind="hold",
            text=f"Hold {h['hold_id']} ACTIVE → {status}: {why}.",
            source=source,
            rows=[f"holds {h['hold_id']}", *_claim_rows(ended)],
            refs={h["hold_id"]},
            **kw,
        )
    ]


def _confirm_rows(r: _Rows, apt_id: str, source: str = "conversation", **kw: Any) -> list[_Event]:
    """The confirm transaction's writes, in capacity._confirm's order."""
    a = r.appointments[apt_id]
    ev: list[_Event] = []
    old_id = a["replaced_appointment_id"]
    if old_id and old_id in r.appointments:
        old = r.appointments[old_id]
        ev.append(
            _Event(
                ts=old["cancelled_at"] or a["booked_at"],
                tag="Database",
                kind="appointment",
                text=(
                    f"Appointment {old_id} {old['appointment_status']}: "
                    f"{old['cancellation_reason']}."
                ),
                source=source,
                rows=[f"appointments {old_id}"],
                refs={old_id, apt_id},
                **kw,
            )
        )
        for c in r.claims:
            if c["appointment_id"] == old_id and c["claim_status"] == "CANCELLED":
                ev.append(
                    _Event(
                        ts=c["updated_at"],
                        tag="Database",
                        kind="claim",
                        text=(
                            f"Claim {c['claim_id']} on {_slot_label(r, c['slot_id'])} "
                            "CANCELLED with it."
                        ),
                        source=source,
                        rows=[f"slot_claims {c['claim_id']}"],
                        refs={old_id, apt_id},
                        **kw,
                    )
                )
    ev.append(
        _Event(
            ts=a["booked_at"],
            tag="Database",
            kind="appointment",
            text=(
                f"Appointment {apt_id} CONFIRMED on {_slot_label(r, a['slot_id'])} "
                f"({a['booking_source']})."
            ),
            source=source,
            rows=[f"appointments {apt_id}"],
            refs={apt_id},
            **kw,
        )
    )
    hold_ids: set[str] = set()
    for c in r.claims:
        if c["appointment_id"] != apt_id:
            continue
        if c["hold_id"]:
            hold_ids.add(c["hold_id"])
            text = f"Claim {c['claim_id']} on {_slot_label(r, c['slot_id'])}: HOLD → BOOKING."
        else:
            text = f"Claim {c['claim_id']} BOOKING ACTIVE on {_slot_label(r, c['slot_id'])}."
        ev.append(
            _Event(
                ts=c["updated_at"],
                tag="Database",
                kind="claim",
                text=text,
                source=source,
                rows=[f"slot_claims {c['claim_id']}"],
                refs={apt_id},
                **kw,
            )
        )
    for hid in sorted(hold_ids):
        h = r.holds.get(hid)
        if h is not None and h["hold_status"] == "CONFIRMED":
            ev.append(
                _Event(
                    ts=h["updated_at"],
                    tag="Database",
                    kind="hold",
                    text=f"Hold {hid} ACTIVE → CONFIRMED (now a booking).",
                    source=source,
                    rows=[f"holds {hid}"],
                    refs={hid, apt_id},
                    **kw,
                )
            )
    return ev


def _handoff_rows(
    conn: sqlite3.Connection, ho: sqlite3.Row, source: str, **kw: Any
) -> list[_Event]:
    ev = [
        _Event(
            ts=ho["created_at"],
            tag="Database",
            kind="handoff",
            text=(
                f"Hand-off record {ho['handoff_id']}: {ho['reason_code']}, {ho['urgency']}, "
                f"{ho['delivery_status']}."
            ),
            source=source,
            rows=[f"handoffs {ho['handoff_id']}"],
            refs={ho["handoff_id"]},
            **kw,
        )
    ]
    who = None
    if ho["recipient_contact_id"]:
        c = conn.execute(
            "SELECT contact_name, contact_role FROM facility_contacts WHERE contact_id = ?",
            (ho["recipient_contact_id"],),
        ).fetchone()
        if c is not None:
            who = f"{c['contact_name']} ({c['contact_role'].replace('_', ' ').lower()})"
    text = (
        f"{who} has the case ({ho['recipient_contact_id']})."
        if who
        else "Ops queue has the case: no reachable contact on file (A22, A30)."
    )
    ev.append(
        _Event(
            ts=ho["created_at"],
            tag="Person",
            kind="handoff_recipient",
            text=text,
            source=source,
            rows=[f"handoffs {ho['handoff_id']}"],
            refs={ho["handoff_id"]},
            **kw,
        )
    )
    reviewed = conn.execute(
        "SELECT 1 FROM case_actions WHERE handoff_id = ? LIMIT 1", (ho["handoff_id"],)
    ).fetchone()
    if ho["taken_by"] and reviewed is None:  # with /cases actions, each one is its own event
        ev.append(
            _Event(
                ts=ho["taken_at"] or ho["created_at"],
                tag="Person",
                kind="handoff_taken",
                text=f"Taken by {ho['taken_by']}.",
                source=source,
                rows=[f"handoffs {ho['handoff_id']}"],
                refs={ho["handoff_id"]},
                **kw,
            )
        )
    return ev


# --------------------------------------------------------------------------- turns


@dataclass
class _Group:
    anchor: str
    order: int
    events: list[_Event]


def _turn_events(
    conn: sqlite3.Connection,
    r: _Rows,
    msg: sqlite3.Row,
    turn_no: int,
    sid: str | None,
    used: set[str],
) -> list[_Event]:
    key = msg["external_message_id"] or msg["chat_message_id"][3:-3]
    tid = msg["thread_id"]
    show = _visible(tid, sid)
    kw: dict[str, Any] = {"thread_id": tid, "turn": turn_no}
    stored = conn.execute(
        "SELECT result_json FROM idempotency WHERE idem_key = ?", (f"msg:{key}",)
    ).fetchone()
    result = json.loads(stored[0]) if stored and stored[0] else {}
    trace: dict[str, Any] = result.get("trace") or {}
    turn_ref = f"turn:{key}"

    voice = " (voice)" if trace.get("input_mode") == "voice" else ""
    ev = [
        _Event(
            ts=msg["message_ts"],
            tag="Driver",
            kind="driver_message",
            text=(f"“{msg['message_text']}”{voice}" if show else HIDDEN_TEXT),
            source="conversation",
            rows=[f"chat_messages {msg['chat_message_id']}"],
            hidden=not show,
            refs={turn_ref},
            **kw,
        )
    ]
    if msg["is_duplicate"]:
        ev.append(
            _Event(
                ts=msg["message_ts"],
                tag="Code",
                kind="duplicate",
                text=(
                    "Same driver, same words within 10 minutes (A20): replayed the earlier "
                    "reply. No tool ran."
                ),
                source="conversation",
                rows=[f"idempotency msg:{key}"],
                refs={turn_ref},
                **kw,
            )
        )
        return ev
    at = trace.get("at") or msg["message_ts"]
    if trace:
        ev.append(
            _Event(
                ts=at,
                tag="AI",
                kind="extraction",
                text=_facts_text(trace.get("facts")),
                source="conversation",
                rows=[f"idempotency msg:{key}"],
                refs={turn_ref},
                **kw,
            )
        )

    handoffs = [h for h in r.handoffs if h["idempotency_key"].startswith(f"{key}:escalate:")]
    placed_handoffs = False
    for i, step in enumerate(trace.get("steps") or []):
        tool = step.get("tool", "?")
        by_code = step.get("picked_by") == "code"  # D27: reopen, question-limit search
        if not by_code:
            ev.append(
                _Event(
                    ts=at,
                    tag="AI",
                    kind="tool_pick",
                    text=f"Picked the tool {tool}.",
                    source="conversation",
                    tool=tool,
                    rows=[f"idempotency msg:{key}"],
                    refs={turn_ref},
                    **kw,
                )
            )
        if step.get("verdict") != "ran" or tool == "reopen":
            rows: list[str] = []
        elif by_code:
            rows = [f"idempotency tool:{tool}:{key}:limit:{tool}"]
        else:
            rows = [f"idempotency tool:{tool}:{key}:{i}:{tool}"]
        ev.append(
            _Event(
                ts=at,
                tag="Code",
                kind="tool_verdict",
                text=_verdict_text(step, trace, r.shipment_id),
                source="conversation",
                tool=tool,
                rows=rows,
                refs={turn_ref},
                **kw,
            )
        )
        for h in r.holds.values():
            if h["idempotency_key"] == f"{key}:{i}:hold_option":
                # A switch releases the shipment's previous hold in the same transaction.
                for old in r.holds.values():
                    if (
                        old["hold_id"] != h["hold_id"]
                        and old["hold_status"] == "RELEASED"
                        and old["updated_at"] == h["created_at"]
                        and old["hold_id"] not in used
                    ):
                        used.add(old["hold_id"])
                        ev += _hold_ended(
                            r, old, "the driver chose another option", "conversation", **kw
                        )
                ev += _hold_created(r, h, **kw)
        for apt_id, (k, s) in r.confirms.items():
            if k == key and s == i:
                used.add(apt_id)
                if r.appointments[apt_id]["replaced_appointment_id"]:
                    used.add(f"cancel:{r.appointments[apt_id]['replaced_appointment_id']}")
                ev += _confirm_rows(r, apt_id, **kw)
        ended_at = r.confirm_fail.get((key, i)) or r.releases.get((key, i))
        if ended_at:
            why = (
                "re-checked at commit, no longer feasible"
                if (key, i) in r.confirm_fail
                else "released"
            )
            for h in r.holds.values():
                if (
                    h["hold_status"] in ("RELEASED", "EXPIRED")
                    and h["updated_at"] == ended_at
                    and h["thread_id"] == tid
                    and h["hold_id"] not in used
                ):
                    used.add(h["hold_id"])
                    if h["hold_status"] == "EXPIRED":
                        why = "its 5-minute hold had run out"
                    ev += _hold_ended(r, h, why, "conversation", **kw)
        res = step.get("result")
        results = res if isinstance(res, list) else [res]
        if handoffs and any(isinstance(x, dict) and "reason" in x for x in results):
            for ho in handoffs:
                used.add(ho["handoff_id"])
                ev += _handoff_rows(conn, ho, "conversation", **kw)
            placed_handoffs = True
    if handoffs and not placed_handoffs:  # safety, "talk to a person", LLM failure, 3rd question
        for ho in handoffs:
            used.add(ho["handoff_id"])
            ev += _handoff_rows(conn, ho, "conversation", **kw)

    reply = conn.execute(
        "SELECT * FROM chat_messages WHERE chat_message_id = ?", (f"CM-{key}-1A",)
    ).fetchone()
    check = trace.get("reply_check") or {}
    if reply is not None:
        templated = check.get("result") == "template"
        ev.append(
            _Event(
                ts=reply["message_ts"],
                tag="Code" if templated else "AI",
                kind="reply",
                text=(
                    ("Template reply: " if templated else "Worded the reply: ")
                    + (f"“{reply['message_text']}”" if show else HIDDEN_TEXT)
                ),
                source="conversation",
                rows=[f"chat_messages {reply['chat_message_id']}"],
                hidden=not show,
                refs={turn_ref},
                **kw,
            )
        )
    if trace:
        ev.append(
            _Event(
                ts=reply["message_ts"] if reply is not None else at,
                tag="Code",
                kind="reply_check",
                text=_check_text(check)
                + f" Thread {trace.get('state_before')} → {trace.get('state_after')}.",
                source="conversation",
                rows=[f"idempotency msg:{key}"],
                refs={turn_ref},
                **kw,
            )
        )
    return ev


def _seed_appointment(r: _Rows, a: sqlite3.Row, used: set[str]) -> list[_Event]:
    apt = a["appointment_id"]
    rows = [f"appointments {apt}"]
    # Migrations 001/002 backfill a BOOKING claim for each live seed booking (state-model §1).
    backfill = [
        f"slot_claims {c['claim_id']} (backfilled)"
        for c in r.claims
        if c["appointment_id"] == apt and c["claim_id"].startswith("CLM-SEED-")
    ]
    ev = [
        _Event(
            ts=a["booked_at"],
            tag="Database",
            kind="appointment",
            text=(
                f"Seed: appointment {apt} booked on {_slot_label(r, a['slot_id'])} by "
                f"{a['booking_source']}, before the snapshot."
            ),
            source="seed",
            rows=rows + backfill,
            refs={apt},
        )
    ]
    if a["confirmed_at"]:
        ref = a["warehouse_confirmation_ref"]
        ev.append(
            _Event(
                ts=a["confirmed_at"],
                tag="Database",
                kind="appointment",
                text=f"Seed: {apt} confirmed" + (f", warehouse ref {ref}." if ref else "."),
                source="seed",
                rows=rows,
                refs={apt},
            )
        )
    if a["cancelled_at"] and f"cancel:{apt}" not in used:
        ev.append(
            _Event(
                ts=a["cancelled_at"],
                tag="Database",
                kind="appointment",
                text=f"Seed: {apt} {a['appointment_status']}: {a['cancellation_reason']}.",
                source="seed",
                rows=rows,
                refs={apt},
            )
        )
    elif a["appointment_status"] in ("NO_SHOW", "COMPLETED", "IN_PROGRESS") and a["updated_at"]:
        ev.append(
            _Event(
                ts=a["updated_at"],
                tag="Database",
                kind="appointment",
                text=f"Seed: {apt} {a['appointment_status']} (last update; no history kept).",
                source="seed",
                rows=rows,
                refs={apt},
            )
        )
    return ev


def _seed_message(m: sqlite3.Row) -> _Event:
    tag = {
        "DRIVER": "Driver",
        "AGENT": "AI",
        "OPERATIONS": "Person",
        "WAREHOUSE": "Person",
        "SYSTEM": "Database",
    }.get(m["sender_type"], "Database")
    who = "the old chat agent" if m["sender_type"] == "AGENT" else m["sender_type"].lower()
    return _Event(
        ts=m["message_ts"],
        tag=tag,
        kind="seed_message",
        text=f"Seed chat, {who}: “{m['message_text']}”",
        source="seed",
        rows=[f"chat_messages {m['chat_message_id']}"],
        thread_id=m["thread_id"],
    )


def _created_events(conn: sqlite3.Connection, shipment_id: str) -> list[_Event]:
    """The portal's audit record (D25) as two events: the person who planned it, then the row."""
    out: list[_Event] = []
    for e in conn.execute(
        "SELECT * FROM shipment_events WHERE shipment_id = ? AND event_type = 'CREATED' "
        "ORDER BY created_at, rowid",
        (shipment_id,),
    ):
        p = json.loads(e["payload_json"])
        f = p.get("fields", {})
        fac = conn.execute(
            "SELECT city FROM facilities WHERE facility_id = ?",
            (f.get("destination_facility_id"),),
        ).fetchone()
        veh = conn.execute(
            "SELECT registration_number FROM vehicles WHERE vehicle_id = ?",
            (f.get("vehicle_id"),),
        ).fetchone()
        to = fac["city"] if fac else f.get("destination_facility_id")
        reg = veh["registration_number"] if veh else f.get("vehicle_id")
        cold = ", temperature controlled" if f.get("temperature_control_required") else ""
        pallets = f", {f['pallet_count']} pallets" if f.get("pallet_count") is not None else ""
        refs = {f"created:{shipment_id}"}
        out.append(
            _Event(
                ts=e["created_at"],
                tag="Person",
                kind="shipment_created",
                text=(
                    f"Shipment created by {e['actor']} on the {e['source']}: "
                    f"{f.get('customer_name')}, {f.get('product_category')}, "
                    f"{f.get('load_weight_kg')} kg{pallets}, from {f.get('origin_name')} "
                    f"({f.get('origin_city')}) to {to}; {f.get('required_dock_type')} dock{cold}, "
                    f"{f.get('priority_code')} priority; driver {f.get('driver_id')}, vehicle "
                    f"{reg}; departs {_hhmm(f.get('planned_departure'))}, "
                    f"ETA {_hhmm(f.get('planned_eta'))}, unload {f.get('expected_unload_min')} min."
                ),
                source="portal",
                rows=[f"shipment_events {e['event_id']}"],
                refs=refs,
            )
        )
        out.append(
            _Event(
                ts=e["created_at"],
                tag="Database",
                kind="shipment_row",
                text=(
                    f"Shipment {shipment_id} inserted as {p.get('status', 'ASSIGNED')} "
                    f"({p.get('order_reference', '')}), every field checked by code in one "
                    "transaction; code books the dock next (D29)."
                ),
                source="portal",
                rows=[f"shipments {shipment_id}", f"shipment_events {e['event_id']}"],
                refs=refs,
            )
        )
    return out


def _plan_events(conn: sqlite3.Connection, r: _Rows, used: set[str]) -> tuple[list[_Event], str]:
    """D29: what code did right after the create (plan_booking.book_new_shipment): the booking it
    made for the planned ETA, with its rows, or the hand-off it opened. Returns (events, note)."""
    row = conn.execute(
        "SELECT original_eta_ts FROM shipments WHERE shipment_id = ?", (r.shipment_id,)
    ).fetchone()
    eta = _hhmm(row[0]) if row else "?"
    search = (
        f"Code searched the planned ETA {eta} with the driver chat's own search (feasibility, "
        "then priority)"
    )
    for h in r.holds.values():
        if not h["idempotency_key"].startswith(PLAN_PREFIX) or h["hold_status"] != "CONFIRMED":
            continue
        apt = next((c["appointment_id"] for c in r.claims if c["hold_id"] == h["hold_id"]), None)
        if apt is None or apt not in r.appointments:
            continue
        label = _slot_label(r, h["first_slot_id"])
        used.update({h["hold_id"], apt})
        ev = [
            _Event(
                ts=h["created_at"],
                tag="Code",
                kind="plan_booking",
                text=(
                    f"{search} and booked {label}: hold, then confirm, re-checked at commit "
                    "(D29). No model was involved."
                ),
                source="portal",
                rows=[],
                refs={apt},
            ),
            *_hold_created(r, h, source="portal"),
            *_confirm_rows(r, apt, source="portal"),
        ]
        return ev, f"Code booked {label} for its planned ETA."
    for ho in r.handoffs:
        if not ho["idempotency_key"].startswith(PLAN_PREFIX):
            continue
        used.add(ho["handoff_id"])
        ev = [
            _Event(
                ts=ho["created_at"],
                tag="Code",
                kind="plan_booking",
                text=(
                    f"{search}: no slot fits, so nothing was booked and code opened a "
                    f"{ho['reason_code']} hand-off for a person on /cases (D29)."
                ),
                source="portal",
                rows=[],
                refs={ho["handoff_id"]},
            ),
            *_handoff_rows(conn, ho, "portal", thread_id=None),
        ]
        return ev, "No slot fits its planned ETA, so a person has the case on /cases."
    return [], "No dock is booked yet."


# --------------------------------------------------------------------------- human review (D26)


def _case_events(
    conn: sqlite3.Connection, r: _Rows, sid: str | None, used: set[str]
) -> list[tuple[str, list[_Event]]]:
    """Every /cases action on this shipment's hand-offs (case_actions, migration 004), tagged
    Person; a booking adds code's re-check and the rows it wrote, like a driver's confirm turn."""
    if not r.handoffs:
        return []
    names = {
        c["contact_id"]: c["contact_name"]
        for c in conn.execute("SELECT contact_id, contact_name FROM facility_contacts")
    }
    names["DESK"] = "Demo desk"
    names[review.AGENT_ACTOR] = review.AGENT_NAME  # D27: the agent closed it, not a person
    by_id = {h["handoff_id"]: h for h in r.handoffs}
    marks = ",".join("?" * len(by_id))
    out: list[tuple[str, list[_Event]]] = []
    for a in conn.execute(
        f"SELECT * FROM case_actions WHERE handoff_id IN ({marks}) "
        "ORDER BY julianday(created_at), rowid",
        list(by_id),
    ):
        ho = by_id[a["handoff_id"]]
        who = f"{names.get(a['actor'], a['actor'])} ({a['actor']})"
        p = json.loads(a["payload_json"] or "{}")
        res = json.loads(a["result_json"] or "{}")
        kind = a["action"].lower()
        kw: dict[str, Any] = {"thread_id": ho["thread_id"]}
        rows = [f"case_actions {a['action_id']}"]
        refs = {ho["handoff_id"]}
        note = f": “{p['note']}”" if p.get("note") else ""
        show = _visible(ho["thread_id"], sid)
        said, extra, hidden = "", [f"handoffs {ho['handoff_id']}"], False
        tail: list[_Event] = []  # what code and the database did, after the Person event

        if kind == "take":
            said = f"{who} took case {ho['handoff_id']} on /cases."
        elif kind == "release":
            said = f"{who} released the case back to the queue{note}."
        elif kind == "reescalate":
            said = (
                f"{who} re-escalated the case: {res.get('urgency_before')} → URGENT, back at the "
                f"top of the queue{note}."
            )
        elif kind == "message":
            words = f"“{p.get('text', '')}”" if show else HIDDEN_TEXT
            said = f"Coordinator {who} messaged the driver: {words}"
            extra, hidden = [f"chat_messages {res.get('message_id')}"], not show
        elif kind == "resolve":
            said = f"{who} resolved the case: {p.get('outcome')}{note}."
        elif kind == "book":
            apt = res.get("appointment_id")
            slot = _slot_label(r, res.get("slot_id", ""))
            eta = p.get("eta_used") or {}
            gate = (
                f"a gate time typed by the reviewer ({p['eta']})"
                if p.get("eta")
                else f"the ETA code uses ({eta.get('time', '?')})"
            )
            approval = ""
            if p.get("approved_reasons"):
                approval = (
                    f" Manager approval for {', '.join(p['approved_reasons'])}: "
                    f"“{p.get('approval_note', '')}”."
                )
            if apt:
                refs.add(apt)
            said = f"{who} picked {slot} for the driver, for {gate}.{approval}"
            extra = []
            tail.append(
                _Event(
                    ts=a["created_at"],
                    tag="Code",
                    kind="case_recheck",
                    text=(
                        f"Re-checked {slot} at commit against fresh rows: still "
                        f"{res.get('verdict')}. Booked through capacity.hold_option → "
                        f"confirm_hold as {res.get('booking_source')}."
                    ),
                    source="review",
                    rows=rows,
                    refs=set(refs),
                    **kw,
                )
            )
            if p.get("eta_update_id"):
                tail.append(
                    _Event(
                        ts=a["created_at"],
                        tag="Database",
                        kind="case_eta",
                        text=(
                            f"ETA {p.get('eta')} recorded as agreed by {who} "
                            f"(eta_updates {p['eta_update_id']}, OPERATIONS_OVERRIDE); "
                            f"shipments.latest_eta_ts updated."
                        ),
                        source="review",
                        rows=[f"eta_updates {p['eta_update_id']}"],
                        refs=set(refs),
                        **kw,
                    )
                )
            if apt and apt in r.appointments:
                used.add(apt)
                old = r.appointments[apt]["replaced_appointment_id"]
                if old:
                    used.add(f"cancel:{old}")
                hid = res.get("hold_id")
                if hid:
                    used.add(hid)
                tail += _confirm_rows(r, apt, source="review", **kw)
            if res.get("message_id"):
                text = f"“{res.get('message_text', '')}”" if show else HIDDEN_TEXT
                tail.append(
                    _Event(
                        ts=a["created_at"],
                        tag="Code",
                        kind="case_confirmation",
                        text=f"Sent the driver code's confirmation (D8 check passed): {text}",
                        source="review",
                        rows=[f"chat_messages {res['message_id']}"],
                        hidden=not show,
                        refs=set(refs),
                        **kw,
                    )
                )
        if not said:
            continue
        person = _Event(
            ts=a["created_at"],
            tag="Code" if a["actor"] == review.AGENT_ACTOR else "Person",
            kind=f"case_{kind}",
            text=said,
            source="review",
            rows=rows + extra,
            hidden=hidden,
            refs=set(refs),
            **kw,
        )
        out.append((a["created_at"], [person, *tail]))
    return out


# --------------------------------------------------------------------------- entry point


def build(
    conn: sqlite3.Connection,
    *,
    shipment_id: str | None = None,
    appointment_id: str | None = None,
    sid: str | None = None,
) -> dict[str, Any]:
    """Ordered events for one shipment (every booking and hand-off it had) or one appointment
    (the conversation that made it, its rows, and its cancellation if any). Raises ValueError
    unless exactly one id is given, KeyError for an unknown id."""
    if (shipment_id is None) == (appointment_id is None):
        raise ValueError("give exactly one of shipment_id or appointment_id")
    if appointment_id is not None:
        row = conn.execute(
            "SELECT shipment_id FROM appointments WHERE appointment_id = ?", (appointment_id,)
        ).fetchone()
        if row is None:
            raise KeyError(appointment_id)
        shipment_id = row[0]
    assert shipment_id is not None
    r = _load(conn, shipment_id)
    if r is None:
        raise KeyError(shipment_id)

    used: set[str] = set()
    groups: list[_Group] = []
    order = 0
    created = _created_events(conn, shipment_id)
    plan_note = ""
    if created:  # first: the shipment existed before anything happened to it
        groups.append(_Group(created[0].ts, order, created))
        plan, plan_note = _plan_events(conn, r, used)
        if plan:  # then code's booking or hand-off for the planned ETA (D29)
            order += 1
            groups.append(_Group(created[0].ts, order, plan))
    for tid in r.threads:
        turn_no = 0
        for m in conn.execute(
            "SELECT * FROM chat_messages WHERE thread_id = ? ORDER BY message_ts, rowid", (tid,)
        ):
            cid = m["chat_message_id"]
            if cid.startswith("CM-") and cid.endswith("-0D"):
                turn_no += 1
                order += 1
                groups.append(
                    _Group(m["message_ts"], order, _turn_events(conn, r, m, turn_no, sid, used))
                )
            elif not cid.startswith(("CM-", "CO-")):  # CO-: a coordinator's, shown below
                order += 1
                groups.append(_Group(m["message_ts"], order, [_seed_message(m)]))

    # D26: what people did on /cases, one group per action (a booking with its rows).
    for anchor, evs in _case_events(conn, r, sid, used):
        order += 1
        groups.append(_Group(anchor, order, evs))

    loose: list[_Event] = []
    for a in r.appointments.values():
        if a["appointment_id"] not in r.confirms and a["appointment_id"] not in used:
            loose += _seed_appointment(r, a, used)
    for h in r.holds.values():
        if h["hold_id"] in used or h["hold_status"] == "ACTIVE":
            continue
        if h["hold_status"] == "EXPIRED":
            why = f"its 5-minute hold ran out at {_hms(h['expires_at'])}"
            loose += _hold_ended(r, h, why, "database", thread_id=h["thread_id"])
        elif h["hold_status"] == "RELEASED":
            loose += _hold_ended(r, h, "released", "database", thread_id=h["thread_id"])
    for ho in r.handoffs:
        if ho["handoff_id"] not in used:
            loose += _handoff_rows(conn, ho, "database", thread_id=ho["thread_id"])
    for e in loose:
        order += 1
        groups.append(_Group(e.ts, order, [e]))

    groups.sort(key=lambda g: (datetime.fromisoformat(g.anchor), g.order))
    events = [e for g in groups for e in g.events]

    if appointment_id is not None:
        events = _appointment_scope(r, events, appointment_id)

    conversation = any(e.source == "conversation" and e.kind == "driver_message" for e in events)
    portal = any(e.source == "portal" for e in events)
    reviewed = any(e.source == "review" for e in events)
    seed_only = not conversation and not portal and not reviewed
    what = f"appointment {appointment_id}" if appointment_id else f"shipment {shipment_id}"
    note = SEED_NOTE.format(what=what) if seed_only else None
    if portal and not conversation:
        actor = conn.execute(
            "SELECT actor FROM shipment_events WHERE shipment_id = ? ORDER BY created_at LIMIT 1",
            (r.shipment_id,),
        ).fetchone()[0]
        note = CREATED_NOTE.format(actor=actor, time=_hhmm(created[0].ts), booking=plan_note)
    out = [e.out(i + 1) for i, e in enumerate(events)]
    return {
        "scope": {"appointment_id": appointment_id, "shipment_id": r.shipment_id},
        "shipment_id": r.shipment_id,
        "driver_id": r.driver_id,
        "appointment_ids": list(r.appointments),
        "threads": r.threads,
        "status": r.status,
        "created_on_portal": bool(created),
        # D25: continue the live flow for this load in the Driver app (live loads only)
        "driver_url": (
            f"/driver?driver={r.driver_id}&shipment={r.shipment_id}"
            if r.status not in FINISHED
            else None
        ),
        "seed_only": seed_only,
        "note": note,
        "events": out,
        "counts": dict(Counter(e["tag"] for e in out)),
        "sources": SOURCES,
    }


def _appointment_scope(r: _Rows, events: list[_Event], appointment_id: str) -> list[_Event]:
    """Keep what is about this appointment. For a booking made in chat: every turn of the thread
    that made it, up to and including the confirm turn."""
    link = r.confirms.get(appointment_id)
    if link is None:
        return [e for e in events if appointment_id in e.refs]
    key, _ = link
    confirm = next(
        (e for e in events if f"turn:{key}" in e.refs and e.kind == "driver_message"), None
    )
    if confirm is None:
        return [e for e in events if appointment_id in e.refs]
    tid, last_turn = confirm.thread_id, confirm.turn or 0
    return [
        e
        for e in events
        if appointment_id in e.refs
        or (
            e.source == "conversation"
            and e.thread_id == tid
            and e.turn is not None
            and e.turn <= last_turn
        )
    ]
