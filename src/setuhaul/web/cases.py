"""Human review (round 6 WP8, decision D26): the read side of the /cases page.

The case queue and one case's view, from stored rows only: handoffs (migration 001: the case,
who has it now, its urgency), case_resolutions and case_actions (migration 004: the outcome and
the audit trail), shipments / drivers / facilities, the hand-off's own chat thread and code's
slot verdicts. The slots are domain/feasibility.evaluate_options on the lens's own inputs
(feasibility_view.evaluate_for), ordered by domain/review.rank_slots; nothing here judges a slot.

Read-only: SELECTs only. The routes (web/cases_routes.py) also switch the connection to
PRAGMA query_only, so no GET can change a row.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from setuhaul import repo
from setuhaul.config import Settings
from setuhaul.contracts import HandoffRecord, SlotOption
from setuhaul.domain import review
from setuhaul.web import feasibility_view as views
from setuhaul.web.shipments_routes import get_shipment
from setuhaul.web.timeline import HIDDEN_TEXT, _visible

TABS = ("open", "mine", "resolved")
DESK = {"id": "DESK", "name": "Demo desk", "role": "Demo desk", "facility_id": None}
SOURCES = (
    "handoffs (001), case_actions and case_resolutions (004), shipments, drivers, facilities, "
    "facility_contacts, chat_messages; slots: domain/feasibility.evaluate_options ranked by "
    "domain/review.rank_slots"
)

_QUEUE_SQL = """
SELECT h.handoff_id, h.thread_id, h.shipment_id, h.facility_id, h.reason_code, h.urgency,
       h.recipient_contact_id, h.delivery_status, h.created_at, h.taken_by, h.taken_at,
       r.outcome, r.note, r.resolved_by, r.resolved_at,
       COALESCE(s.driver_id, t.driver_id) AS driver_id, d.driver_name,
       f.facility_name, f.city AS facility_city
FROM handoffs h
LEFT JOIN case_resolutions r ON r.handoff_id = h.handoff_id
LEFT JOIN shipments s ON s.shipment_id = h.shipment_id
LEFT JOIN chat_threads t ON t.thread_id = h.thread_id
LEFT JOIN drivers d ON d.driver_id = COALESCE(s.driver_id, t.driver_id)
LEFT JOIN facilities f ON f.facility_id = h.facility_id
"""


class UnknownReviewer(ValueError):
    """The reviewer id is not a named, active facility contact or the demo desk."""


def _ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _role(code: str) -> str:
    return code.replace("_", " ").capitalize()


# --------------------------------------------------------------------------- reviewers


def reviewers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Who can act on a case: the named, active facility contacts (never a vacant position), then
    the demo desk. No real sign-in: the demo passcode gate stays the only gate."""
    out = [
        {
            "id": r["contact_id"],
            "name": r["contact_name"],
            "role": _role(r["contact_role"]),
            "facility_id": r["facility_id"],
        }
        for r in conn.execute(
            "SELECT contact_id, contact_name, contact_role, facility_id FROM facility_contacts "
            "WHERE active_flag = 1 AND COALESCE(TRIM(contact_name), '') <> '' "
            "AND contact_name NOT LIKE 'Vacant%' ORDER BY facility_id, contact_id"
        )
    ]
    return [*out, dict(DESK)]


def reviewer_names(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["id"]: r["name"] for r in reviewers(conn) if r["id"] != review.AGENT_ACTOR}


def display_names(conn: sqlite3.Connection) -> dict[str, str]:
    """Reviewer names plus the agent (D27), for showing who took or resolved a case. Display
    only: acting on a case checks reviewer_names, which never contains the agent."""
    return {**reviewer_names(conn), review.AGENT_ACTOR: review.AGENT_NAME}


def check_reviewer(conn: sqlite3.Connection, reviewer: str | None) -> str | None:
    if reviewer is None:
        return None
    if reviewer not in reviewer_names(conn):
        raise UnknownReviewer(reviewer)
    return reviewer


