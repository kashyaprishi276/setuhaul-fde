"""Read-only views for the UI (decision D17, docs/ui/handoff.md §3): the X-Ray lens, a web
thread's state and the integrity report.

Display only. `feasibility()` builds its inputs exactly the way tools.search_options does and calls
feasibility.evaluate_options; it never re-implements a rule and never writes: no hold, no claim, no
idempotency row, no message row. Verdicts and reasons are the enum values code returned.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from setuhaul import repo
from setuhaul.agent import extraction
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import (
    Confidence,
    DriverFacts,
    EtaEstimate,
    EtaSource,
    FacilitySnapshot,
    ShipmentContext,
    SlotOption,
    Verdict,
)
from setuhaul.domain import eta, feasibility

RESULTS_DIR = REPO_ROOT / "eval" / "results"
INTEGRITY_FILE = "integrity.json"
WHATIF_STEP_MIN = 5  # the what-if slider and the counterfactual search step
WHATIF_LABEL = "WHAT-IF · NOTHING BOOKED"
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def web_thread_id(sid: str | None, driver_id: str) -> str | None:
    """Web thread ids are WEB-{sid[:8]}-{driver} (web/app.py). None without a session."""
    return f"WEB-{sid[:8]}-{driver_id}" if sid else None


def _thread_row(conn: sqlite3.Connection, thread_id: str | None) -> sqlite3.Row | None:
    if thread_id is None:
        return None
    return conn.execute("SELECT * FROM thread_state WHERE thread_id = ?", (thread_id,)).fetchone()


def lens(
    conn: sqlite3.Connection,
    shipment_id: str,
    now: datetime,
    settings: Settings,
    sid: str | None,
    eta_hhmm: str | None = None,
) -> dict[str, Any]:
    """Code's verdict on every candidate start slot at the shipment's facility, for the ETA code
    would use right now. Raises KeyError for an unknown shipment.

    `eta_hhmm` (local "HH:MM" on now's day, round 3 WP4) is a what-if gate time. It replaces only
    the ETA; everything else is unchanged. The result then adds `what_if`, `earliest` (code's
    counterfactual) and each slot's `latest_gate`. Raises ValueError for a malformed time.
    Without it the output is exactly the D17 lens."""
    what_if_at = what_if_time(eta_hhmm, now) if eta_hhmm is not None else None
    sc = repo.load_shipment_context(conn, shipment_id)
    if sc is None:
        raise KeyError(shipment_id)

    # The caller's own web thread for this driver, only if it is about this shipment.
    th = thread_for(conn, web_thread_id(sid, sc.driver_id), sc.shipment_id)
    inp = evaluate_for(conn, sc, th, now, settings, what_if_at)
    snap, evaluated = inp.snap, inp.evaluated
    latest_finish, earliest_wanted = inp.latest_finish, inp.earliest_wanted

    offered: dict[str, int] = {}
    if th is not None:
        for i, o in enumerate(json.loads(th["options_json"] or "[]")):
            offered.setdefault(o["slot_ids"][0], i + 1)

    ends = {s.slot_id: s.end for s in snap.slots}
    codes = {d.dock_id: d.dock_code for d in snap.docks}
    slots: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    by_reason: Counter[str] = Counter()
    for o in evaluated:
        sid0 = o.slot_ids[0]
        end = ends[sid0]
        past = end <= now  # display category, same as the board's PAST
        if past:
            counts["past"] += 1
        elif o.verdict is Verdict.FEASIBLE:
            counts["feasible"] += 1
        elif o.verdict is Verdict.NEEDS_APPROVAL:
            counts["needs_approval"] += 1
        else:
            counts["refused"] += 1
        if not past:
            by_reason.update(r.value for r in o.reasons)
        slots.append(
            {
                "slot_id": sid0,
                "dock_id": o.dock_id,
                "dock_code": codes.get(o.dock_id, o.dock_code),
                "start": o.slot_start.isoformat(),
                "end": end.isoformat(),
                "verdict": o.verdict.value,
                "reasons": [r.value for r in o.reasons],
                "past": past,
                "slot_ids": list(o.slot_ids),
                "report_by": o.report_by.isoformat(),
                "unload_start": o.unload_start.isoformat(),
                "offered_rank": offered.get(sid0),
            }
        )

    body: dict[str, Any] = {
        "shipment_id": sc.shipment_id,
        "driver_id": sc.driver_id,
        "facility_id": sc.facility_id,
        "now": now.isoformat(),
        "eta_used": eta_used(inp),
        # The thread's own filters: search_options drops slots before earliest_wanted; it is a
        # driver preference, not a Reason, so the lens shows it separately.
        "filters": {
            "earliest_wanted": earliest_wanted.isoformat() if earliest_wanted else None,
            "latest_finish": latest_finish.isoformat() if latest_finish else None,
        },
        "thread": {"thread_id": th["thread_id"], "state": th["state"]} if th is not None else None,
        "slots": slots,
        "counts": {
            "checked": len(slots),
            "feasible": counts["feasible"],
            "needs_approval": counts["needs_approval"],
            "refused": counts["refused"],
            "past": counts["past"],
            "by_reason": dict(sorted(by_reason.items(), key=lambda kv: (-kv[1], kv[0]))),
        },
    }
    if what_if_at is None:
        return body

    latest = latest_gates(sc, snap, now, settings, latest_finish)
    for s in slots:
        gate = latest.get(s["slot_id"])
        s["latest_gate"] = f"{gate:%H:%M}" if gate else None
    body["what_if"] = what_if_info(inp, now, settings)
    body["earliest"] = _earliest(slots, what_if_at, now, settings, snap)
    return body


# --------------------------------------------------------------------------- shared inputs


@dataclass(frozen=True)
class LensInputs:
    """What the lens (and the /cases view, D26) evaluates: the inputs tools.search_options
    builds, plus the evaluated options. Built once by `evaluate_for`."""

    sc: ShipmentContext
    est: EtaEstimate
    snap: FacilitySnapshot
    facts: DriverFacts | None
    latest_finish: datetime | None
    earliest_wanted: datetime | None
    what_if_at: datetime | None
    evaluated: list[SlotOption]


def thread_for(
    conn: sqlite3.Connection, thread_id: str | None, shipment_id: str
) -> sqlite3.Row | None:
    """thread_state of `thread_id`, only if that thread is about `shipment_id`."""
    th = _thread_row(conn, thread_id)
    return th if th is not None and th["shipment_id"] == shipment_id else None


def evaluate_for(
    conn: sqlite3.Connection,
    sc: ShipmentContext,
    th: sqlite3.Row | None,
    now: datetime,
    settings: Settings,
    what_if_at: datetime | None = None,
) -> LensInputs:
    """Same inputs as tools.search_options + the loop's SearchInput: the thread's facts (if any),
    the ETA code would use now (or the what-if gate time), the facility snapshot. Read-only."""
    extra = json.loads(th["facts_json"] or "{}") if th is not None else {}
    facts = DriverFacts.model_validate(extra["facts"]) if extra.get("facts") else None
    update = repo.latest_eta_update(conn, sc.shipment_id)
    est = eta.estimate_eta(sc, facts, update, now, settings)
    if what_if_at is not None:
        est = _fixed_eta(sc.shipment_id, what_if_at, "what-if")
    latest_finish = extraction.to_local_datetime(facts.latest_finish, now) if facts else None
    earliest_wanted = extraction.to_local_datetime(facts.earliest_wanted, now) if facts else None
    snap = repo.load_facility_snapshot(conn, sc.facility_id, now)
    evaluated = feasibility.evaluate_options(
        sc, est, snap, now, settings, latest_finish=latest_finish
    )
    return LensInputs(
        sc=sc,
        est=est,
        snap=snap,
        facts=facts,
        latest_finish=latest_finish,
        earliest_wanted=earliest_wanted,
        what_if_at=what_if_at,
        evaluated=evaluated,
    )


def eta_used(inp: LensInputs) -> dict[str, Any]:
    """The ETA the verdicts were computed for, and where it came from."""
    est = inp.est
    if inp.what_if_at is not None:
        source, estimate_source = "what_if", "WHAT_IF"
    else:
        from_thread = inp.facts is not None and est.source is EtaSource.MESSAGE
        source, estimate_source = ("thread" if from_thread else "db"), est.source.value
    return {
        "time": est.latest.isoformat()[11:16],
        "earliest": est.earliest.isoformat(),
        "latest": est.latest.isoformat(),
        "source": source,
        "estimate_source": estimate_source,
        "basis": est.basis,
    }


def what_if_info(inp: LensInputs, now: datetime, settings: Settings) -> dict[str, Any]:
    """The what-if banner data for a typed gate time (only when `inp.what_if_at` is set)."""
    assert inp.what_if_at is not None
    return {
        "label": WHATIF_LABEL,
        "eta": f"{inp.what_if_at:%H:%M}",
        "step_min": WHATIF_STEP_MIN,
        "gate_to_dock_min": settings.gate_to_dock_min,
        "no_show_grace_min": inp.snap.no_show_grace_min,
        "range": [f"{_ceil_step(now):%H:%M}", inp.snap.close_time],
    }


# --------------------------------------------------------------------------- what-if (WP4)


def what_if_time(hhmm: str, now: datetime) -> datetime:
    """A what-if gate time: local 24h "HH:MM" on now's day (the demo day), no rollover."""
    m = _HHMM.match(hhmm or "")
    if m is None:
        raise ValueError(f"expected HH:MM, got {hhmm!r}")
    return now.replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)


