"""Helpers for the integrity proof races (imported by tests/concurrency/*)."""

from __future__ import annotations

import os
import threading
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from setuhaul import repo
from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import SlotOption
from setuhaul.db import connect
from setuhaul.domain.eta import estimate_eta
from setuhaul.domain.feasibility import evaluate_options

RUNS = int(os.environ.get("SETUHAUL_INTEGRITY_RUNS", "10"))
WRITE = os.environ.get("SETUHAUL_WRITE_INTEGRITY") == "1"
RESULTS = Path(__file__).resolve().parents[2] / "eval" / "results" / "integrity.json"
S = Settings.from_env({})


class Report:
    def __init__(self) -> None:
        self.races: dict[str, dict[str, Any]] = {}

    def record(
        self,
        race: str,
        *,
        threads: int,
        outcomes: Counter,
        conflicts: int,
        seconds: float,
        note: str,
    ) -> None:
        r = self.races.setdefault(
            race,
            {
                "note": note,
                "threads": threads,
                "runs": 0,
                "conflicts": 0,
                "outcomes": Counter(),
                "seconds": 0.0,
            },
        )
        r["runs"] += 1
        r["conflicts"] += conflicts
        r["outcomes"].update(outcomes)
        r["seconds"] += seconds


def option_for(path: Path, shipment_id: str, slot_id: str) -> SlotOption:
    """The option as search would show it at the snapshot time."""
    conn = connect(path)
    try:
        ctx = repo.load_shipment_context(conn, shipment_id)
        eta = estimate_eta(ctx, None, repo.latest_eta_update(conn, shipment_id), SNAPSHOT_TS, S)
        snap = repo.load_facility_snapshot(conn, ctx.facility_id, SNAPSHOT_TS)
        return next(
            o for o in evaluate_options(ctx, eta, snap, SNAPSHOT_TS, S) if o.slot_ids[0] == slot_id
        )
    finally:
        conn.close()


def race(path: Path, jobs: list[Callable[[Any], Any]]) -> list[Any]:
    """Run each job in its own thread with its own connection, released together by a barrier.
    Returns each job's result (or the exception it raised) in job order."""
    barrier = threading.Barrier(len(jobs))
    results: list[Any] = [None] * len(jobs)

    def worker(i: int, job: Callable[[Any], Any]) -> None:
        conn = connect(path)
        try:
            barrier.wait()
            results[i] = job(conn)
        except BaseException as e:  # surfaced to the test, never swallowed
            results[i] = e
        finally:
            conn.close()

    threads = [threading.Thread(target=worker, args=(i, j)) for i, j in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for r in results:
        if isinstance(r, BaseException):
            raise r
    return results


def timed() -> Callable[[], float]:
    start = time.perf_counter()
    return lambda: time.perf_counter() - start
