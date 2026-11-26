"""The hosted demo's time (decision register D23): the real clock, with the seed moved to today.

The seed is a snapshot of 4 Aug 2026 (Asia/Kolkata). On the real clock every ETA and slot would be
months in the past, so when the web app builds its working copy (startup, Reset demo, and the
first request after midnight) it moves **every date in the working copy** by one whole-day offset,
so the snapshot's date becomes today's local date. Times of day are kept: SLOT-JAI-019 is still
D2 12:00-13:00, now today. The seed files (`data/*.sql`, `data/setuhaul.sqlite`) are never touched.

Why whole days (and not hours): facility hours (`facilities.open_time/close_time`, the
LAST_NEW_START_TIME rule) are times of day and stay put, so only a whole-day move keeps every slot
inside its facility's hours. Measured by `scripts/time_of_day_risk.py`: moving by hours as well
(snapshot 10:15 -> now) puts 6 slot rows outside facility hours at 11:15 and 86 at 21:15, and gives
the L6 reefer (SHP1015) slots it must not have. The whole-day move keeps 0 rows outside hours at
every hour; what shrinks is only the rest of the day (SHP1006: 47 feasible slots in the morning,
17 at 17:00, 4 at 20:00, 0 at 21:00). After about 19:30 IST use `snapshot` mode.

Every column is classified below. `unclassified_date_columns` finds any column that looks like a
date but is in none of the lists, and a test fails on it, so a new date column cannot be left
behind unshifted.

Modes (`SETUHAUL_DEMO_TIME_MODE`):
  system    the real clock; the working copy is shifted to the clock's date (default).
  snapshot  the old behaviour: no shift, a clock that starts at 4 Aug 10:15 and runs (fallback).
Tests, scenarios, eval and scheduling never come through here: they keep FixedClock at
SNAPSHOT_TS so recorded results stay comparable.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

from setuhaul import db
from setuhaul.clock import SNAPSHOT_TS, Clock, SimulatedClock, SystemClock
from setuhaul.config import DEMO_TIME_MODES, Settings
from setuhaul.log import get_logger

log = get_logger(__name__)

SNAPSHOT_DATE: date = SNAPSHOT_TS.date()
TIME_MODES: tuple[str, ...] = DEMO_TIME_MODES

# Every date-time column in the migrated working copy: the 18 seed tables, then the service's own
# tables from migrations/001, 003 and 004 (+ the backfill in 001/002, which copies seed times into
# slot_claims). Values are ISO-8601, almost all with the +05:30 offset.
TIMESTAMP_COLUMNS: dict[str, tuple[str, ...]] = {
    # seed tables
    "appointment_slots": ("slot_start_ts", "slot_end_ts", "created_at"),
    "appointments": ("booked_at", "confirmed_at", "cancelled_at", "updated_at"),
    "chat_messages": ("message_ts", "extracted_eta_ts"),
    "chat_threads": ("opened_at", "closed_at"),
    "dock_status_events": ("event_start_ts", "event_end_ts", "created_at"),
    "driver_exceptions": (
        "reported_at",
        "declared_eta_ts",
        "earliest_acceptable_ts",
        "latest_acceptable_ts",
    ),
    "eta_updates": ("declared_eta_ts", "created_at"),
    "facility_checkins": (
        "gate_in_ts",
        "yard_queue_enter_ts",
        "dock_in_ts",
        "unload_start_ts",
        "unload_end_ts",
        "gate_out_ts",
        "updated_at",
    ),
    "operational_messages": ("sent_at",),
    "shipments": (
        "planned_departure_ts",
        "actual_departure_ts",
        "original_eta_ts",
        "latest_eta_ts",
        "created_at",
        "updated_at",
    ),
    # service tables (migrations/001); empty on a fresh copy except the slot_claims backfill
    "slot_claims": ("created_at", "updated_at"),
    "holds": ("unload_start_ts", "unload_end_ts", "expires_at", "created_at", "updated_at"),
    "idempotency": ("created_at",),
    "thread_state": ("updated_at",),
    "handoffs": ("created_at", "taken_at"),
    # migrations/003 (D25): the audit record of a shipment planned on the portal
    "shipment_events": ("created_at",),
    # migrations/004 (D26): human review of hand-offs (/cases)
    "case_actions": ("created_at",),
    "case_resolutions": ("resolved_at",),
}
# Date-only columns ("YYYY-MM-DD").
DATE_COLUMNS: dict[str, tuple[str, ...]] = {
    "facility_rules": ("effective_from", "effective_to"),
}
# Columns that look like time but are deliberately not shifted, with the reason.
UNSHIFTED_COLUMNS: dict[tuple[str, str], str] = {
    ("facilities", "open_time"): "time of day (06:00); slots keep their times of day",
    ("facilities", "close_time"): "time of day (22:00); slots keep their times of day",
    ("schema_migrations", "applied_at"): "real UTC time the migration ran, not seed time",
}
# Tables only the service writes, at run time. Their JSON (facts_json, options_json, record_json,
# result_json) may embed timestamps, so they must be empty when the shift runs (fresh copy only).
RUNTIME_TABLES: tuple[str, ...] = (
    "thread_state",
    "handoffs",
    "idempotency",
    "holds",
    "shipment_events",  # D25: payload_json embeds the planned times
    "case_actions",  # D26: payload_json / result_json embed slot and gate times
    "case_resolutions",  # D26: written only by a reviewer at run time
)

# What "looks like a date" for the guard: a date-ish column name, or a value that starts with an
# ISO date.
_DATE_NAME = re.compile(r"(_ts|_at|_from|_to|_date|_time|_on)$|^(date|time|ts)$")
_DATE_VALUE = re.compile(r"^\d{4}-\d{2}-\d{2}")
# Formats the shifter accepts: date-only, or date + time with an optional offset.
_SHIFTABLE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})((?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)(?:Z|[+-]\d{2}:\d{2})?)?$"
)


class ShiftError(RuntimeError):
    """The working copy cannot be shifted safely (unknown format or run-time rows present)."""


# --------------------------------------------------------------------------- pure helpers


def day_offset(target: date) -> int:
    """Whole days from the snapshot's date to `target` (local date)."""
    return (target - SNAPSHOT_DATE).days