def _fixed_eta(shipment_id: str, at: datetime, basis: str) -> EtaEstimate:
    # Like capacity._recheck: a known gate time, no buffer.
    return EtaEstimate(
        shipment_id=shipment_id,
        earliest=at,
        latest=at,
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis=basis,
    )


def _ceil_step(now: datetime) -> datetime:
    """now rounded up to the next WHATIF_STEP_MIN boundary (10:15:00 stays 10:15)."""
    base = now.replace(second=0, microsecond=0)
    if base < now:
        base += timedelta(minutes=1)
    return base + timedelta(minutes=-base.minute % WHATIF_STEP_MIN)


def latest_gates(
    sc: ShipmentContext,
    snap: FacilitySnapshot,
    now: datetime,
    settings: Settings,
    latest_finish: datetime | None = None,
) -> dict[str, datetime]:
    """For each start slot, the latest gate time (5-minute steps from now to close) at which
    feasibility.evaluate_options says FEASIBLE. Slots no arrival time fixes are absent. The
    domain decides every step; this only searches."""
    close = what_if_time(snap.close_time, now)
    out: dict[str, datetime] = {}
    t = _ceil_step(now)
    while t <= close:
        est = _fixed_eta(sc.shipment_id, t, "what-if search")
        for o in feasibility.evaluate_options(
            sc, est, snap, now, settings, latest_finish=latest_finish
        ):
            if o.verdict is Verdict.FEASIBLE:
                out[o.slot_ids[0]] = t
        t += timedelta(minutes=WHATIF_STEP_MIN)
    return out


