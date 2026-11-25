""""Break it yourself" (round 3 WP3, features.md #1): fire N drivers at one free slot, live, on a
throwaway copy of the demo database, and report the 7 integrity invariants by name.

Safety (the lab runs on the live demo server):
- The demo DB is only ever *read*, once, through SQLite's backup API (`db.make_working_copy` opens
  it `mode=ro`). Every write in this module goes to the copy in a fresh temp directory, which is
  deleted in a `finally` whatever happens.
- `LabRunner` allows one run at a time (a second caller gets `LabBusy`, HTTP 409), caps drivers at
  `settings.lab_max_drivers` (never above 50), and bounds each run by `settings.lab_timeout_seconds`.
- Code decides capacity: the guarded modes call `capacity.hold_option` and `capacity.confirm_hold`,
  the same functions the agent's tools call. No LLM anywhere.

Modes:
- "race": N look-alike trucks (copies of SHP1012, like the integrity proof's template DB) all take
  the same shown option at the same instant. Expected: 1 booked, N-1 refused TAKEN_BY_OTHER.
- "duplicates": one driver's hold request sent N times at once with one idempotency key plus one
  resend under a new key (A20), then the confirm N times with one key. Expected: 1 hold, 1 booking.
- "unguarded" (control arm): the brief's p. 4 read-then-write sequence on a *deliberately broken
  copy* with the two per-slot unique indexes dropped and no BEGIN IMMEDIATE. It double-books.
"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from setuhaul import capacity
from setuhaul.clock import Clock, FixedClock
from setuhaul.config import LAB_HARD_MAX_DRIVERS, Settings
from setuhaul.contracts import ConfirmOutcome, HoldOutcome, SlotOption, Verdict
from setuhaul.db import connect, make_working_copy, transaction
from setuhaul.lab.race import options_for, race, timed
from setuhaul.log import get_logger

log = get_logger(__name__)

Mode = Literal["race", "duplicates", "unguarded"]
MODES: tuple[str, ...] = ("race", "duplicates", "unguarded")

DEFAULT_SLOT = "SLOT-JAI-048"  # D4 13:00-14:00, free in the seed (same slot as the recorded proof)
TEMPLATE_SHIPMENT = "SHP1012"  # 8,000 kg, 45 min, standard dock: fits any free standard slot
UNGUARDED_LABEL = "Deliberately broken copy, never the demo database"
THINK_S = 0.02  # unguarded: the gap between "read free" and "write" (brief p. 4)

# The labels `capacity.integrity_violations` prefixes each violation with, in its order.
INVARIANTS: tuple[str, ...] = (
    "slot with more than one ACTIVE claim",
    "ACTIVE booking claim without a live appointment",
    "live appointment whose slot it does not claim",
    "slot with more than one live appointment",
    "shipment with more than one current live appointment",
    "shipment with more than one ACTIVE hold",
    "ACTIVE hold claim whose hold is not ACTIVE",
)
# Plain-words names for the page, same order.
INVARIANT_NAMES: tuple[str, ...] = (
    "At most one active claim per slot",
    "Every active booking claim has a live appointment",
    "Every live appointment claims its slot",
    "At most one live appointment per slot",
    "At most one current live appointment per shipment",
    "At most one active hold per shipment",
    "No active hold claim under a finished hold",
)
# Tables the demo DB must keep unchanged after any number of lab runs (tests prove it).
WATCHED_TABLES: tuple[str, ...] = (
    "holds",
    "slot_claims",
    "appointments",
    "idempotency",
    "chat_messages",
    "thread_state",
    "handoffs",
)
RECORDED_RESULT = "eval/results/integrity.json"


class LabError(Exception):
    """Base class for lab refusals the route turns into HTTP errors."""


class LabBusy(LabError):
    """Another run is in progress (HTTP 409)."""


class LabTimeout(LabError):
    """The run did not finish within the timeout (HTTP 504)."""


class LabUnavailable(LabError):
    """No free slot is left today for the look-alike truck (HTTP 409)."""


# --------------------------------------------------------------------------- scratch copy


def scratch_copy(source: Path, scratch_dir: Path) -> Path:
    """Copy the demo DB at `source` into `scratch_dir` with the SQLite backup API (source opened
    read-only) and switch the copy to WAL, so racing readers never wait on a writer."""
    dst = scratch_dir / "lab.sqlite"
    if dst.resolve() == source.resolve():  # belt and braces: never write where the demo lives
        raise RuntimeError("lab scratch copy would overwrite the demo database")
    make_working_copy(source, dst)
    conn = connect(dst)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    finally:
        conn.close()
    return dst


def add_lookalikes(path: Path, n: int) -> list[str]:
    """Insert SHPR001..SHPRnnn into the *scratch copy*: copies of SHP1012 with their own order
    numbers (the integrity proof's template_db does the same). Returns the shipment ids."""
    ids = [f"SHPR{i:03d}" for i in range(1, n + 1)]
    conn = connect(path)
    try:
        with transaction(conn):
            for i, sid in enumerate(ids, start=1):
                conn.execute(
                    "INSERT INTO shipments SELECT ?, ?, carrier_id, driver_id, vehicle_id,"
                    " origin_name, origin_city, destination_facility_id, customer_name,"
                    " product_category, load_weight_kg, pallet_count, required_dock_type,"
                    " temperature_control_required, priority_code, planned_departure_ts,"
                    " actual_departure_ts, original_eta_ts, latest_eta_ts, expected_unload_min,"
                    " current_status, created_at, updated_at FROM shipments WHERE shipment_id = ?",
                    (sid, f"ORD-LAB-{i:03d}", TEMPLATE_SHIPMENT),
                )
    finally:
        conn.close()
    return ids


def pick_option(
    path: Path, now: datetime, settings: Settings, preferred: str = DEFAULT_SLOT
) -> SlotOption:
    """The option every look-alike will race for: `preferred` if code still finds it feasible at
    `now`, otherwise the earliest feasible single-slot option. Code decides, from fresh rows."""
    feasible = [
        o
        for o in options_for(path, "SHPR001", now, settings)
        if o.verdict is Verdict.FEASIBLE and len(o.slot_ids) == 1
    ]
    if not feasible:
        raise LabUnavailable("no free slot is left today for the race")
    return next(
        (o for o in feasible if o.slot_ids[0] == preferred),
        min(feasible, key=lambda o: o.slot_start),
    )


def invariant_report(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """`capacity.integrity_violations` on the scratch copy, grouped by invariant name."""
    conn = connect(path)
    try:
        found = capacity.integrity_violations(conn)
    finally:
        conn.close()
    rows = []
    for label, name in zip(INVARIANTS, INVARIANT_NAMES, strict=True):
        hits = [v.removeprefix(f"{label}: ") for v in found if v.startswith(f"{label}: ")]
        rows.append({"name": name, "check": label, "ok": not hits, "violations": hits})
    return rows, found


def _scalar(path: Path, sql: str, args: tuple[Any, ...] = ()) -> int:
    conn = connect(path)
    try:
        return int(conn.execute(sql, args).fetchone()[0])
    finally:
        conn.close()


def _lanes(
    labels: list[str], outcomes: list[str], timings: list[tuple[float, float]], offset: float = 0
) -> list[dict[str, Any]]:
    return [
        {
            "driver": label,
            "start_ms": round((offset + s) * 1000, 1),
            "end_ms": round((offset + e) * 1000, 1),
            "outcome": outcome,
        }
        for label, outcome, (s, e) in zip(labels, outcomes, timings, strict=True)
    ]


def _safe(job: Callable[[sqlite3.Connection], str]) -> Callable[[sqlite3.Connection], str]:
    """A driver whose statement was interrupted (timeout) or failed reports it, never crashes."""

    def run(conn: sqlite3.Connection) -> str:
        try:
            return job(conn)
        except sqlite3.OperationalError as e:
            return "error:interrupted" if "interrupt" in str(e).lower() else f"error:{e}"

    return run


# --------------------------------------------------------------------------- guarded race


def _driver(option: SlotOption, key: str, clock: Clock, settings: Settings):
    def job(conn: sqlite3.Connection) -> str:
        h = capacity.hold_option(
            conn, option, key=f"lab-h-{key}", thread_id=None, clock=clock, settings=settings
        )
        if h.outcome is not HoldOutcome.HELD:
            return f"refused:{h.outcome}"
        c = capacity.confirm_hold(conn, h.hold_id, key=f"lab-c-{key}", clock=clock, settings=settings)
        return "booked" if c.outcome is ConfirmOutcome.CONFIRMED else f"refused:confirm {c.outcome}"

    return _safe(job)


def _race_mode(
    path: Path, n: int, option: SlotOption, now: datetime, settings: Settings, deadline_s: float
) -> dict[str, Any]:
    run_key = uuid.uuid4().hex[:8]
    clock = FixedClock(now)
    ids = [f"SHPR{i:03d}" for i in range(1, n + 1)]
    slot = option.slot_ids[0]
    jobs = [
        _driver(
            option.model_copy(update={"shipment_id": sid, "option_id": f"{sid}:{slot}"}),
            f"{run_key}-{sid}",
            clock,
            settings,
        )
        for sid in ids
    ]
    timings: list[tuple[float, float]] = []
    elapsed = timed()
    outcomes = race(path, jobs, timings=timings, deadline_s=deadline_s)
    race_s = elapsed()
    winners = [sid for sid, o in zip(ids, outcomes, strict=True) if o == "booked"]
    return {
        "outcomes": outcomes,
        "race_s": race_s,
        "lanes": _lanes(ids, outcomes, timings),
        "winner": winners[0] if len(winners) == 1 else None,
        "requests": 2 * n,
    }


# --------------------------------------------------------------------------- duplicates


def _hold_once(option: SlotOption, key: str, clock: Clock, settings: Settings):
    def job(conn: sqlite3.Connection) -> str:
        h = capacity.hold_option(
            conn, option, key=key, thread_id=None, clock=clock, settings=settings
        )
        return f"held:{h.hold_id}" if h.outcome is HoldOutcome.HELD else f"refused:{h.outcome}"

    return _safe(job)


def _confirm_once(hold_id: str, key: str, clock: Clock, settings: Settings):
    def job(conn: sqlite3.Connection) -> str:
        c = capacity.confirm_hold(conn, hold_id, key=key, clock=clock, settings=settings)
        if c.outcome is ConfirmOutcome.CONFIRMED:
            return f"booked:{c.appointment_id}"
        return f"refused:confirm {c.outcome}"

    return _safe(job)


def _duplicates_mode(
    path: Path, n: int, option: SlotOption, now: datetime, settings: Settings, deadline_s: float
) -> dict[str, Any]:
    run_key = uuid.uuid4().hex[:8]
    clock = FixedClock(now)
    sid = option.shipment_id
    holds_before = _scalar(path, "SELECT COUNT(*) FROM holds WHERE shipment_id = ?", (sid,))
    apts_before = _scalar(path, "SELECT COUNT(*) FROM appointments WHERE shipment_id = ?", (sid,))

    hold_jobs = [_hold_once(option, f"lab-dup-{run_key}", clock, settings)] * n
    hold_jobs.append(_hold_once(option, f"lab-dup-{run_key}-resent", clock, settings))
    t_hold: list[tuple[float, float]] = []
    elapsed = timed()
    held = race(path, hold_jobs, timings=t_hold, deadline_s=deadline_s)
    hold_s = elapsed()
    hold_ids = {o.removeprefix("held:") for o in held if o.startswith("held:")}
    confirmed: list[str] = []
    t_conf: list[tuple[float, float]] = []
    if len(hold_ids) == 1:
        (hold_id,) = hold_ids
        remaining = max(deadline_s - hold_s, 0.1)
        confirm_jobs = [_confirm_once(hold_id, f"lab-dupc-{run_key}", clock, settings)] * n
        confirmed = race(path, confirm_jobs, timings=t_conf, deadline_s=remaining)
    race_s = elapsed()

    def word(o: str) -> str:
        return o.split(":", 1)[0] if o.startswith(("held:", "booked:")) else o

    labels = [f"hold ×{i + 1}" for i in range(n)] + ["hold, resent (new key)"]
    lanes = _lanes(labels, [word(o) for o in held], t_hold)
    if confirmed:
        lanes += _lanes(
            [f"confirm ×{i + 1}" for i in range(n)],
            [word(o) for o in confirmed],
            t_conf,
            offset=hold_s,
        )
    outcomes = [word(o) for o in held + confirmed]
    return {
        "outcomes": outcomes,
        "race_s": race_s,
        "lanes": lanes,
        "winner": sid,
        "requests": 2 * n + 1,
        "holds_created": _scalar(path, "SELECT COUNT(*) FROM holds WHERE shipment_id = ?", (sid,))
        - holds_before,
        "bookings_created": _scalar(
            path, "SELECT COUNT(*) FROM appointments WHERE shipment_id = ?", (sid,)
        )
        - apts_before,
        "distinct_hold_ids": len(hold_ids),
        "distinct_appointment_ids": len({o for o in confirmed if o.startswith("booked:")}),
    }


# --------------------------------------------------------------------------- control arm


def break_guards(path: Path) -> None:
    """Make the scratch copy *deliberately broken*: drop the two per-slot unique indexes (one ACTIVE
    claim per slot, one live appointment per slot). Only ever called on a throwaway copy."""
    conn = connect(path)
    try:
        conn.execute("DROP INDEX IF EXISTS ux_active_claim_per_slot")
        conn.execute("DROP INDEX IF EXISTS ux_active_appointment_per_slot")
    finally:
        conn.close()


def _unguarded_driver(slot_id: str, shipment_id: str, now: datetime):
    """The brief's p. 4 sequence: read "free", wait a moment, write. Autocommit, no BEGIN
    IMMEDIATE, no conditional insert, no re-check. This is what capacity.py exists to prevent."""
    stamp = now.isoformat(timespec="seconds")

    def job(conn: sqlite3.Connection) -> str:
        taken = conn.execute(
            "SELECT (SELECT COUNT(*) FROM slot_claims WHERE slot_id = ? AND claim_status = 'ACTIVE')"
            " + (SELECT COUNT(*) FROM appointments WHERE slot_id = ? AND appointment_status IN"
            " ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS'))",
            (slot_id, slot_id),
        ).fetchone()[0]
        if taken:
            return "refused:SLOT_TAKEN"
        time.sleep(THINK_S)
        apt = f"APT-LAB-{uuid.uuid4().hex[:10].upper()}"
        conn.execute(
            "INSERT INTO appointments (appointment_id, shipment_id, slot_id, appointment_status,"
            " booking_source, is_current, booked_at, confirmed_at, updated_at)"
            " VALUES (?, ?, ?, 'CONFIRMED', 'DRIVER_CHAT', 1, ?, ?, ?)",
            (apt, shipment_id, slot_id, stamp, stamp, stamp),
        )
        conn.execute(
            "INSERT INTO slot_claims (claim_id, slot_id, shipment_id, claim_kind, claim_status,"
            " appointment_id, seq, created_at, updated_at)"
            " VALUES (?, ?, ?, 'BOOKING', 'ACTIVE', ?, 0, ?, ?)",
            (f"CLM-LAB-{uuid.uuid4().hex[:10].upper()}", slot_id, shipment_id, apt, stamp, stamp),
        )
        return "booked"

    return _safe(job)


def _unguarded_mode(
    path: Path, n: int, option: SlotOption, now: datetime, settings: Settings, deadline_s: float
) -> dict[str, Any]:
    break_guards(path)
    ids = [f"SHPR{i:03d}" for i in range(1, n + 1)]
    slot = option.slot_ids[0]
    jobs = [_unguarded_driver(slot, sid, now) for sid in ids]
    timings: list[tuple[float, float]] = []
    elapsed = timed()
    outcomes = race(path, jobs, timings=timings, deadline_s=deadline_s)
    return {
        "outcomes": outcomes,
        "race_s": elapsed(),
        "lanes": _lanes(ids, outcomes, timings),
        "winner": None,
        "requests": n,
    }


# --------------------------------------------------------------------------- one run

_MODES = {"race": _race_mode, "duplicates": _duplicates_mode, "unguarded": _unguarded_mode}


def run_lab(
    source: Path,
    mode: str,
    drivers: int,
    now: datetime,
    settings: Settings,
    *,
    preferred_slot: str = DEFAULT_SLOT,
) -> dict[str, Any]:
    """One lab run on a throwaway copy of `source`, which is only read. The copy and its temp
    directory are deleted before this returns or raises."""
    if mode not in _MODES:
        raise ValueError(f"unknown lab mode {mode!r}")
    cap = min(settings.lab_max_drivers, LAB_HARD_MAX_DRIVERS)
    if not 2 <= drivers <= cap:
        raise ValueError(f"drivers must be between 2 and {cap}")
    total = timed()
    deadline_s = float(settings.lab_timeout_seconds)
    scratch_parent = settings.lab_scratch_dir
    if scratch_parent is not None:
        scratch_parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="setuhaul-lab-", dir=scratch_parent))
    try:
        copy_t = timed()
        path = scratch_copy(source, scratch)
        add_lookalikes(path, drivers)
        copy_s = copy_t()
        option = pick_option(path, now, settings, preferred_slot)
        body = _MODES[mode](path, drivers, option, now, settings, deadline_s)
        invariants, violations = invariant_report(path)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    outcomes: list[str] = body.pop("outcomes")
    counts = Counter(outcomes)
    booked = sum(v for k, v in counts.items() if k == "booked")
    refused = Counter(
        {k.removeprefix("refused:"): v for k, v in counts.items() if k.startswith("refused:")}
    )
    errors = Counter({k.removeprefix("error:"): v for k, v in counts.items() if k.startswith("error:")})
    guarded = mode != "unguarded"
    result: dict[str, Any] = {
        "run_id": f"LAB-{uuid.uuid4().hex[:8].upper()}",
        "mode": mode,
        "guarded": guarded,
        "label": "Our guard: BEGIN IMMEDIATE, re-check at commit, one active claim per slot"
        if guarded
        else UNGUARDED_LABEL,
        "drivers": drivers,
        "slot": {
            "slot_id": option.slot_ids[0],
            "dock_code": option.dock_code,
            "start": option.slot_start.strftime("%H:%M"),
            "preferred": option.slot_ids[0] == preferred_slot,
        },
        "copied_at": now.isoformat(timespec="seconds"),
        "booked": booked,
        "refused": sum(refused.values()),
        "refused_by_reason": dict(sorted(refused.items())),
        "errors": dict(sorted(errors.items())),
        "conflicts": len(violations),
        "invariants": invariants,
        "timed_out": "interrupted" in errors,
        "copy_ms": round(copy_s * 1000),
        "duration_ms": round(body.pop("race_s") * 1000),
        "total_ms": round(total() * 1000),
        "scratch_deleted": not scratch.exists(),
        "recorded": RECORDED_RESULT,
        **body,
    }
    log.info(
        "lab run",
        extra={
            "mode": mode,
            "drivers": drivers,
            "booked": booked,
            "conflicts": len(violations),
            "duration_ms": result["duration_ms"],
        },
    )
    return result


