"""Customer analytics (round 3 WP2, decision D20): the Overview and Integrity screens of /analytics.

Read-only. Every function here runs SELECTs only (no transaction, no write) and returns plain dicts
the web layer sends as JSON. All of this module's own SQL is in `QUERIES`; the measures that
already exist are reused from `evaluation/metrics.py` (allocation_integrity, slot_utilisation,
yard_waiting, conversations, booking_rule_breaks) and `capacity.integrity_violations`, so the
dashboard and the scoring harness can never disagree.

Every metric carries:
  value / denominator   the number and what it is out of (None when the source is missing)
  label                 what the tile says
  source                where the number comes from: `analytics.QUERIES[...]`, a function, or a
                        recorded file under eval/results/
  kind                  "live" (the working database, now) or "recorded" (a past run's file)
  label_kind            the caption the page prints next to it ("live …" / "recorded run …")
  scope                 the facility the number covers, or "all facilities"

Minutes from julianday() arithmetic are rounded (`round_minutes`) before any comparison: SHP1017's
exact 30-minute slip computes as 30.000000223517 and would otherwise read as "past the 30-minute
grace" (round 3 research, queries.sql carrier.scorecard).
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from setuhaul import capacity
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.domain import review as review_domain
from setuhaul.evaluation import metrics

RESULTS_DIR = REPO_ROOT / "eval" / "results"
INTEGRITY_FILE = "integrity.json"
METRICS_FILE = "metrics.json"
DEFAULT_FACILITY = "FAC-JAI-01"
ALL = "all facilities"

LIVE_CAPTION = "live · working database"
RECORDED_CAPTION = "recorded run"

# --------------------------------------------------------------------------- SQL (read-only)
# Named SELECTs; the screen functions run only these plus the reused evaluation/metrics.py checks.
# Timestamps carry +05:30, so they are compared with julianday(), never as text.

_BLOCKING = "('BREAKDOWN','MAINTENANCE','MANUAL_BLOCK')"  # D10: outages that block a slot

QUERIES: dict[str, str] = {
    "facility": """
        SELECT facility_id, facility_name, close_time, checkin_grace_min
        FROM facilities WHERE facility_id = :facility_id""",
    # Driver exceptions reported on the clock's day; DUPLICATE rows are counted apart (EXC009).
    "exceptions_today": """
        SELECT COALESCE(SUM(exception_status <> 'DUPLICATE'), 0) AS exceptions,
               COALESCE(SUM(exception_status = 'DUPLICATE'), 0) AS duplicates
        FROM driver_exceptions
        WHERE julianday(reported_at) >= julianday(:day_start)
          AND julianday(reported_at) < julianday(:day_end)""",
    "exception_status": """
        SELECT exception_status AS status, COUNT(*) AS n
        FROM driver_exceptions
        WHERE exception_status <> 'DUPLICATE'
          AND julianday(reported_at) >= julianday(:day_start)
          AND julianday(reported_at) < julianday(:day_end)
        GROUP BY exception_status ORDER BY n DESC, exception_status""",
    # Raw slip in minutes (effective ETA minus original ETA) of every live inbound truck.
    # Rounded in Python (round_minutes) before it is compared with anything.
    "inbound_slip": """
        SELECT s.shipment_id, s.destination_facility_id AS facility_id, f.checkin_grace_min,
               (julianday(le.effective_eta_ts) - julianday(s.original_eta_ts)) * 1440 AS slip_raw
        FROM shipments s
        JOIN v_latest_eta le ON le.shipment_id = s.shipment_id
        JOIN facilities f ON f.facility_id = s.destination_facility_id
        WHERE s.current_status NOT IN ('COMPLETED','CANCELLED')
        ORDER BY s.shipment_id""",
    # Trucks inside the gate and not docked: queue state, booked dock, and a blocking outage on
    # the booked slot (SHP1005: D3 BREAKDOWN, DEVT001). Usability comes from metrics.yard_waiting.
    "yard_context": f"""
        SELECT c.shipment_id, c.facility_id, c.gate_in_ts, c.queue_state,
               a.appointment_id, sl.slot_start_ts, d.dock_code,
               (SELECT e.event_type FROM dock_status_events e
                 WHERE e.dock_id = sl.dock_id AND e.event_type IN {_BLOCKING}
                   AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
                   AND (e.event_end_ts IS NULL
                        OR julianday(e.event_end_ts) > julianday(sl.slot_start_ts))
                 ORDER BY e.event_start_ts LIMIT 1) AS outage,
               (SELECT e.dock_event_id FROM dock_status_events e
                 WHERE e.dock_id = sl.dock_id AND e.event_type IN {_BLOCKING}
                   AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
                   AND (e.event_end_ts IS NULL
                        OR julianday(e.event_end_ts) > julianday(sl.slot_start_ts))
                 ORDER BY e.event_start_ts LIMIT 1) AS outage_event_id
        FROM facility_checkins c
        LEFT JOIN appointments a ON a.shipment_id = c.shipment_id AND a.is_current = 1
             AND a.appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS')
        LEFT JOIN appointment_slots sl ON sl.slot_id = a.slot_id
        LEFT JOIN docks d ON d.dock_id = sl.dock_id
        WHERE c.gate_in_ts IS NOT NULL AND c.dock_in_ts IS NULL
        ORDER BY c.shipment_id""",
    # ACTIVE slot claims: bookings (incl. D11 overrun claims, seq > 0) and holds.
    "active_claims": """
        SELECT COUNT(*) AS active,
               COALESCE(SUM(claim_kind = 'BOOKING'), 0) AS bookings,
               COALESCE(SUM(claim_kind = 'HOLD'), 0) AS holds,
               COALESCE(SUM(claim_kind = 'BOOKING' AND seq > 0), 0) AS overrun
        FROM slot_claims WHERE claim_status = 'ACTIVE'""",
    # Hand-offs a person has not taken yet (decision 10).
    "open_handoffs": """
        SELECT handoff_id, shipment_id, reason_code, urgency, delivery_status, created_at
        FROM handoffs
        WHERE taken_at IS NULL AND COALESCE(facility_id, :facility_id) = :facility_id
        ORDER BY urgency = 'URGENT' DESC, created_at""",
    # Human review (D26): every hand-off with its outcome, minutes from hand-off to the first
    # take on /cases and to its resolution (raw; rounded in Python before any comparison).
    # D27: the agent's own take (actor 'setuhaul-agent' = domain/review.AGENT_ACTOR) is never a
    # person's pickup; cases it closed are split off in Python by resolved_by.
    "review_cases": """
        SELECT h.handoff_id, h.urgency, r.outcome, r.resolved_by,
               (SELECT (MIN(julianday(a.created_at)) - julianday(h.created_at)) * 1440
                  FROM case_actions a
                 WHERE a.handoff_id = h.handoff_id AND a.action = 'TAKE'
                   AND a.actor <> 'setuhaul-agent') AS pickup_raw,
               (julianday(r.resolved_at) - julianday(h.created_at)) * 1440 AS resolve_raw
        FROM handoffs h
        LEFT JOIN case_resolutions r ON r.handoff_id = h.handoff_id
        ORDER BY h.created_at""",
    # A retry that made a second booking would show as one hold whose claims point at two
    # appointments (confirm turns HOLD claims into BOOKING claims and keeps hold_id).
    "retries_second_booking": """
        SELECT (SELECT COUNT(*) FROM holds WHERE hold_status = 'CONFIRMED') AS confirmed_holds,
               (SELECT COUNT(*) FROM (SELECT hold_id FROM slot_claims
                                      WHERE hold_id IS NOT NULL AND appointment_id IS NOT NULL
                                      GROUP BY hold_id
                                      HAVING COUNT(DISTINCT appointment_id) > 1))
                 AS holds_with_two_bookings""",
    "hold_outcomes": """
        SELECT hold_status AS status, COUNT(*) AS n FROM holds
        GROUP BY hold_status ORDER BY n DESC, hold_status""",
    # Seed duplicates: a message resent under a new id (A20: MSG015 = MSG001) and an exception
    # marked DUPLICATE (EXC009 = EXC001, same dedupe_key). Service rows have ids 'CM-…'.
    "duplicate_messages": """
        SELECT m.chat_message_id AS id,
               (SELECT o.chat_message_id FROM chat_messages o
                 WHERE o.is_duplicate = 0 AND o.sender_type = m.sender_type
                   AND o.sender_reference = m.sender_reference
                   AND o.message_text = m.message_text
                   AND julianday(o.message_ts) <= julianday(m.message_ts)
                 ORDER BY o.message_ts LIMIT 1) AS of
        FROM chat_messages m
        WHERE m.is_duplicate = 1 AND m.chat_message_id NOT LIKE 'CM-%'
        ORDER BY m.message_ts, m.chat_message_id""",
    "duplicate_exceptions": """
        SELECT x.exception_id AS id,
               (SELECT o.exception_id FROM driver_exceptions o
                 WHERE o.dedupe_key = x.dedupe_key AND o.exception_status <> 'DUPLICATE'
                 ORDER BY o.reported_at LIMIT 1) AS of
        FROM driver_exceptions x
        WHERE x.exception_status = 'DUPLICATE'
        ORDER BY x.reported_at, x.exception_id""",
    # Driver resends the service itself caught (loop.py fingerprint, A20), stored is_duplicate = 1.
    "resends_caught_live": """
        SELECT COUNT(*) AS n FROM chat_messages
        WHERE is_duplicate = 1 AND sender_type = 'DRIVER' AND chat_message_id LIKE 'CM-%'""",
}

OVERVIEW_QUERIES = (
    "facility",
    "exceptions_today",
    "exception_status",
    "inbound_slip",
    "yard_context",
    "active_claims",
    "open_handoffs",
    "review_cases",
)
INTEGRITY_QUERIES = (
    "active_claims",
    "retries_second_booking",
    "hold_outcomes",
    "duplicate_messages",
    "duplicate_exceptions",
    "resends_caught_live",
)

# The seven invariants checked after every race run (tests/concurrency/conftest.py) and, live,
# by evaluation/metrics.py allocation_integrity (six) plus capacity.integrity_violations (the 7th).
INVARIANTS: tuple[tuple[str, str], ...] = (
    ("at most one ACTIVE claim per slot", "slots_with_two_active_claims"),
    (
        "every ACTIVE booking claim has a live appointment",
        "booking_claims_without_live_appointment",
    ),
    ("every live appointment claims its slot", "live_appointments_without_claim"),
    ("at most one live appointment per slot (seed index)", "slots_with_two_live_appointments"),
    (
        "at most one current live appointment per shipment (seed index)",
        "shipments_with_two_current_appointments",
    ),
    ("at most one ACTIVE hold per shipment", "shipments_with_two_active_holds"),
    ("no ACTIVE hold claim under a non-ACTIVE hold", "capacity:ACTIVE hold claim whose hold"),
)

RACE_TITLES = {
    "one_slot_50_drivers": "50 trucks book one slot at once",
    "one_slot_10_drivers": "10 trucks book one slot at once",
    "multi_slot_vs_single_slots": "75-min truck (2 slots) vs two 45-min trucks",
    "expiry_during_confirm": "Confirm 1 s before the hold expires",
    "retries_and_duplicates": "Same request sent 21 times",
}
RACE_ORDER = tuple(RACE_TITLES)
OUTCOME_LABELS = {
    "confirm:CONFIRMED": "booked",
    "hold:TAKEN_BY_OTHER": 'told "taken"',
    "multi_won": "long truck won both slots",
    "singles_won": "short trucks won",
    "A:CONFIRMED/B:TAKEN_BY_OTHER": "A booked, B told taken",
    "A:EXPIRED/B:HELD": "A expired, B held",
    "bookings_created:1": "runs with exactly 1 booking",
    "holds_created:1": "runs with exactly 1 hold",
}


class UnknownFacility(KeyError):
    """The facility_id is not in `facilities` (the route answers 404)."""


# --------------------------------------------------------------------------- minutes


def round_minutes(raw: float | None) -> int | None:
    """Minutes from julianday() arithmetic, rounded half away from zero (as SQLite ROUND does).
    julianday() keeps ~1e-8 of float noise: SHP1017's exact 30-min slip is 30.000000223517."""
    if raw is None:
        return None
    return int(math.copysign(math.floor(abs(raw) + 0.5), raw))