# --------------------------------------------------------------------------- the queue


def _first_takes(conn: sqlite3.Connection) -> dict[str, datetime]:
    first: dict[str, datetime] = {}
    for hid, at in conn.execute(
        "SELECT handoff_id, created_at FROM case_actions WHERE action = 'TAKE' AND actor <> ?",
        (review.AGENT_ACTOR,),  # D27: the agent's takes are not a person's pickup time
    ):
        t = datetime.fromisoformat(at)
        if hid not in first or t < first[hid]:
            first[hid] = t
    return first


def _row(r: sqlite3.Row, now: datetime, names: dict[str, str]) -> dict[str, Any]:
    created = datetime.fromisoformat(r["created_at"])
    resolved_at = _ts(r["resolved_at"])
    resolution = None
    if r["outcome"] is not None:
        assert resolved_at is not None
        resolution = {
            "outcome": r["outcome"],
            "note": r["note"],
            "resolved_by": r["resolved_by"],
            "resolved_by_name": names.get(r["resolved_by"], r["resolved_by"]),
            "resolved_at": r["resolved_at"],
            "minutes_to_resolve": review.minutes_between(created, resolved_at),
        }
    return {
        "handoff_id": r["handoff_id"],
        "urgency": r["urgency"],
        "reason_code": r["reason_code"],
        "reason_text": review.CASE_REASON_TEXT.get(r["reason_code"], r["reason_code"]),
        "shipment_id": r["shipment_id"],
        "thread_id": r["thread_id"],
        "driver": (
            {"driver_id": r["driver_id"], "name": r["driver_name"]} if r["driver_id"] else None
        ),
        "facility": (
            {
                "facility_id": r["facility_id"],
                "name": r["facility_name"],
                "city": r["facility_city"],
            }
            if r["facility_id"]
            else None
        ),
        "created_at": r["created_at"],
        "waiting_min": review.minutes_between(created, resolved_at or now),
        "status": review.case_status(r["taken_by"], resolution is not None),
        "taken_by": r["taken_by"],
        "taken_by_name": names.get(r["taken_by"], r["taken_by"]) if r["taken_by"] else None,
        "taken_at": r["taken_at"],
        "recipient_contact_id": r["recipient_contact_id"],
        "delivery_status": r["delivery_status"],
        "resolution": resolution,
    }


def _all_rows(conn: sqlite3.Connection, now: datetime) -> list[dict[str, Any]]:
    names = display_names(conn)
    rows = [_row(r, now, names) for r in conn.execute(_QUEUE_SQL)]
    rows.sort(
        key=lambda c: review.queue_key(
            c["urgency"], datetime.fromisoformat(c["created_at"]), c["handoff_id"]
        )
    )
    return rows


