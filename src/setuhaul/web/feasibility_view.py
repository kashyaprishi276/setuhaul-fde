"""Read-only views for the UI (decision D17, docs/ui/handoff.md §3): the X-Ray lens, a web
thread's state, the integrity report and the recorded L4 replay.

Display only. `feasibility()` builds its inputs exactly the way tools.search_options does and calls
feasibility.evaluate_options; it never re-implements a rule and never writes: no hold, no claim, no
idempotency row, no message row. Verdicts and reasons are the enum values code returned.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from setuhaul import repo
from setuhaul.agent import extraction
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import DriverFacts, EtaSource, Verdict
from setuhaul.domain import eta, feasibility

RESULTS_DIR = REPO_ROOT / "eval" / "results"
INTEGRITY_FILE = "integrity.json"
DEMO_RUN2_FILE = "demo-run2/demo.json"
GOLD_FILE = REPO_ROOT / "eval" / "datasets" / "extraction_gold.json"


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
) -> dict[str, Any]:
    """Code's verdict on every candidate start slot at the shipment's facility, for the ETA code
    would use right now. Raises KeyError for an unknown shipment."""
    sc = repo.load_shipment_context(conn, shipment_id)
    if sc is None:
        raise KeyError(shipment_id)

    # The caller's own web thread for this driver, only if it is about this shipment.
    th = _thread_row(conn, web_thread_id(sid, sc.driver_id))
    if th is not None and th["shipment_id"] != sc.shipment_id:
        th = None
    extra = json.loads(th["facts_json"] or "{}") if th is not None else {}
    facts = DriverFacts.model_validate(extra["facts"]) if extra.get("facts") else None

    # Same inputs as tools.search_options + the loop's SearchInput.
    update = repo.latest_eta_update(conn, sc.shipment_id)
    est = eta.estimate_eta(sc, facts, update, now, settings)
    latest_finish = extraction.to_local_datetime(facts.latest_finish, now) if facts else None
    earliest_wanted = extraction.to_local_datetime(facts.earliest_wanted, now) if facts else None
    snap = repo.load_facility_snapshot(conn, sc.facility_id, now)
    evaluated = feasibility.evaluate_options(
        sc, est, snap, now, settings, latest_finish=latest_finish
    )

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

    from_thread = facts is not None and est.source is EtaSource.MESSAGE
    return {
        "shipment_id": sc.shipment_id,
        "driver_id": sc.driver_id,
        "facility_id": sc.facility_id,
        "now": now.isoformat(),
        "eta_used": {
            "time": est.latest.isoformat()[11:16],
            "earliest": est.earliest.isoformat(),
            "latest": est.latest.isoformat(),
            "source": "thread" if from_thread else "db",
            "estimate_source": est.source.value,
            "basis": est.basis,
        },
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
    return {
        "thread_id": r["thread_id"],
        "state": r["state"],
        "shipment_id": r["shipment_id"],
        "language": r["language"],
        "options_json": json.loads(r["options_json"] or "[]"),
        "facts_json": json.loads(r["facts_json"] or "{}"),
        "appointment_id": appointment_id,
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


def replay_l4(results_dir: Path | None = None) -> dict[str, Any] | None:
    """The recorded L4 race turns from demo run 2, as recorded (display only, never live)."""
    data = _read_json((results_dir or RESULTS_DIR) / DEMO_RUN2_FILE)
    if not isinstance(data, dict):
        return None
    l4 = next(
        (s for s in data.get("per_scenario", []) if str(s.get("id", "")).startswith("L4")), None
    )
    if l4 is None:
        return None
    keep = ("index", "thread", "driver", "text", "reply", "state", "extracted", "chosen")
    gold = _read_json(GOLD_FILE)
    items = gold.get("items") if isinstance(gold, dict) else None
    try_saying = None
    if isinstance(items, list):
        try_saying = next(
            (
                g["text"]
                for g in items
                if g.get("driver_id") == "DRV006" and g.get("language") == "hi"
            ),
            None,
        )
    return {
        "badge": "REPLAY · recorded run 2",
        "source": f"eval/results/{DEMO_RUN2_FILE}",
        "client": data.get("client"),
        "scenario": {k: l4.get(k) for k in ("id", "title", "seed_ids", "passed")},
        "turns": [{k: t.get(k) for k in keep} for t in l4.get("turns", [])],
        "try_saying": {"driver_id": "DRV006", "language": "hi", "text": try_saying},
    }
