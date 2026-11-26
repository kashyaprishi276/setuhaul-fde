"""D23: the hosted demo's working copy, moved so the 4 Aug 2026 snapshot falls on "today".

Target day in these tests: Sat 28 Nov 2026 (the demo day), 116 days after the snapshot.
Seed IDs: SHP1006 on APT1006 (SLOT-JAI-045), SLOT-JAI-019 = D2 12:00-13:00, SHP1013 on APT1013A,
SHP1015 (reefer, THR005), DEVT002 (D5 maintenance 18:00-22:00), RULE005 (LAST_NEW_START_TIME).
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from setuhaul import demo_time, tools
from setuhaul.clock import DEFAULT_TZ, EVENING_TS, SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts
from setuhaul.db import connect, prepare_working_db, transaction
from setuhaul.lab.race import options_for
from setuhaul.tools.base import ToolContext

pytestmark = pytest.mark.integration

TARGET = date(2026, 11, 28)
DAYS = 116
NOW = datetime.combine(TARGET, time(10, 15), DEFAULT_TZ)  # the snapshot's 10:15, on the target day


@pytest.fixture
def settings(tmp_path) -> Settings:
    return replace(Settings.from_env({}), working_db=tmp_path / "w.sqlite")


@pytest.fixture
def original(tmp_path, settings) -> Path:
    return prepare_working_db(settings, tmp_path / "original.sqlite")


@pytest.fixture
def shifted(tmp_path, settings) -> Path:
    path, days = demo_time.prepare_demo_db(settings, FixedClock(NOW), tmp_path / "shifted.sqlite")
    assert days == DAYS
    return path


def _rows(path: Path, sql: str, *args) -> list[sqlite3.Row]:
    conn = connect(path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _tables(path: Path) -> list[str]:
    return [
        r[0]
        for r in _rows(
            path, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    ]


# --------------------------------------------------------------------------- the guard


def test_guard_every_date_column_is_classified(original):
    conn = connect(original)
    try:
        assert demo_time.unclassified_date_columns(conn) == []
        assert demo_time.missing_registered_columns(conn) == []
    finally:
        conn.close()


def test_guard_covers_the_18_seed_tables_and_the_service_tables(original):
    tables = set(_tables(original))
    service = ("slot_claims", "holds", "idempotency", "thread_state", "handoffs",
               "shipment_events", "case_actions", "case_resolutions")  # fmt: skip
    assert len(tables - {*service, "schema_migrations"}) == 18
    for t in service:
        assert t in demo_time.TIMESTAMP_COLUMNS
    # D26: the review tables are run-time tables (empty on a fresh copy, never shifted)
    assert {"case_actions", "case_resolutions"} <= set(demo_time.RUNTIME_TABLES)


@pytest.mark.parametrize(
    ("ddl", "insert", "expected"),
    [
        # a new column named like a time, even while empty
        ("ALTER TABLE shipments ADD COLUMN eta_confirmed_at TEXT", None,
         ("shipments", "eta_confirmed_at")),
        # a new column with an innocent name holding an ISO date
        ("ALTER TABLE drivers ADD COLUMN licence_expiry TEXT",
         "UPDATE drivers SET licence_expiry = '2027-03-01' WHERE driver_id = 'DRV006'",
         ("drivers", "licence_expiry")),
        # a whole new table from a future migration
        ("CREATE TABLE gate_passes (pass_id TEXT PRIMARY KEY, issued_ts TEXT)", None,
         ("gate_passes", "issued_ts")),
    ],
)  # fmt: skip
def test_guard_fails_on_an_unknown_date_column(original, ddl, insert, expected):
    conn = connect(original)
    try:
        conn.execute(ddl)
        if insert:
            conn.execute(insert)
        assert expected in demo_time.unclassified_date_columns(conn)
        with pytest.raises(demo_time.ShiftError, match="unclassified"):
            demo_time.shift_dates(conn, DAYS)
    finally:
        conn.close()


# --------------------------------------------------------------------------- the shift


def _registered() -> list[tuple[str, str]]:
    return [
        (t, c)
        for reg in (demo_time.TIMESTAMP_COLUMNS, demo_time.DATE_COLUMNS)
        for t, cols in reg.items()
        for c in cols
    ]


def test_shift_moves_every_date_column_by_the_same_offset(original, shifted):
    moved = 0
    for table, col in _registered():
        before = _rows(original, f'SELECT rowid, "{col}" FROM "{table}" ORDER BY rowid')
        after = dict(_rows(shifted, f'SELECT rowid, "{col}" FROM "{table}" ORDER BY rowid'))
        assert len(before) == len(after), table
        for rowid, value in before:
            new = after[rowid]
            if value is None:
                assert new is None
                continue
            moved += 1
            if len(value) == 10:  # date only
                assert date.fromisoformat(new) - date.fromisoformat(value) == timedelta(DAYS)
            else:
                delta = datetime.fromisoformat(new) - datetime.fromisoformat(value)
                assert delta == timedelta(days=DAYS), (table, col, value, new)
            assert len(new) == len(value) and new[10:] == value[10:]  # same format and time
    assert moved > 500  # every seed timestamp, not a handful


def test_shift_keeps_row_counts(original, shifted):
    for t in _tables(original):
        assert (
            _rows(original, f'SELECT COUNT(*) FROM "{t}"')[0][0]
            == (_rows(shifted, f'SELECT COUNT(*) FROM "{t}"')[0][0])
        ), t


def test_shift_leaves_everything_else_untouched(original, shifted):
    """Only registered columns change: ids, statuses, times of day and text stay byte-identical."""
    registered = set(_registered())
    for t in _tables(original):
        cols = [r[1] for r in _rows(original, f'PRAGMA table_info("{t}")')]
        keep = [c for c in cols if (t, c) not in registered]
        if not keep:
            continue
        sel = ", ".join(f'"{c}"' for c in keep)
        q = f'SELECT {sel} FROM "{t}" ORDER BY rowid'
        if t == "schema_migrations":  # applied_at is the real time the migration ran
            q = 'SELECT version FROM "schema_migrations" ORDER BY version'
        assert [tuple(r) for r in _rows(original, q)] == [tuple(r) for r in _rows(shifted, q)], t


def test_times_of_day_stay_put(shifted):
    fac = {r["facility_id"]: (r["open_time"], r["close_time"]) for r in _rows(
        shifted, "SELECT facility_id, open_time, close_time FROM facilities")}  # fmt: skip
    assert fac == {"FAC-JAI-01": ("06:00", "22:00"), "FAC-GGN-01": ("07:00", "21:00")}
    (rule,) = _rows(shifted, "SELECT rule_value FROM facility_rules WHERE rule_id = 'RULE005'")
    assert rule[0] == "21:00"


def test_every_slot_stays_inside_its_facility_hours_on_the_target_day(shifted):
    rows = _rows(
        shifted,
        "SELECT s.slot_id, s.slot_start_ts, s.slot_end_ts, f.open_time, f.close_time"
        " FROM appointment_slots s JOIN facilities f ON f.facility_id = s.facility_id",
    )
    assert len(rows) == 106
    for slot_id, start, end, open_t, close_t in rows:
        a, b = datetime.fromisoformat(start), datetime.fromisoformat(end)
        assert a.date() == b.date() == TARGET, slot_id
        assert time.fromisoformat(open_t) <= a.time() and b.time() <= time.fromisoformat(close_t)


def test_seed_relations_survive(shifted):
    (apt,) = _rows(
        shifted,
        "SELECT appointment_id, slot_id, appointment_status FROM appointments"
        " WHERE shipment_id = 'SHP1006' AND is_current = 1",
    )
    assert tuple(apt) == ("APT1006", "SLOT-JAI-045", "CONFIRMED")
    (slot,) = _rows(
        shifted,
        "SELECT d.dock_code, s.slot_start_ts, s.slot_end_ts FROM appointment_slots s"
        " JOIN docks d ON d.dock_id = s.dock_id WHERE s.slot_id = 'SLOT-JAI-019'",
    )
    assert tuple(slot) == ("D2", "2026-11-28T12:00:00+05:30", "2026-11-28T13:00:00+05:30")
    # the backfilled seed claims moved with their appointments
    (claim,) = _rows(
        shifted,
        "SELECT c.created_at, a.booked_at FROM slot_claims c JOIN appointments a"
        " ON a.appointment_id = c.appointment_id WHERE c.claim_id = 'CLM-SEED-APT1013A'",
    )
    assert claim[0] == claim[1] == "2026-11-28T09:32:00+05:30"
    # D5 maintenance (DEVT002) still blocks the reefer evening, now on the target day
    (ev,) = _rows(
        shifted,
        "SELECT event_start_ts, event_end_ts FROM dock_status_events"
        " WHERE dock_event_id = 'DEVT002'",
    )
    assert tuple(ev) == ("2026-11-28T18:00:00+05:30", "2026-11-28T22:00:00+05:30")


@pytest.mark.parametrize(
    ("shipment_id", "at"),
    [("SHP1006", SNAPSHOT_TS), ("SHP1013", SNAPSHOT_TS), ("SHP1012", SNAPSHOT_TS),
     ("SHP1015", EVENING_TS), ("SHP1016", SNAPSHOT_TS)],
)  # fmt: skip
def test_feasibility_on_the_shifted_copy_equals_the_original(original, shifted, settings,
                                                            shipment_id, at):  # fmt: skip
    """Same slot ids, same verdicts, same reasons, same times of day: only the date moved."""
    before = options_for(original, shipment_id, at, settings)
    after = options_for(shifted, shipment_id, at + timedelta(days=DAYS), settings)
    assert before, shipment_id

    def view(opts, shift):
        return [
            (o.slot_ids, o.verdict, tuple(o.reasons), o.unload_start + shift, o.unload_end + shift)
            for o in opts
        ]

    assert view(after, timedelta(0)) == view(before, timedelta(days=DAYS))


def test_shift_by_zero_changes_nothing(original, tmp_path, settings):
    path, days = demo_time.prepare_demo_db(
        settings, FixedClock(SNAPSHOT_TS), tmp_path / "zero.sqlite"
    )
    assert days == 0
    for t in _tables(original):
        if t == "schema_migrations":
            continue
        q = f'SELECT * FROM "{t}" ORDER BY rowid'
        assert [tuple(r) for r in _rows(original, q)] == [tuple(r) for r in _rows(path, q)], t


def test_snapshot_mode_never_shifts(tmp_path, settings):
    snap = replace(settings, demo_time_mode="snapshot")
    path, days = demo_time.prepare_demo_db(snap, FixedClock(NOW), tmp_path / "snap.sqlite")
    assert days == 0
    (start,) = _rows(
        path, "SELECT slot_start_ts FROM appointment_slots WHERE slot_id='SLOT-JAI-019'"
    )
    assert start[0] == "2026-08-04T12:00:00+05:30"


def test_shift_refuses_an_unknown_format_and_changes_nothing(original):
    conn = connect(original)
    try:
        with transaction(conn):
            conn.execute(
                "UPDATE eta_updates SET created_at = '4 Aug, 09:34' WHERE rowid = "
                "(SELECT MAX(rowid) FROM eta_updates)"
            )
        snapshot = [tuple(r) for r in conn.execute("SELECT * FROM appointment_slots")]
        with pytest.raises(demo_time.ShiftError, match="eta_updates"):
            demo_time.shift_dates(conn, DAYS)
        # rolled back: tables updated before eta_updates are unchanged too
        assert [tuple(r) for r in conn.execute("SELECT * FROM appointment_slots")] == snapshot
    finally:
        conn.close()


def test_shift_refuses_a_copy_with_run_time_rows(original):
    conn = connect(original)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT INTO thread_state (thread_id, state, updated_at)"
                " VALUES ('THR001', 'NEW', '2026-08-04T10:15:00+05:30')"
            )
        with pytest.raises(demo_time.ShiftError, match="thread_state"):
            demo_time.shift_dates(conn, DAYS)
    finally:
        conn.close()


# --------------------------------------------------------------------------- time of day (D23)
# The claims the WP5 report makes from scripts/time_of_day_risk.py, pinned at Saturday hours.


def _search(path: Path, settings: Settings, now: datetime, sid: str, facts):
    conn = connect(path)
    try:
        ctx = ToolContext(conn=conn, clock=FixedClock(now), settings=settings)
        return tools.search_options(
            ctx, tools.SearchInput(shipment_id=sid, facts=facts), key=f"t-{sid}-{now}"
        )
    finally:
        conn.close()


@pytest.mark.parametrize("hour", [11, 15, 17, 19])
def test_the_race_still_has_a_contested_slot_through_the_evening(shifted, settings, hour):
    """DRV006/SHP1006 and DRV013/SHP1013 both saying "reaching in an hour" are shown a common
    slot at any hour up to 19:00 on the shifted day, so the two-tab race still has a loser."""
    now = datetime.combine(TARGET, time(hour, 0), DEFAULT_TZ)
    same = DriverFacts(eta_time=f"{now + timedelta(hours=1):%H:%M}")
    a = {o.slot_ids[0] for o in _search(shifted, settings, now, "SHP1006", same).options}
    b = {o.slot_ids[0] for o in _search(shifted, settings, now, "SHP1013", same).options}
    assert a & b


@pytest.mark.parametrize("hour", [10, 14, 17, 21])
def test_l6_reefer_still_escalates_at_any_hour(shifted, settings, hour):
    """SHP1015 "ETA 6:30" (18:30) meets DEVT002's D5 maintenance 18:00-22:00: no reefer slot."""
    now = datetime.combine(TARGET, time(hour, 0), DEFAULT_TZ)
    out = _search(shifted, settings, now, "SHP1015", DriverFacts(eta_time="18:30"))
    assert out.options == ()


def test_drv006_needs_a_destination_word_after_noon(shifted, settings):
    """DRV006 also drives SHP1021 to Gurugram (ETA 14:00). At 12:30 a bare "reaching 13:35" is
    within 60 min of SHP1021's ETA, so code resolves it to SHP1021 (rule 2, D15); naming Jaipur
    picks SHP1006. Demo script: DRV006 says "Jaipur"."""
    now = datetime.combine(TARGET, time(12, 30), DEFAULT_TZ)
    eta_at = now + timedelta(minutes=65)
    conn = connect(shifted)
    try:
        ctx = ToolContext(conn=conn, clock=FixedClock(now), settings=settings)
        bare = tools.identify_shipment(
            ctx,
            tools.IdentifyInput(driver_id="DRV006", text="reaching soon", eta_at=eta_at),
            key="t-bare",
        )
        named = tools.identify_shipment(
            ctx,
            tools.IdentifyInput(driver_id="DRV006", hint="Jaipur", eta_at=eta_at),
            key="t-named",
        )
    finally:
        conn.close()
    assert bare.shipment.shipment_id == "SHP1021"
    assert named.shipment.shipment_id == "SHP1006"