def past_grace(slip_raw: float, grace_min: int) -> bool:
    """Late beyond the facility's check-in grace, compared on whole minutes."""
    minutes = round_minutes(slip_raw)
    return minutes is not None and minutes > grace_min


# --------------------------------------------------------------------------- helpers


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _rows(conn: sqlite3.Connection, name: str, **params: Any) -> list[dict[str, Any]]:
    cur = conn.execute(QUERIES[name], params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _one(conn: sqlite3.Connection, name: str, **params: Any) -> dict[str, Any]:
    rows = _rows(conn, name, **params)
    return rows[0] if rows else {}


def _hhmm(iso: str | None) -> str | None:
    return iso[11:16] if iso else None


def _live(label: str, value: Any, source: str, scope: str, **extra: Any) -> dict[str, Any]:
    return {
        "label": label,
        "value": value,
        "kind": "live",
        "label_kind": LIVE_CAPTION,
        "source": source,
        "scope": scope,
        **extra,
    }


def _recorded(
    label: str, value: Any, source: str, generated_at: str | None, **extra: Any
) -> dict[str, Any]:
    when = f" · {generated_at}" if generated_at else ""
    return {
        "label": label,
        "value": value,
        "kind": "recorded",
        "label_kind": f"{RECORDED_CAPTION} · {source}{when}",
        "source": source,
        "scope": ALL,
        **extra,
    }


def _facility(conn: sqlite3.Connection, facility_id: str) -> dict[str, Any]:
    row = _one(conn, "facility", facility_id=facility_id)
    if not row:
        raise UnknownFacility(facility_id)
    return row


def _close_of_day(now: datetime, close_time: str) -> datetime:
    hh, mm = (int(x) for x in close_time.split(":")[:2])
    return max(now, now.replace(hour=hh, minute=mm, second=0, microsecond=0))


def _queries(names: tuple[str, ...]) -> dict[str, str]:
    return {n: " ".join(QUERIES[n].split()) for n in names}


def _recorded_files(results_dir: Path) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    return _read_json(results_dir / INTEGRITY_FILE), _read_json(results_dir / METRICS_FILE)


def _recorded_meta(integ: dict[str, Any] | None, scen: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "integrity": {
            "available": integ is not None,
            "source": f"eval/results/{INTEGRITY_FILE}",
            "command": "make integrity",
            "generated_at": (integ or {}).get("generated_at"),
            "label": RECORDED_CAPTION,
        },
        "metrics": {
            "available": scen is not None,
            "source": f"eval/results/{METRICS_FILE}",
            "command": "make scenarios",
            "generated_at": (scen or {}).get("generated_at"),
            "label": RECORDED_CAPTION,
        },
    }


def _double_bookings(conn: sqlite3.Connection, claims: dict[str, Any]) -> dict[str, Any]:
    alloc = metrics.allocation_integrity(conn)
    return _live(
        "Double bookings",
        alloc["slots_with_two_active_claims"],
        "evaluation/metrics.py allocation_integrity · slots_with_two_active_claims",
        ALL,
        active_claims=claims["active"],
        definition="Slots with more than one ACTIVE claim. The unique index "
        "ux_active_claim_per_slot makes this impossible; the count proves it.",
    )


def _double_bookings_recorded(integ: dict[str, Any] | None) -> dict[str, Any]:
    src = f"eval/results/{INTEGRITY_FILE}"
    return _recorded(
        "Slots promised twice in race runs",
        integ.get("total_conflicts") if integ else None,
        src,
        (integ or {}).get("generated_at"),
        denominator=integ.get("total_runs") if integ else None,
        definition="total_conflicts over total_runs: concurrent races on one slot, the seven "
        "invariants checked after every run (make integrity).",
    )


# --------------------------------------------------------------------------- Overview


def overview(
    conn: sqlite3.Connection,
    now: datetime,
    settings: Settings,
    results_dir: Path | None = None,
    facility_id: str = DEFAULT_FACILITY,
) -> dict[str, Any]:
    """Are late trucks getting a safe new slot without extra staff, and is anything stuck now?
    Raises UnknownFacility for an unknown facility_id."""
    now = now.replace(microsecond=0)
    fac = _facility(conn, facility_id)
    integ, scen = _recorded_files(results_dir or RESULTS_DIR)
    day_start = now.replace(hour=0, minute=0, second=0)
    day = {
        "day_start": day_start.isoformat(),
        "day_end": (day_start + timedelta(days=1)).isoformat(),
    }

    claims = _one(conn, "active_claims")

    # Exceptions reported today, duplicates caught.
    exc = _one(conn, "exceptions_today", **day)
    status = _rows(conn, "exception_status", **day)

    # Live inbound trucks running late; minutes rounded before any comparison.
    slips = []
    for r in _rows(conn, "inbound_slip"):
        slips.append({**r, "slip_min": round_minutes(r["slip_raw"])})
    late = [s for s in slips if s["slip_min"] > 0]
    beyond = sorted(
        (s for s in late if past_grace(s["slip_raw"], s["checkin_grace_min"])),
        key=lambda s: (-s["slip_min"], s["shipment_id"]),
    )
    avg_slip = round_minutes(sum(s["slip_min"] for s in late) / len(late)) if late else None

    # Trucks inside the gate whose booking can no longer be met (metrics.yard_waiting rule).
    yard = metrics.yard_waiting(conn, now, settings.gate_to_dock_min)
    ctx = {r["shipment_id"]: r for r in _rows(conn, "yard_context")}
    here = [
        t
        for t in yard["per_truck"]
        if ctx.get(t["shipment_id"], {}).get("facility_id") == facility_id
    ]
    stuck = sorted(
        (t for t in here if not t["booking_usable"]),
        key=lambda t: (-t["waited_so_far_min"], t["shipment_id"]),
    )
    attention: list[dict[str, Any]] = []
    for t in stuck:
        c = ctx[t["shipment_id"]]
        attention.append(
            {
                "kind": "yard",
                "shipment_id": t["shipment_id"],
                "appointment_id": t["appointment_id"],
                "waited_min": t["waited_so_far_min"],
                "gate_in": _hhmm(t["gate_in"]),
                "booked_start": _hhmm(t["booked_start"]),
                "dock_code": c["dock_code"],
                "queue_state": c["queue_state"],
                "outage": c["outage"],
                "outage_event_id": c["outage_event_id"],
                "source": "evaluation/metrics.py yard_waiting · analytics.yard_context",
            }
        )
    handoffs = _rows(conn, "open_handoffs", facility_id=facility_id)
    for h in handoffs:
        attention.append({"kind": "handoff", **h, "source": "analytics.open_handoffs"})

    # Human review on /cases (D26): open and resolved cases, minutes to pick up and to resolve.
    review = _rows(conn, "review_cases")
    # D27: cases the agent closed itself (the driver sent new details) are not human reviews.
    agent_closed = [c for c in review if c["resolved_by"] == review_domain.AGENT_ACTOR]
    review = [c for c in review if c["resolved_by"] != review_domain.AGENT_ACTOR]
    resolved = [c for c in review if c["outcome"] is not None]
    pickups = [round_minutes(c["pickup_raw"]) for c in review if c["pickup_raw"] is not None]
    resolves = [round_minutes(c["resolve_raw"]) for c in resolved]
    outcomes = Counter(c["outcome"] for c in resolved)

    # Rest-of-day capacity: usable slots from now to closing (metrics.slot_utilisation).
    until = _close_of_day(now, fac["close_time"])
    util = metrics.slot_utilisation(conn, facility_id, now, until)

    # Settled without a person: live threads, and the recorded scenario run.
    conv = metrics.conversations(conn)
    totals = (scen or {}).get("totals") or {}
    scen_src = f"eval/results/{METRICS_FILE}"

    m: dict[str, dict[str, Any]] = {
        "double_bookings_live": _double_bookings(conn, claims),
        "double_bookings_recorded": _double_bookings_recorded(integ),
        "exceptions_today": _live(
            "Driver exceptions today",
            exc["exceptions"],
            "analytics.exceptions_today",
            ALL,
            duplicates_caught=exc["duplicates"],
            definition="driver_exceptions reported on the clock's day; rows marked DUPLICATE "
            "(EXC009 = EXC001) are counted as caught, not as exceptions.",
        ),
        "running_late": _live(
            "Live trucks running late",
            len(late),
            "analytics.inbound_slip · round_minutes",
            ALL,
            denominator=len(slips),
            avg_slip_min=avg_slip,
            past_grace=len(beyond),
            past_grace_ids=[s["shipment_id"] for s in beyond],
            definition="Inbound trucks not completed or cancelled whose effective ETA "
            "(v_latest_eta) is after the original ETA, in whole minutes. Past grace: later than "
            "the facility's checkin_grace_min.",
        ),
        "stuck_in_yard": _live(
            "Trucks stuck in the yard",
            len(stuck),
            "evaluation/metrics.py yard_waiting",
            facility_id,
            denominator=len(here),
            longest_min=max((t["waited_so_far_min"] for t in stuck), default=None),
            definition="Trucks inside the gate, not docked, whose booked slot started before they "
            "could reach the dock (gate-to-dock "
            f"{settings.gate_to_dock_min} min, 30-min grace): no usable booking.",
        ),
        "free_usable_slots": _live(
            "Free usable slots left today",
            util["usable_slots"] - util["booked"],
            "evaluation/metrics.py slot_utilisation",
            facility_id,
            denominator=util["usable_slots"],
            booked=util["booked"],
            utilisation=util["utilisation"],
            window=util["window"],
            definition="Slots from now to closing that are OPEN, not under a blocking outage and "
            "not started; booked = carries an ACTIVE booking claim.",
        ),
        "settled_without_person_live": _live(
            "Settled without a person",
            conv["resolved_without_takeover"],
            "evaluation/metrics.py conversations · thread_state",
            ALL,
            denominator=conv["usable_outcomes"],
            threads=conv["threads"],
            definition="Service threads that reached a usable outcome (confirmed, options shown, "
            "closed) without going to a person, of all usable outcomes.",
        ),
        "settled_without_person_recorded": _recorded(
            "Settled without a person (scripted scenarios)",
            totals.get("resolved_without_takeover") if scen else None,
            scen_src,
            (scen or {}).get("generated_at"),
            denominator=totals.get("threads_with_usable_outcome") if scen else None,
            threads=totals.get("threads") if scen else None,
            definition="totals.resolved_without_takeover of threads_with_usable_outcome in the "
            "offline replay of the scripted ladder scenarios (make scenarios).",
        ),
        "open_handoffs": _live(
            "Open hand-offs",
            len(handoffs),
            "analytics.open_handoffs",
            facility_id,
            definition="Hand-off records no person has taken yet (taken_at is empty).",
        ),
        "review_open": _live(
            "Cases waiting for a person (human review)",
            len(review) - len(resolved),
            "analytics.review_cases",
            ALL,
            denominator=len(review),
            urgent=sum(c["urgency"] == "URGENT" and c["outcome"] is None for c in review),
            definition="Hand-offs not resolved on /cases yet (taken or not), of all hand-offs.",
        ),
        "review_resolved": _live(
            "Cases resolved by a person",
            len(resolved),
            "analytics.review_cases",
            ALL,
            denominator=len(review),
            definition="Hand-offs a reviewer resolved on /cases with an outcome (case_resolutions)",
        ),
        "review_agent_closed": _live(
            "Cases the agent took back",
            len(agent_closed),
            "analytics.review_cases",
            ALL,
            definition="Untaken hand-offs the agent closed itself because the driver sent new "
            "details (D27: resolved_by setuhaul-agent). Not counted as human reviews.",
        ),
        "review_pickup_min": _live(
            "Median minutes to pick up",
            review_domain.median_minutes(pickups),
            "analytics.review_cases · domain/review.median_minutes",
            ALL,
            cases=len(pickups),
            definition="From the hand-off to the first Take on /cases (case_actions TAKE), median "
            "over the cases taken, in whole minutes.",
        ),
        "review_resolve_min": _live(
            "Median minutes to resolve",
            review_domain.median_minutes(resolves),
            "analytics.review_cases · domain/review.median_minutes",
            ALL,
            cases=len(resolves),
            definition="From the hand-off to its resolution on /cases, median over resolved cases.",
        ),
    }
    return {
        "screen": "overview",
        "as_of": now.isoformat(),
        "facility_id": facility_id,
        "facility_name": fac["facility_name"],
        "metrics": m,
        "series": {
            "review_outcomes": [
                {"outcome": k, "n": n} for k, n in sorted(outcomes.items(), key=lambda kv: -kv[1])
            ],
            "exception_status": [{"status": r["status"], "n": r["n"]} for r in status],
            "attention": attention,
            "late_trucks": [
                {
                    "shipment_id": s["shipment_id"],
                    "slip_min": s["slip_min"],
                    "past_grace": past_grace(s["slip_raw"], s["checkin_grace_min"]),
                }
                for s in sorted(late, key=lambda s: (-s["slip_min"], s["shipment_id"]))
            ],
        },
        "recorded": _recorded_meta(integ, scen),
        "queries": _queries(OVERVIEW_QUERIES),
    }


# --------------------------------------------------------------------------- Integrity


def _invariants_live(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    alloc = metrics.allocation_integrity(conn)
    violations = capacity.integrity_violations(conn)
    by_label = Counter(v.split(":", 1)[0] for v in violations)
    out = []
    for name, key in INVARIANTS:
        if key.startswith("capacity:"):
            prefix = key.removeprefix("capacity:")
            n = sum(c for label, c in by_label.items() if label.startswith(prefix))
            source = "capacity.py integrity_violations"
        else:
            n = alloc[key]
            source = f"evaluation/metrics.py allocation_integrity · {key}"
        out.append({"name": name, "violations": n, "holds": n == 0, "source": source})
    return out


def _races(integ: dict[str, Any] | None) -> list[dict[str, Any]]:
    races = (integ or {}).get("races") or {}
    names = [n for n in RACE_ORDER if n in races] + sorted(set(races) - set(RACE_ORDER))
    out = []
    for name in names:
        r = races[name]
        outcomes = dict(r.get("outcomes") or {})
        out.append(
            {
                "name": name,
                "title": RACE_TITLES.get(name, name),
                "note": r.get("note"),
                "threads": r.get("threads"),
                "runs": r.get("runs"),
                "conflicts": r.get("conflicts"),
                "outcomes": outcomes,
                "segments": [
                    {"key": k, "label": OUTCOME_LABELS.get(k, k), "n": n}
                    for k, n in outcomes.items()
                ],
                "source": f"eval/results/{INTEGRITY_FILE} races.{name}",
            }
        )
    return out


def integrity(
    conn: sqlite3.Connection,
    now: datetime,
    settings: Settings,
    results_dir: Path | None = None,
) -> dict[str, Any]:
    """Can we trust it never promises one slot twice, even under races and retries?"""
    now = now.replace(microsecond=0)
    integ, scen = _recorded_files(results_dir or RESULTS_DIR)
    src = f"eval/results/{INTEGRITY_FILE}"
    generated = (integ or {}).get("generated_at")

    claims = _one(conn, "active_claims")
    invariants = _invariants_live(conn)
    races = _races(integ)
    retry_race = next((r for r in races if r["name"] == "retries_and_duplicates"), None)
    retry_live = _one(conn, "retries_second_booking")
    ours = metrics.booking_rule_breaks(conn, settings)
    prev = metrics.booking_rule_breaks(conn, settings, seed=True)
    dups = [{**r, "kind": "message"} for r in _rows(conn, "duplicate_messages")] + [
        {**r, "kind": "exception"} for r in _rows(conn, "duplicate_exceptions")
    ]

    recorded_inv = (integ or {}).get("invariants") or []
    retry_value = None
    if retry_race is not None:
        clean = retry_race["outcomes"].get("bookings_created:1", 0)
        retry_value = retry_race["runs"] - clean

    m: dict[str, dict[str, Any]] = {
        "double_bookings_recorded": _double_bookings_recorded(integ),
        "double_bookings_live": _double_bookings(conn, claims),
        "invariants_recorded": _recorded(
            "Booking rules that must always hold (race runs)",
            (len(recorded_inv) if integ.get("total_conflicts") == 0 else None) if integ else None,
            src,
            generated,
            denominator=len(recorded_inv) if integ else None,
            definition="Invariants checked after every race run; a run with any violation "
            "counts as a conflict, and there were none.",
        ),
        "invariants_live": _live(
            "Booking rules holding on the live database",
            sum(i["holds"] for i in invariants),
            "evaluation/metrics.py allocation_integrity + capacity.py integrity_violations",
            ALL,
            denominator=len(invariants),
            definition="The same seven invariants, re-run now on the working database.",
        ),
        "retries_second_booking_recorded": _recorded(
            "Retries that made a second booking (race runs)",
            retry_value,
            src,
            generated,
            denominator=retry_race["runs"] if retry_race else None,
            requests_per_run=retry_race["threads"] if retry_race else None,
            definition="retries_and_duplicates: 20 x the same hold key plus 1 resend with a new "
            "key, then 20 x the same confirm key; runs that did not end with exactly 1 booking.",
        ),
        "retries_second_booking_live": _live(
            "Retries that made a second booking",
            retry_live["holds_with_two_bookings"],
            "analytics.retries_second_booking",
            ALL,
            denominator=retry_live["confirmed_holds"],
            definition="Holds whose claims point at more than one appointment, of all confirmed "
            "holds. Idempotency keys make a retried confirm return the stored result.",
        ),
        "previous_assistant_rule_breaks": _live(
            "Previous assistant's bookings that broke a rule",
            prev["rule_breaks"],
            "evaluation/metrics.py booking_rule_breaks(seed=True)",
            ALL,
            denominator=prev["chat_bookings"],
            details=prev["details"],
            definition="Seed DRIVER_CHAT bookings re-checked against every hard rule by code's "
            "feasibility (dock type, reefer, weight, outages, hours, overrun).",
        ),
        "our_rule_breaks": _live(
            "Our bookings that broke a rule",
            ours["rule_breaks"],
            "evaluation/metrics.py booking_rule_breaks",
            ALL,
            denominator=ours["chat_bookings"],
            details=ours["details"],
            definition="Every booking this service confirmed, re-checked after the fact at the "
            "arrival it was planned on, and its claims compared with the slots the unload needs.",
        ),
        "active_claims": _live(
            "Active slot claims",
            claims["active"],
            "analytics.active_claims",
            ALL,
            bookings=claims["bookings"],
            holds=claims["holds"],
            overrun=claims["overrun"],
            definition="ACTIVE rows in slot_claims: bookings (incl. overrun claims into the next "
            "slot, D11) and holds.",
        ),
        "resends_caught_live": _live(
            "Driver resends caught by the service",
            _one(conn, "resends_caught_live")["n"],
            "analytics.resends_caught_live",
            ALL,
            definition="Driver messages the service matched to an earlier one by fingerprint "
            "(A20) and answered with the stored reply instead of acting twice.",
        ),
    }
    return {
        "screen": "integrity",
        "as_of": now.isoformat(),
        "metrics": m,
        "series": {
            "races": races,
            "invariants_live": invariants,
            "invariants_recorded": list(recorded_inv),
            "duplicates_seed": dups,
            "hold_outcomes": _rows(conn, "hold_outcomes"),
        },
        "recorded": _recorded_meta(integ, scen),
        "queries": _queries(INTEGRITY_QUERIES),
    }