def queue(
    conn: sqlite3.Connection, now: datetime, tab: str = "open", reviewer: str | None = None
) -> dict[str, Any]:
    """One tab of the queue (open = not resolved, taken or not; mine = not resolved and taken by
    `reviewer`; resolved), URGENT first then oldest, plus the KPI tiles and tab counts."""
    if tab not in TABS:
        raise ValueError(f"unknown tab {tab!r}")
    check_reviewer(conn, reviewer)
    if tab == "mine" and reviewer is None:
        raise UnknownReviewer("the Mine tab needs a reviewer")
    rows = _all_rows(conn, now)
    unresolved = [c for c in rows if c["resolution"] is None]
    mine = [c for c in unresolved if reviewer is not None and c["taken_by"] == reviewer]
    resolved = [c for c in rows if c["resolution"] is not None]
    # Resolved: most recently resolved first.
    resolved.sort(
        key=lambda c: datetime.fromisoformat(c["resolution"]["resolved_at"]), reverse=True
    )
    today = now.date()
    resolved_today = [
        c
        for c in resolved
        if datetime.fromisoformat(c["resolution"]["resolved_at"]).astimezone(now.tzinfo).date()
        == today
    ]
    created = {c["handoff_id"]: datetime.fromisoformat(c["created_at"]) for c in rows}
    pickups = [
        (t - created[hid]).total_seconds() / 60
        for hid, t in _first_takes(conn).items()
        if hid in created
    ]
    shown = {"open": unresolved, "mine": mine, "resolved": resolved}[tab]
    return {
        "now": now.isoformat(),
        "tab": tab,
        "reviewer": reviewer,
        "reviewers": reviewers(conn),
        "tabs": {"open": len(unresolved), "mine": len(mine), "resolved": len(resolved)},
        "kpis": {
            "open": len(unresolved),
            "urgent": sum(c["urgency"] == "URGENT" for c in unresolved),
            "unassigned": sum(c["taken_by"] is None for c in unresolved),
            "taken_by_me": len(mine),
            "resolved_today": len(resolved_today),
            "median_pickup_min": review.median_minutes(pickups),
            "picked_up": len(pickups),
        },
        "cases": shown,
        "sources": SOURCES,
    }


def count(conn: sqlite3.Connection) -> dict[str, int]:
    """The sidebar badge: cases not resolved yet, how many URGENT, how many nobody has taken."""
    row = conn.execute(
        "SELECT COUNT(*) AS open, COALESCE(SUM(h.urgency = 'URGENT'), 0) AS urgent, "
        "COALESCE(SUM(h.taken_by IS NULL), 0) AS unassigned FROM handoffs h "
        "WHERE NOT EXISTS (SELECT 1 FROM case_resolutions r WHERE r.handoff_id = h.handoff_id)"
    ).fetchone()
    return {"open": row["open"], "urgent": row["urgent"], "unassigned": row["unassigned"]}


def case_row(conn: sqlite3.Connection, handoff_id: str, now: datetime) -> dict[str, Any] | None:
    """One queue row (as /api/cases lists it), or None for an unknown hand-off."""
    r = conn.execute(_QUEUE_SQL + " WHERE h.handoff_id = ?", (handoff_id,)).fetchone()
    return _row(r, now, display_names(conn)) if r is not None else None


def coordinator_messages(
    conn: sqlite3.Connection, thread_id: str | None, after: str | None = None
) -> list[dict[str, Any]]:
    """Messages a coordinator sent into `thread_id` (sender OPERATIONS, D26), oldest first; with
    `after`, only those written after that message. The Driver app shows them as they arrive."""
    if thread_id is None:
        return []
    names = reviewer_names(conn)
    floor = 0
    if after:
        row = conn.execute(
            "SELECT rowid FROM chat_messages WHERE chat_message_id = ? AND thread_id = ?",
            (after, thread_id),
        ).fetchone()
        floor = row[0] if row else 0
    return [
        {
            "id": m["chat_message_id"],
            "ts": m["message_ts"],
            "sender": "OPERATIONS",
            "label": f"Coordinator ({names.get(m['sender_reference'], m['sender_reference'])})",
            "text": m["message_text"],
        }
        for m in conn.execute(
            "SELECT rowid, * FROM chat_messages WHERE thread_id = ? AND sender_type = 'OPERATIONS' "
            "AND rowid > ? ORDER BY rowid",
            (thread_id, floor),
        )
    ]


# --------------------------------------------------------------------------- one case


def _brief(o: SlotOption) -> dict[str, Any]:
    return {
        "slot_id": o.slot_ids[0],
        "dock_code": o.dock_code,
        "start": f"{o.slot_start:%H:%M}",
        "verdict": o.verdict.value,
        "reasons": [r.value for r in o.reasons],
    }