def _brief(s: dict[str, Any]) -> dict[str, Any]:
    return {
        "slot_id": s["slot_id"],
        "dock_code": s["dock_code"],
        "start": s["start"][11:16],
        "latest_gate": s["latest_gate"],
    }


def _earliest(
    slots: list[dict[str, Any]],
    at: datetime,
    now: datetime,
    settings: Settings,
    snap: FacilitySnapshot,
) -> dict[str, Any]:
    """Code's counterfactual for a what-if gate time: the slot this arrival just missed that the
    smallest move earlier wins back, and the first slot that fits at this arrival."""
    e = f"{at:%H:%M}"
    live = [s for s in slots if not s["past"]]
    first = next((s for s in live if s["verdict"] == Verdict.FEASIBLE.value), None)
    missed = [
        s
        for s in live
        if s["verdict"] != Verdict.FEASIBLE.value
        and s["latest_gate"] is not None
        and s["latest_gate"] < e
    ]
    # The latest gate time just before this arrival; ties: earlier slot, then dock code.
    cf = None
    if missed:
        best = max(s["latest_gate"] for s in missed)
        cf = min(
            (s for s in missed if s["latest_gate"] == best),
            key=lambda s: (s["start"], s["dock_code"]),
        )

    first_fit = None
    if first is not None:
        first_fit = _brief(first) | {
            "report_by": first["report_by"][11:16],
            "unload_start": first["unload_start"][11:16],
        }
    counterfactual = _brief(cf) | {"reasons_at_eta": cf["reasons"]} if cf else None
    if counterfactual and first_fit:
        line = (
            f"{counterfactual['dock_code']} {counterfactual['start']} fits if the truck reaches "
            f"the gate by {counterfactual['latest_gate']}. At {e} the first slot that fits is "
            f"{first_fit['dock_code']} {first_fit['start']} (reach the gate by "
            f"{first_fit['report_by']})."
        )
    elif counterfactual:
        line = (
            f"{counterfactual['dock_code']} {counterfactual['start']} fits if the truck reaches "
            f"the gate by {counterfactual['latest_gate']}. At {e} nothing fits today."
        )
    elif first_fit:
        line = (
            f"{first_fit['dock_code']} {first_fit['start']} is the first slot that fits at {e}: "
            f"reach the gate by {first_fit['report_by']}. It still fits up to "
            f"{first_fit['latest_gate']}."
        )
    else:
        line = f"Nothing fits today at {e} or any earlier arrival: code escalates to a person."
    return {
        "eta": e,
        "first_fit": first_fit,
        "counterfactual": counterfactual,
        "line": line,
        "basis": (
            f"domain/feasibility.evaluate_options re-run every {WHATIF_STEP_MIN} min from "
            f"{_ceil_step(now):%H:%M} to {snap.close_time}; gate-to-dock "
            f"{settings.gate_to_dock_min} min (D5), no-show grace {snap.no_show_grace_min} min "
            "(RULE002)."
        ),
    }


