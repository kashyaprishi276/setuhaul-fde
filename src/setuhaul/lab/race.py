"""Race helpers shared by the integrity proof (tests/concurrency) and the live lab (/lab).

Moved here from tests/concurrency/race_kit.py so the hosted "Break it yourself" lab fires drivers
exactly the way the recorded 335-race proof does: one thread and one connection per driver, all
released together by a barrier.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from setuhaul import repo
from setuhaul.config import Settings
from setuhaul.contracts import SlotOption
from setuhaul.db import connect
from setuhaul.domain.eta import estimate_eta
from setuhaul.domain.feasibility import evaluate_options


def options_for(
    path: Path, shipment_id: str, now: datetime, settings: Settings
) -> list[SlotOption]:
    """Every option search would show `shipment_id` at `now` (read-only)."""
    conn = connect(path)
    try:
        ctx = repo.load_shipment_context(conn, shipment_id)
        if ctx is None:
            raise KeyError(shipment_id)
        eta = estimate_eta(ctx, None, repo.latest_eta_update(conn, shipment_id), now, settings)
        snap = repo.load_facility_snapshot(conn, ctx.facility_id, now)
        return list(evaluate_options(ctx, eta, snap, now, settings))
    finally:
        conn.close()


def option_for(
    path: Path,
    shipment_id: str,
    slot_id: str,
    now: datetime,
    settings: Settings | None = None,
) -> SlotOption:
    """The option as search would show it at `now`. No default time: the hosted lab passes its
    clock's now (real time on the shifted copy, D23); the integrity proof passes SNAPSHOT_TS."""
    s = settings or Settings.from_env({})
    return next(o for o in options_for(path, shipment_id, now, s) if o.slot_ids[0] == slot_id)


def race(
    path: Path,
    jobs: list[Callable[[Any], Any]],
    *,
    timings: list[tuple[float, float]] | None = None,
    deadline_s: float | None = None,
) -> list[Any]:
    """Run each job in its own thread with its own connection, released together by a barrier.
    Returns each job's result in job order, or raises the first exception a job raised.

    `timings`, if given, is filled with (start, end) seconds per job, relative to the release.
    `deadline_s`, if given, interrupts every still-running statement that many seconds after the
    threads start (sqlite3 `interrupt()`), so a stuck race cannot hold its threads for long."""
    barrier = threading.Barrier(len(jobs))
    results: list[Any] = [None] * len(jobs)
    spans: list[tuple[float, float]] = [(0.0, 0.0)] * len(jobs)
    conns: list[sqlite3.Connection] = []
    conns_lock = threading.Lock()
    done = threading.Event()

    def worker(i: int, job: Callable[[Any], Any]) -> None:
        try:
            conn = connect(path)
        except BaseException as e:  # never leave the other drivers waiting at the barrier
            results[i] = e
            barrier.abort()
            return
        with conns_lock:
            conns.append(conn)
        try:
            barrier.wait()
            start = time.perf_counter()
            try:
                results[i] = job(conn)
            finally:
                spans[i] = (start, time.perf_counter())
        except BaseException as e:  # surfaced to the caller, never swallowed
            results[i] = e
        finally:
            with conns_lock:
                conns.remove(conn)
            conn.close()

    def watchdog(limit: float) -> None:
        while not done.wait(limit):
            with conns_lock:
                for c in conns:
                    c.interrupt()
            limit = 0.05  # keep interrupting until every thread has finished

    threads = [threading.Thread(target=worker, args=(i, j)) for i, j in enumerate(jobs)]
    for t in threads:
        t.start()
    if deadline_s is not None:
        threading.Thread(target=watchdog, args=(deadline_s,), daemon=True).start()
    for t in threads:
        t.join()
    done.set()
    if timings is not None:
        t0 = min(s for s, _ in spans)
        timings[:] = [(s - t0, e - t0) for s, e in spans]
    errors = [r for r in results if isinstance(r, BaseException)]
    if errors:  # the root cause first: a failed connect, not the BrokenBarrierError it caused
        raise next(
            (e for e in errors if not isinstance(e, threading.BrokenBarrierError)), errors[0]
        )
    return results


def timed() -> Callable[[], float]:
    start = time.perf_counter()
    return lambda: time.perf_counter() - start