def _record(conn: sqlite3.Connection, raw: str) -> dict[str, Any]:
    rec = HandoffRecord.model_validate_json(raw)
    recipient = None
    if rec.recipient_contact_id:
        c = conn.execute(
            "SELECT contact_id, contact_name, contact_role, phone, email FROM facility_contacts "
            "WHERE contact_id = ?",
            (rec.recipient_contact_id,),
        ).fetchone()
        if c is not None:
            recipient = {
                "contact_id": c["contact_id"],
                "name": c["contact_name"],
                "role": _role(c["contact_role"]),
                "phone": c["phone"],
                "email": c["email"],
            }
    return {
        "reason": rec.reason.value,
        "reason_text": review.CASE_REASON_TEXT.get(rec.reason.value, rec.reason.value),
        "urgency_at_escalation": rec.urgency.value,
        "summary": rec.summary,
        "recommended_action": rec.recommended_action,
        "facts": rec.facts,
        "options_tried": [_brief(o) for o in rec.options_tried],
        "needs_approval_options": [_brief(o) for o in rec.needs_approval_options],
        "recipient": recipient,
        "delivery_status": rec.delivery_status,
        "created_at": rec.created_at.isoformat(),
    }


def _chat(
    conn: sqlite3.Connection,
    thread_id: str | None,
    sid: str | None,
    driver: dict[str, Any] | None,
    names: dict[str, str],
) -> dict[str, Any]:
    """The hand-off's thread, oldest first. A web thread shows its words to its own browser session
    only (the /timeline rule): other sessions see who spoke and when, not what."""
    if thread_id is None:
        return {"thread_id": None, "visible": True, "messages": []}
    show = _visible(thread_id, sid)
    messages = []
    for m in conn.execute(
        "SELECT chat_message_id, sender_type, sender_reference, message_text, message_ts "
        "FROM chat_messages WHERE thread_id = ? ORDER BY julianday(message_ts), rowid",
        (thread_id,),
    ):
        kind = m["sender_type"]
        if kind == "DRIVER":
            label = driver["name"] if driver else "Driver"
        elif kind == "AGENT":
            label = "Assistant"
        elif kind in ("OPERATIONS", "WAREHOUSE"):
            ref = m["sender_reference"]
            label = f"Coordinator ({names.get(ref, ref)})" if ref else "Coordinator"
        else:
            label = "System"
        messages.append(
            {
                "id": m["chat_message_id"],
                "ts": m["message_ts"],
                "sender": kind,
                "label": label,
                "text": m["message_text"] if show else HIDDEN_TEXT,
                "hidden": not show,
            }
        )
    return {"thread_id": thread_id, "visible": show, "messages": messages}


def _slot(s: review.RankedSlot, end: datetime) -> dict[str, Any]:
    o = s.option
    return {
        "slot_id": o.slot_ids[0],
        "slot_ids": list(o.slot_ids),
        "option_id": o.option_id,
        "dock_id": o.dock_id,
        "dock_code": o.dock_code,
        "dock_type": s.dock_type,
        "dock_match": s.dock_match,
        "scarce": o.scarce,
        "start": o.slot_start.isoformat(),
        "end": end.isoformat(),
        "report_by": o.report_by.isoformat(),
        "unload_start": o.unload_start.isoformat(),
        "unload_end": o.unload_end.isoformat(),
        "verdict": o.verdict.value,
        "reasons": [r.value for r in o.reasons],
        "reason_text": [review.SLOT_REASON_TEXT[r] for r in o.reasons],
        "approval_reasons": [r.value for r in s.approval_reasons],
        "rank": s.rank,
    }