def local_date(clock: Clock, tz: tzinfo) -> date:
    """The clock's date in the facility time zone (a 23:30 UTC clock is tomorrow in Kolkata)."""
    return clock.now().astimezone(tz).date()


def shift_text(value: str | None, days: int) -> str | None:
    """Move an ISO date or date-time string by whole days, keeping its exact format.

    Only the date part changes. Every value carries a fixed offset or none (Asia/Kolkata has no
    DST), so this equals adding days * 24 h. Raises ShiftError on anything else."""
    if value is None:
        return None
    m = _SHIFTABLE.match(value)
    if m is None:
        raise ShiftError(f"not an ISO date/date-time: {value!r}")
    try:
        moved = date.fromisoformat(m.group(1)) + timedelta(days=days)
    except ValueError as exc:
        raise ShiftError(f"bad date in {value!r}: {exc}") from None
    return moved.isoformat() + (m.group(2) or "")


def shifted_now(now: datetime, days: int) -> datetime:
    return now + timedelta(days=days)


# --------------------------------------------------------------------------- the working copy


def _columns(conn: sqlite3.Connection) -> dict[str, list[str]]:
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    return {t: [r[1] for r in conn.execute(f'PRAGMA table_info("{t}")')] for t in tables}


def classified_columns() -> set[tuple[str, str]]:
    out = {(t, c) for t, cols in TIMESTAMP_COLUMNS.items() for c in cols}
    out |= {(t, c) for t, cols in DATE_COLUMNS.items() for c in cols}
    return out | set(UNSHIFTED_COLUMNS)


def unclassified_date_columns(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Columns that look like dates (by name or by a value) but are in no list above."""
    known = classified_columns()
    found: list[tuple[str, str]] = []
    for table, cols in _columns(conn).items():
        for col in cols:
            if (table, col) in known:
                continue
            if _DATE_NAME.search(col):
                found.append((table, col))
                continue
            hit = conn.execute(
                f'SELECT 1 FROM "{table}" WHERE typeof("{col}") = \'text\' '
                f"AND \"{col}\" GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' LIMIT 1"
            ).fetchone()
            if hit:
                found.append((table, col))
    return sorted(found)


def missing_registered_columns(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Registered columns that no longer exist (a stale list hides nothing, but say so)."""
    have = {(t, c) for t, cols in _columns(conn).items() for c in cols}
    return sorted(classified_columns() - have)


def shift_dates(conn: sqlite3.Connection, days: int) -> dict[str, int]:
    """Move every registered date column by `days` whole days, in one transaction.

    Refuses (ShiftError, nothing changed) if the copy has a date column nobody classified, has
    run-time rows (holds, threads, idempotency, hand-offs: their JSON may hold times), or holds a
    value in a format the shifter does not know. Returns the number of values moved per table."""
    unknown = unclassified_date_columns(conn)
    if unknown:
        raise ShiftError(f"unclassified date columns: {unknown}")
    counts: dict[str, int] = {}
    with db.transaction(conn):
        for table in RUNTIME_TABLES:
            (n,) = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()
            if n:
                raise ShiftError(f"{table} has {n} run-time rows; shift only a fresh copy")
        if days == 0:
            return counts
        conn.create_function("_shift_text", 2, shift_text, deterministic=True)
        for table, cols in {**TIMESTAMP_COLUMNS, **DATE_COLUMNS}.items():
            sets = ", ".join(f'"{c}" = _shift_text("{c}", ?)' for c in cols)
            try:
                cur = conn.execute(f'UPDATE "{table}" SET {sets}', (days,) * len(cols))
            except sqlite3.OperationalError as exc:  # shift_text raised inside SQLite
                raise ShiftError(f"{table}: {exc}") from None
            counts[table] = cur.rowcount
    return counts


def prepare_demo_db(settings: Settings, clock: Clock, dst: Path | None = None) -> tuple[Path, int]:
    """Fresh migrated working copy; in `system` mode shifted to the clock's local date.
    Returns the path and the day offset applied (0 in `snapshot` mode)."""
    path = db.prepare_working_db(settings, dst)
    if settings.demo_time_mode == "snapshot":
        return path, 0
    days = day_offset(local_date(clock, ZoneInfo(settings.timezone)))
    conn = db.connect(path)
    try:
        shift_dates(conn, days)
    finally:
        conn.close()
    log.info(
        "working copy shifted %+d days (snapshot %s -> %s)",
        days,
        SNAPSHOT_DATE,
        SNAPSHOT_DATE + timedelta(days=days),
    )
    return path, days


def demo_clock(settings: Settings) -> Clock:
    """The hosted app's clock: the real clock, or the old simulated 4 Aug 10:15 in `snapshot`."""
    if settings.demo_time_mode == "snapshot":
        return SimulatedClock(SNAPSHOT_TS)
    return SystemClock(ZoneInfo(settings.timezone))
