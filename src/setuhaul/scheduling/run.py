"""Load a facility's trucks from the DB, run both scheduling rules, write the comparison.

    python -m setuhaul.scheduling.run [--out eval/results/scheduling.json]   (make schedule)

Cases (docs/scheduler-spec.md): Jaipur at 10:15 with every live truck, the L7 subset (SHP1002
fixed, SHP1003, SHP1004, SHP1006) and the L4 subset (SHP1006, SHP1009, SHP1012, SHP1013,
SHP1014). Runs on a fresh working copy of the seed; nothing is written to the DB.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from setuhaul import repo
from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import REPO_ROOT, Settings
from setuhaul.contracts import DriverFacts, EtaEstimate, ShipmentContext, SlotOption
from setuhaul.db import working_connection
from setuhaul.domain import eta
from setuhaul.log import get_logger
from setuhaul.scheduling import (
    OBJECTIVE,
    RULES,
    W_CHANGED,
    W_MISSED,
    W_UNASSIGNED,
    W_WAITING,
    Plan,
    plan,
)

log = get_logger(__name__)

RESULTS_PATH = REPO_ROOT / "eval" / "results" / "scheduling.json"
JAIPUR = "FAC-JAI-01"
L7 = ("SHP1002", "SHP1003", "SHP1004", "SHP1006")
L4 = ("SHP1006", "SHP1009", "SHP1012", "SHP1013", "SHP1014")

CASES: tuple[tuple[str, str, tuple[str, ...] | None], ...] = (
    ("jaipur_all_live_10_15", "Jaipur at 10:15 (D0): every live truck", None),
    ("L7", "L7 subset: SHP1002 unloading (fixed), SHP1003, SHP1004, SHP1006", L7),
    ("L4", "L4 subset: five delayed trucks chase the noon slots", L4),
)


def load_trucks(
    conn: sqlite3.Connection,
    facility_id: str,
    now: datetime,
    settings: Settings,
    shipment_ids: tuple[str, ...] | None = None,
    facts: dict[str, DriverFacts] | None = None,
) -> list[tuple[ShipmentContext, EtaEstimate]]:
    """Live trucks for the facility (optionally a subset) with their ETA estimates. `facts`
    carries what a driver just said in chat, for the truck being escalated."""
    facts = facts or {}
    live = repo.live_shipments_for_facility(conn, facility_id)
    if shipment_ids is not None:
        live = [s for s in live if s.shipment_id in shipment_ids]
    return [
        (
            sc,
            eta.estimate_eta(
                sc,
                facts.get(sc.shipment_id),
                repo.latest_eta_update(conn, sc.shipment_id),
                now,
                settings,
            ),
        )
        for sc in live
    ]


def _hhmm(dt: datetime) -> str:
    return f"{dt:%H:%M}"


def _opt(o: SlotOption) -> str:
    return f"{o.dock_code} {_hhmm(o.slot_start)}"


def _rule_result(p: Plan) -> dict[str, Any]:
    jobs = {j.shipment_id: j for j in p.jobs}
    rows = []
    for o in p.proposal.assignments:
        j = jobs[o.shipment_id]
        rows.append(
            {
                "shipment_id": o.shipment_id,
                "dock": o.dock_code,
                "slot_start": _hhmm(o.slot_start),
                "slot_ids": list(o.slot_ids),
                "unload_start": _hhmm(o.unload_start),
                "unload_end": _hhmm(o.unload_end),
                "waited_min": int((o.unload_start - j.release).total_seconds() // 60),
                "missed": o.unload_start > j.due,
                "changed": j.promised_slot_id is not None and o.slot_ids[0] != j.promised_slot_id,
            }
        )
    return {
        "order": [j.shipment_id for j in p.jobs],
        "score": p.proposal.score,
        "assignments": rows,
        "unassigned": [
            {"shipment_id": sid, "needs_approval": [_opt(o) for o in p.needs_approval[sid]]}
            for sid in p.proposal.unassigned
        ],
    }


def run_case(
    conn: sqlite3.Connection,
    name: str,
    description: str,
    facility_id: str,
    now: datetime,
    settings: Settings,
    shipment_ids: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    trucks = load_trucks(conn, facility_id, now, settings, shipment_ids)
    snapshot = repo.load_facility_snapshot(conn, facility_id, now)
    plans = {rule: plan(snapshot, trucks, now, settings, rule) for rule in RULES}
    any_plan = plans["SCORED_DISPATCH"]
    fcfs = plans["FCFS"].proposal.score["total"]
    scored = any_plan.proposal.score["total"]
    winner = "tie" if fcfs == scored else ("SCORED_DISPATCH" if scored < fcfs else "FCFS")
    return {
        "name": name,
        "description": description,
        "facility_id": facility_id,
        "as_of": now.isoformat(),
        "trucks": sorted(sc.shipment_id for sc, _ in trucks),
        "fixed": list(any_plan.fixed),
        "jobs": [
            {
                "shipment_id": j.shipment_id,
                "release": _hhmm(j.release),
                "due": _hhmm(j.due),
                "processing_min": j.processing_min,
                "promised_slot": j.promised_slot_id,
                "compatible_docks": j.compatible_docks,
                "priority": j.ctx.priority_code,
                "eta_basis": j.eta.basis,
            }
            for j in sorted(any_plan.jobs, key=lambda j: j.shipment_id)
        ],
        "rules": {rule: _rule_result(p) for rule, p in plans.items()},
        "winner": winner,
        "fcfs_minus_scored_total": fcfs - scored,
    }


def build_report(
    conn: sqlite3.Connection, settings: Settings, now: datetime = SNAPSHOT_TS
) -> dict[str, Any]:
    return {
        "generated_by": "make schedule (setuhaul.scheduling.run)",
        "objective": OBJECTIVE,
        "weights": {
            "waiting_min": W_WAITING,
            "missed": W_MISSED,
            "changed": W_CHANGED,
            "unassigned": W_UNASSIGNED,
        },
        "settings": {
            "gate_to_dock_min": settings.gate_to_dock_min,
            "dock_turnover_min": settings.dock_turnover_min,
        },
        "cases": [
            run_case(conn, name, desc, JAIPUR, now, settings, ids) for name, desc, ids in CASES
        ],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--out", type=Path, default=RESULTS_PATH)
    args = ap.parse_args(argv)
    base = Settings.from_env()
    settings = replace(base, working_db=REPO_ROOT / "var" / "scheduling.sqlite")
    conn = working_connection(settings)
    try:
        report = build_report(conn, settings)
    finally:
        conn.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n")
    for case in report["cases"]:
        f = case["rules"]["FCFS"]["score"]["total"]
        s = case["rules"]["SCORED_DISPATCH"]["score"]["total"]
        sys.stderr.write(
            f"{case['name']}: FCFS {f:g} vs SCORED_DISPATCH {s:g} ({case['winner']})\n"
        )
    log.info("scheduling comparison written to %s", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