def slots(
    conn: sqlite3.Connection,
    shipment_id: str,
    thread_id: str | None,
    now: datetime,
    settings: Settings,
    eta_hhmm: str | None = None,
) -> dict[str, Any] | None:
    """Code's verdict on every slot for this truck, ranked for a person. `eta_hhmm` re-runs it for
    a typed gate time (the what-if path; raises ValueError for a malformed time)."""
    what_if_at = views.what_if_time(eta_hhmm, now) if eta_hhmm is not None else None
    sc = repo.load_shipment_context(conn, shipment_id)
    if sc is None:
        return None
    th = views.thread_for(conn, thread_id, sc.shipment_id)
    inp = views.evaluate_for(conn, sc, th, now, settings, what_if_at)
    ends = {s.slot_id: s.end for s in inp.snap.slots}
    dock_types = {d.dock_id: d.dock_type for d in inp.snap.docks}
    ranked = review.rank_slots(
        inp.evaluated,
        dock_types,
        required_dock_type=sc.required_dock_type,
        slot_ends=ends,
        now=now,
    )

    def out(items: tuple[review.RankedSlot, ...]) -> list[dict[str, Any]]:
        return [_slot(s, ends[s.option.slot_ids[0]]) for s in items]

    body: dict[str, Any] = {
        "eta_used": views.eta_used(inp),
        "filters": {
            "earliest_wanted": inp.earliest_wanted.isoformat() if inp.earliest_wanted else None,
            "latest_finish": inp.latest_finish.isoformat() if inp.latest_finish else None,
        },
        "feasible": out(ranked.feasible),
        "needs_approval": out(ranked.needs_approval),
        "infeasible": out(ranked.infeasible),
        "counts": {
            "checked": len(inp.evaluated),
            "feasible": len(ranked.feasible),
            "needs_approval": len(ranked.needs_approval),
            "refused": len(ranked.infeasible),
            "past": ranked.past,
            "by_reason": ranked.reason_counts,
        },
        "reason_text": {r.value: t for r, t in review.SLOT_REASON_TEXT.items()},
        "rule": (
            "FEASIBLE first (earliest start, then the dock type the load needs), then "
            "NEEDS_APPROVAL (a manager may approve: starts after 21:00 or finishes after close). "
            "Verdicts: domain/feasibility.evaluate_options; order: domain/review.rank_slots."
        ),
    }
    if what_if_at is not None:
        body["what_if"] = views.what_if_info(inp, now, settings)
    return body


def _history(conn: sqlite3.Connection, handoff_id: str, names: dict[str, str]) -> list[Any]:
    return [
        {
            "action_id": a["action_id"],
            "action": a["action"],
            "actor": a["actor"],
            "actor_name": names.get(a["actor"], a["actor"]),
            "payload": json.loads(a["payload_json"] or "{}"),
            "result": json.loads(a["result_json"] or "{}"),
            "created_at": a["created_at"],
        }
        for a in conn.execute(
            "SELECT * FROM case_actions WHERE handoff_id = ? ORDER BY julianday(created_at), rowid",
            (handoff_id,),
        )
    ]


def case_view(
    conn: sqlite3.Connection,
    handoff_id: str,
    now: datetime,
    settings: Settings,
    sid: str | None,
    eta_hhmm: str | None = None,
) -> dict[str, Any]:
    """Everything a reviewer needs for one case. Raises KeyError for an unknown hand-off and
    ValueError for a malformed `eta_hhmm`."""
    r = conn.execute(_QUEUE_SQL + " WHERE h.handoff_id = ?", (handoff_id,)).fetchone()
    if r is None:
        raise KeyError(handoff_id)
    names = display_names(conn)
    row = _row(r, now, names)
    raw = conn.execute(
        "SELECT record_json FROM handoffs WHERE handoff_id = ?", (handoff_id,)
    ).fetchone()[0]
    shipment_id = row["shipment_id"]
    return {
        "now": now.isoformat(),
        "case": row,
        "record": _record(conn, raw),
        "trip": get_shipment(conn, shipment_id, now) if shipment_id else None,
        "chat": _chat(conn, row["thread_id"], sid, row["driver"], names),
        "slots": (
            slots(conn, shipment_id, row["thread_id"], now, settings, eta_hhmm)
            if shipment_id
            else None
        ),
        "history": _history(conn, handoff_id, names),
        "sources": SOURCES,
    }