def thread_view(conn: sqlite3.Connection, thread_id: str) -> dict[str, Any] | None:
    """thread_state for one thread, with its JSON columns parsed (handoff.md §3.3)."""
    r = _thread_row(conn, thread_id)
    if r is None:
        return None
    appointment_id = None
    if r["state"] == "CONFIRMED" and r["shipment_id"]:
        sc = repo.load_shipment_context(conn, r["shipment_id"])
        if sc is not None and sc.current_appointment is not None:
            appointment_id = sc.current_appointment.appointment_id
    from setuhaul.web.cases import coordinator_messages  # D26; imported here: cases uses us

    return {
        "thread_id": r["thread_id"],
        "state": r["state"],
        "shipment_id": r["shipment_id"],
        "language": r["language"],
        "options_json": json.loads(r["options_json"] or "[]"),
        "facts_json": json.loads(r["facts_json"] or "{}"),
        "appointment_id": appointment_id,
        # D26: what a coordinator wrote into this thread from /cases, oldest first
        "coordinator_messages": coordinator_messages(conn, r["thread_id"]),
    }


def _read_json(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def integrity(results_dir: Path | None = None) -> dict[str, Any] | None:
    """eval/results/integrity.json unchanged, plus where it came from. None when missing."""
    data = _read_json((results_dir or RESULTS_DIR) / INTEGRITY_FILE)
    if not isinstance(data, dict):
        return None
    return {**data, "source": f"eval/results/{INTEGRITY_FILE}", "command": "make integrity"}