# --------------------------------------------------------------------------- one at a time


class LabRunner:
    """Serialises lab runs (one at a time), enforces the timeout and keeps the latest result in
    memory. The lock is released by the worker thread when the run really ends, so a run that
    overshoots its timeout still blocks the next one until its threads are gone."""

    def __init__(self, source: Path, settings: Settings, clock: Clock) -> None:
        self._source = source
        self._settings = settings
        self._clock = clock
        self._lock = threading.Lock()
        self._latest: dict[str, Any] | None = None
        self._latest_lock = threading.Lock()

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    def latest(self) -> dict[str, Any] | None:
        with self._latest_lock:
            return self._latest

    def run(self, mode: str, drivers: int) -> dict[str, Any]:
        if not self._lock.acquire(blocking=False):
            raise LabBusy("a lab run is already in progress")
        box: dict[str, Any] = {}
        now = self._clock.now()

        def work() -> None:
            try:
                box["result"] = run_lab(self._source, mode, drivers, now, self._settings)
            except BaseException as e:  # handed back to the caller below
                box["error"] = e
            finally:
                self._lock.release()

        worker = threading.Thread(target=work, name="lab-run", daemon=True)
        try:
            worker.start()
        except BaseException:
            self._lock.release()
            raise
        # The race interrupts its own statements at the timeout; allow a few seconds to unwind.
        worker.join(self._settings.lab_timeout_seconds + 5)
        if worker.is_alive():
            raise LabTimeout("the lab run did not finish in time")
        if "error" in box:
            raise box["error"]
        result = box["result"]
        with self._latest_lock:
            self._latest = result
        return result
