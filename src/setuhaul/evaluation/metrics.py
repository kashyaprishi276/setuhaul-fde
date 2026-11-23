"""Brief measures (p. 9), computed from the database after a run: one function per measure.

They read the DB only, so they score any run the same way: scenario replay, the live demo, or
the untouched seed (the baseline). Two measures re-use the domain rules after the fact:
bookings that break a hard rule, and priority-policy violations.

    python -m setuhaul.evaluation.metrics --baseline   # seed snapshot at 10:15 → eval/results/
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from setuhaul import repo
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import Confidence, EtaEstimate, EtaSource, ShipmentContext, Verdict
from setuhaul.domain import feasibility

LIVE = ("PENDING_CONFIRMATION", "CONFIRMED", "IN_PROGRESS")
OUTCOME_STATES = ("CONFIRMED", "OPTIONS_SHOWN", "ESCALATED", "CLOSED")
BLOCKING_EVENTS = ("BREAKDOWN", "MAINTENANCE", "MANUAL_BLOCK")  # D10


def _ts(raw: str | None) -> datetime | None:
    return datetime.fromisoformat(raw) if raw else None


def _minutes(delta: timedelta) -> int:
    return round(delta.total_seconds() / 60)


# --- conflicting / duplicate allocations


def allocation_integrity(conn: sqlite3.Connection) -> dict[str, int]:
    """Every count must be 0. Decision 13; the same invariant the concurrency tests assert."""
    q = {
        "slots_with_two_active_claims": """
            SELECT COUNT(*) FROM (SELECT slot_id FROM slot_claims WHERE claim_status = 'ACTIVE'
                                  GROUP BY slot_id HAVING COUNT(*) > 1)""",
        "slots_with_two_live_appointments": f"""
            SELECT COUNT(*) FROM (SELECT slot_id FROM appointments
                                  WHERE appointment_status IN {LIVE}
                                  GROUP BY slot_id HAVING COUNT(*) > 1)""",
        "shipments_with_two_current_appointments": f"""
            SELECT COUNT(*) FROM (SELECT shipment_id FROM appointments
                                  WHERE is_current = 1 AND appointment_status IN {LIVE}
                                  GROUP BY shipment_id HAVING COUNT(*) > 1)""",
        "booking_claims_without_live_appointment": f"""
            SELECT COUNT(*) FROM slot_claims c LEFT JOIN appointments a USING (appointment_id)
            WHERE c.claim_status = 'ACTIVE' AND c.claim_kind = 'BOOKING'
              AND (a.appointment_id IS NULL OR a.appointment_status NOT IN {LIVE})""",
        "live_appointments_without_claim": f"""
            SELECT COUNT(*) FROM appointments a
            WHERE a.appointment_status IN {LIVE}
              AND NOT EXISTS (SELECT 1 FROM slot_claims c WHERE c.appointment_id = a.appointment_id
                                AND c.claim_status = 'ACTIVE' AND c.slot_id = a.slot_id)""",
        "shipments_with_two_active_holds": """
            SELECT COUNT(*) FROM (SELECT shipment_id FROM holds WHERE hold_status = 'ACTIVE'
                                  GROUP BY shipment_id HAVING COUNT(*) > 1)""",
    }
    return {name: conn.execute(sql).fetchone()[0] for name, sql in q.items()}


# --- no-slot escalations handled correctly


REQUIRED_RECORD_KEYS = ("summary", "facts", "recommended_action", "reason")


def escalation_quality(conn: sqlite3.Connection) -> dict[str, Any]:
    """Complete hand-off record, a reachable recipient or the ops queue, and urgency for
    perishable loads (decisions 10 and 12; A22, A30)."""
    rows = conn.execute(
        """
        SELECT h.handoff_id, h.urgency, h.delivery_status, h.record_json, h.recipient_contact_id,
               s.temperature_control_required AS perishable,
               fc.active_flag, fc.contact_name, fc.email, fc.phone
        FROM handoffs h
        LEFT JOIN shipments s ON s.shipment_id = h.shipment_id
        LEFT JOIN facility_contacts fc ON fc.contact_id = h.recipient_contact_id
        """
    ).fetchall()
    problems: list[dict[str, str]] = []
    for r in rows:
        record = json.loads(r["record_json"])
        missing = [k for k in REQUIRED_RECORD_KEYS if not record.get(k)]
        if missing:
            problems.append({"handoff_id": r["handoff_id"], "problem": f"missing {missing}"})
        if r["delivery_status"] == "DELIVERED":
            reachable = (
                r["active_flag"] == 1
                and (r["email"] or r["phone"])
                and "vacant" not in (r["contact_name"] or "").lower()
            )
            if not reachable:
                problems.append({"handoff_id": r["handoff_id"], "problem": "unreachable recipient"})
        if r["perishable"] == 1 and r["urgency"] != "URGENT":
            problems.append({"handoff_id": r["handoff_id"], "problem": "perishable not URGENT"})
    bad = {p["handoff_id"] for p in problems}
    return {
        "handoffs": len(rows),
        "handled_correctly": len(rows) - len(bad),
        "share_correct": round((len(rows) - len(bad)) / len(rows), 4) if rows else None,
        "to_ops_queue": sum(r["delivery_status"] == "OPS_QUEUE" for r in rows),
        "problems": problems,
    }


# --- conversation measures


def conversations(conn: sqlite3.Connection, thread_ids: list[str] | None = None) -> dict[str, Any]:
    """Turns and time to a usable outcome, clarification questions, share resolved without a
    person. Only threads the service handled (thread_state rows)."""
    sql = """
        SELECT ts.thread_id, ts.state, ts.clarification_count,
               (SELECT COUNT(*) FROM chat_messages m
                 WHERE m.thread_id = ts.thread_id AND m.sender_type = 'DRIVER'
                   AND m.is_duplicate = 0) AS driver_turns,
               (SELECT MIN(m.message_ts) FROM chat_messages m
                 WHERE m.thread_id = ts.thread_id AND m.sender_type = 'DRIVER') AS first_ts,
               (SELECT MAX(m.message_ts) FROM chat_messages m
                 WHERE m.thread_id = ts.thread_id AND m.sender_type = 'AGENT') AS last_reply_ts
        FROM thread_state ts
    """
    rows = conn.execute(sql).fetchall()
    if thread_ids is not None:
        rows = [r for r in rows if r["thread_id"] in set(thread_ids)]
    threads = []
    for r in rows:
        first, last = _ts(r["first_ts"]), _ts(r["last_reply_ts"])
        threads.append(
            {
                "thread_id": r["thread_id"],
                "final_state": r["state"],
                "driver_turns": r["driver_turns"],
                "clarifications": r["clarification_count"],
                "minutes_to_last_reply": _minutes(last - first) if first and last else None,
                "usable_outcome": r["state"] in OUTCOME_STATES,
            }
        )
    usable = [t for t in threads if t["usable_outcome"]]
    escalated = [t for t in threads if t["final_state"] == "ESCALATED"]

    def median(xs: list[int | None]) -> float | None:
        vals = [x for x in xs if x is not None]
        return statistics.median(vals) if vals else None

    return {
        "threads": len(threads),
        "usable_outcomes": len(usable),
        "median_driver_turns_to_outcome": median([t["driver_turns"] for t in usable]),
        "median_minutes_to_outcome": median([t["minutes_to_last_reply"] for t in usable]),
        "median_clarifications": median([t["clarifications"] for t in threads]),
        "max_clarifications": max((t["clarifications"] for t in threads), default=None),
        "resolved_without_takeover": len(usable) - len(escalated),
        "escalated": len(escalated),
        "per_thread": threads,
    }


# --- options later found infeasible · priority-policy violations


def _chat_bookings(conn: sqlite3.Connection, *, seed: bool = False) -> list[sqlite3.Row]:
    """Live DRIVER_CHAT appointments made by this service (seed=False), or the two left by the
    previous chat assistant in the seed (seed=True: APT1013, APT1014A, still pending)."""
    ours = "c.claim_id NOT LIKE 'CLM-SEED-%'"
    return conn.execute(
        f"""
        SELECT a.appointment_id, a.shipment_id, a.slot_id,
               COALESCE(a.confirmed_at, a.booked_at) AS confirmed_at, sl.dock_id, sl.slot_start_ts
        FROM appointments a JOIN appointment_slots sl USING (slot_id)
        WHERE a.booking_source = 'DRIVER_CHAT' AND a.appointment_status IN {LIVE}
          AND {"NOT " if seed else ""}EXISTS (
                SELECT 1 FROM slot_claims c WHERE c.appointment_id = a.appointment_id
                  AND c.claim_status = 'ACTIVE' AND {ours})
        ORDER BY confirmed_at, a.appointment_id
        """
    ).fetchall()


def _options_at(
    conn: sqlite3.Connection,
    ctx: ShipmentContext,
    arrival: datetime,
    now: datetime,
    settings: Settings,
):
    eta = EtaEstimate(
        shipment_id=ctx.shipment_id,
        earliest=arrival,
        latest=arrival,
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis="post-hoc audit",
    )
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, now)
    return snap, feasibility.evaluate_options(ctx, eta, snap, now, settings)


def _planned_arrival(
    conn: sqlite3.Connection, appointment_id: str, slot_start: datetime, gate: timedelta
) -> datetime:
    """The gate arrival the booking was planned on: its hold's unload start minus gate-to-dock.
    Seed bookings have no hold, so they are judged as if the truck arrives just in time."""
    row = conn.execute(
        "SELECT h.unload_start_ts FROM holds h JOIN slot_claims c ON c.hold_id = h.hold_id "
        "WHERE c.appointment_id = ? LIMIT 1",
        (appointment_id,),
    ).fetchone()
    planned = _ts(row[0]) if row else None
    return (planned or slot_start) - gate


def booking_rule_breaks(
    conn: sqlite3.Connection, settings: Settings, *, seed: bool = False
) -> dict[str, Any]:
    """Every booking the service confirmed, re-checked after the run against every hard rule
    (dock type, reefer, weight, blocked or outage slots, hours, 21:00) at the arrival it was
    planned on, and its claims compared with the slots that unload needs (I5).
    Must be 0 (brief measure "options later found infeasible"; decision 9, rule 3)."""
    gate = timedelta(minutes=settings.gate_to_dock_min)
    breaks: list[dict[str, Any]] = []
    rows = _chat_bookings(conn, seed=seed)
    for r in rows:
        ctx = repo.load_shipment_context(conn, r["shipment_id"])
        confirmed = _ts(r["confirmed_at"])
        start = _ts(r["slot_start_ts"])
        assert ctx is not None and confirmed is not None and start is not None
        arrival = _planned_arrival(conn, r["appointment_id"], start, gate)
        _, options = _options_at(conn, ctx, arrival, confirmed, settings)
        opt = next((o for o in options if o.slot_ids[0] == r["slot_id"]), None)
        claimed = {
            row[0]
            for row in conn.execute(
                "SELECT slot_id FROM slot_claims WHERE appointment_id = ? "
                "AND claim_status = 'ACTIVE' AND claim_kind = 'BOOKING'",
                (r["appointment_id"],),
            )
        }
        if opt is None or opt.verdict != Verdict.FEASIBLE:
            breaks.append(
                {
                    "appointment_id": r["appointment_id"],
                    "shipment_id": r["shipment_id"],
                    "reasons": [] if opt is None else [x.value for x in opt.reasons],
                }
            )
        elif set(opt.slot_ids) != claimed:
            breaks.append(
                {
                    "appointment_id": r["appointment_id"],
                    "shipment_id": r["shipment_id"],
                    "reasons": [f"claims {sorted(claimed)} != needed {list(opt.slot_ids)}"],
                }
            )
    return {"chat_bookings": len(rows), "rule_breaks": len(breaks), "details": breaks}


def priority_violations(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    """Bookings on a reefer or heavy dock the truck did not need, while a standard dock was
    feasible for it at the same time or earlier (decision 7, U2 working policy). Must be 0.
    Re-checked on the end-of-run state, so a standard slot taken later is not counted: the
    count can only err low, and every scarce booking is listed for review."""
    gate = timedelta(minutes=settings.gate_to_dock_min)
    scarce: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    for r in _chat_bookings(conn):
        ctx = repo.load_shipment_context(conn, r["shipment_id"])
        confirmed = _ts(r["confirmed_at"])
        start = _ts(r["slot_start_ts"])
        assert ctx is not None and confirmed is not None and start is not None
        snap, options = _options_at(conn, ctx, start - gate, confirmed, settings)
        dock = next(d for d in snap.docks if d.dock_id == r["dock_id"])
        if not feasibility.is_scarce_for(ctx, dock):
            continue
        entry = {
            "appointment_id": r["appointment_id"],
            "shipment_id": r["shipment_id"],
            "dock_id": r["dock_id"],
        }
        scarce.append(entry)
        by_dock = {d.dock_id: d for d in snap.docks}
        better = [
            o
            for o in options
            if o.verdict == Verdict.FEASIBLE
            and not feasibility.is_scarce_for(ctx, by_dock[o.dock_id])
            and o.slot_start <= start
        ]
        if better:
            violations.append({**entry, "standard_alternative": better[0].option_id})
    return {"scarce_bookings": scarce, "violations": len(violations), "details": violations}


# --- driver waiting after rescheduling


def yard_waiting(conn: sqlite3.Connection, now: datetime, gate_to_dock_min: int) -> dict[str, Any]:
    """Trucks inside the gate but not yet docked: minutes from gate-in to their booked unload
    start, if the booking can still be met. A booking whose slot started before the truck can
    reach the dock is not usable (A27); those trucks have no answer at all."""
    rows = conn.execute(
        f"""
        SELECT c.shipment_id, c.gate_in_ts, sl.slot_start_ts, sl.slot_end_ts, a.appointment_id
        FROM facility_checkins c
        LEFT JOIN appointments a ON a.shipment_id = c.shipment_id AND a.is_current = 1
             AND a.appointment_status IN {LIVE}
        LEFT JOIN appointment_slots sl ON sl.slot_id = a.slot_id
        WHERE c.gate_in_ts IS NOT NULL AND c.dock_in_ts IS NULL
        ORDER BY c.shipment_id
        """
    ).fetchall()
    trucks = []
    for r in rows:
        gate_in = _ts(r["gate_in_ts"])
        assert gate_in is not None
        earliest_dock = max(gate_in + timedelta(minutes=gate_to_dock_min), now)
        start = _ts(r["slot_start_ts"])
        usable = start is not None and start >= earliest_dock - timedelta(minutes=30)
        unload = max(start, earliest_dock) if usable and start else None
        trucks.append(
            {
                "shipment_id": r["shipment_id"],
                "appointment_id": r["appointment_id"],
                "gate_in": r["gate_in_ts"],
                "booked_start": r["slot_start_ts"],
                "booking_usable": usable,
                "waiting_min": _minutes(unload - gate_in) if unload else None,
                "waited_so_far_min": _minutes(now - gate_in),
            }
        )
    with_answer = [t["waiting_min"] for t in trucks if t["waiting_min"] is not None]
    return {
        "trucks_in_yard": len(trucks),
        "with_usable_booking": len(with_answer),
        "without_usable_booking": len(trucks) - len(with_answer),
        "mean_waiting_min": round(statistics.mean(with_answer), 1) if with_answer else None,
        "per_truck": trucks,
    }


# --- warehouse slot utilisation


def slot_utilisation(
    conn: sqlite3.Connection, facility_id: str, now: datetime, until: datetime
) -> dict[str, Any]:
    """Of the usable slots between now and `until` (OPEN, not under a blocking outage, not yet
    started), how many carry an ACTIVE booking."""
    rows = conn.execute(
        f"""
        SELECT sl.slot_id,
               EXISTS (SELECT 1 FROM slot_claims c WHERE c.slot_id = sl.slot_id
                         AND c.claim_status = 'ACTIVE' AND c.claim_kind = 'BOOKING') AS booked,
               EXISTS (SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
                         AND e.event_type IN {BLOCKING_EVENTS}
                         AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
                         AND (e.event_end_ts IS NULL
                              OR julianday(e.event_end_ts) > julianday(sl.slot_start_ts))
                      ) AS outage
        FROM appointment_slots sl
        WHERE sl.facility_id = ? AND sl.slot_status = 'OPEN'
          AND julianday(sl.slot_start_ts) >= julianday(?)
          AND julianday(sl.slot_start_ts) < julianday(?)
        """,
        (facility_id, now.isoformat(), until.isoformat()),
    ).fetchall()
    usable = [r for r in rows if not r["outage"]]
    booked = sum(r["booked"] for r in usable)
    return {
        "facility_id": facility_id,
        "window": [now.isoformat(), until.isoformat()],
        "usable_slots": len(usable),
        "booked": booked,
        "utilisation": round(booked / len(usable), 4) if usable else None,
    }


# --- report


def report(
    conn: sqlite3.Connection, now: datetime, settings: Settings, facility_id: str = "FAC-JAI-01"
) -> dict[str, Any]:
    until = now.replace(hour=22, minute=0, second=0, microsecond=0)
    return {
        "as_of": now.isoformat(),
        "allocation_integrity": allocation_integrity(conn),
        "escalations": escalation_quality(conn),
        "conversations": conversations(conn),
        "yard_waiting": yard_waiting(conn, now, settings.gate_to_dock_min),
        "slot_utilisation": slot_utilisation(conn, facility_id, now, until),
        "booking_rule_breaks": booking_rule_breaks(conn, settings),
        "previous_assistant_rule_breaks": booking_rule_breaks(conn, settings, seed=True),
        "priority_violations": priority_violations(conn, settings),
    }


def main() -> None:  # pragma: no cover - thin CLI
    from setuhaul.clock import SNAPSHOT_TS
    from setuhaul.db import working_connection

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="score the untouched seed")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "eval/results/baseline.json")
    args = parser.parse_args()
    settings = Settings.from_env()
    conn = working_connection(settings)
    try:
        result = report(conn, SNAPSHOT_TS, settings)
    finally:
        conn.close()
    result["note"] = "Seed snapshot before the service runs (baseline)." if args.baseline else ""
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":  # pragma: no cover
    main()
