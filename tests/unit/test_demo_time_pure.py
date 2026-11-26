"""D23 pure helpers: day offset, local date, format-preserving whole-day shift, mode setting."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from setuhaul import demo_time
from setuhaul.clock import DEFAULT_TZ, SNAPSHOT_TS, FixedClock, SimulatedClock, SystemClock
from setuhaul.config import Settings

pytestmark = pytest.mark.unit


def test_snapshot_date_is_4_aug_2026():
    assert demo_time.SNAPSHOT_DATE == date(2026, 8, 4)


def test_day_offset():
    assert demo_time.day_offset(date(2026, 8, 4)) == 0
    assert demo_time.day_offset(date(2026, 11, 28)) == 116
    assert demo_time.day_offset(date(2026, 8, 1)) == -3


def test_local_date_uses_the_facility_zone():
    # 23:30 UTC on 27 Nov is 05:00 on 28 Nov in Kolkata: the demo's "today" is the 28th.
    clock = FixedClock(datetime(2026, 11, 27, 23, 30, tzinfo=ZoneInfo("UTC")))
    assert demo_time.local_date(clock, DEFAULT_TZ) == date(2026, 11, 28)


@pytest.mark.parametrize(
    ("value", "days", "expected"),
    [
        ("2026-08-04T10:15:00+05:30", 116, "2026-11-28T10:15:00+05:30"),  # seed format
        ("2026-08-04T10:15+05:30", 1, "2026-08-05T10:15+05:30"),  # no seconds
        ("2026-08-04T10:15:00.123456+05:30", 1, "2026-08-05T10:15:00.123456+05:30"),
        ("2026-08-04T23:59:00Z", 1, "2026-08-05T23:59:00Z"),
        ("2026-08-04T10:15:00", 30, "2026-09-03T10:15:00"),  # naive local
        ("2026-08-04 10:15:00", 1, "2026-08-05 10:15:00"),
        ("2026-01-01", 116, "2026-04-27"),  # date only (facility_rules.effective_from)
        ("2026-12-31T08:00:00+05:30", 1, "2027-01-01T08:00:00+05:30"),  # year rollover
        ("2026-08-04T10:15:00+05:30", -3, "2026-08-01T10:15:00+05:30"),
        ("2026-08-04T10:15:00+05:30", 0, "2026-08-04T10:15:00+05:30"),
    ],
)
def test_shift_text_moves_only_the_date_and_keeps_the_format(value, days, expected):
    assert demo_time.shift_text(value, days) == expected


def test_shift_text_equals_adding_whole_days_of_real_time():
    v = "2026-08-04T10:15:00+05:30"
    moved = datetime.fromisoformat(demo_time.shift_text(v, 116))
    assert moved - datetime.fromisoformat(v) == timedelta(days=116)


def test_shift_text_keeps_null():
    assert demo_time.shift_text(None, 5) is None


@pytest.mark.parametrize(
    "bad", ["10:15", "4 Aug 2026", "2026-13-01", "2026-08-04T10:15:00+05:30 extra", "", "x"]
)
def test_shift_text_refuses_unknown_formats(bad):
    with pytest.raises(demo_time.ShiftError):
        demo_time.shift_text(bad, 1)


def test_time_mode_defaults_to_system():
    assert Settings.from_env({}).demo_time_mode == "system"
    assert Settings.from_env({"SETUHAUL_DEMO_TIME_MODE": "snapshot"}).demo_time_mode == "snapshot"
    assert Settings.from_env({"SETUHAUL_DEMO_TIME_MODE": ""}).demo_time_mode == "system"


def test_bad_time_mode_rejected():
    with pytest.raises(ValueError, match="SETUHAUL_DEMO_TIME_MODE"):
        Settings.from_env({"SETUHAUL_DEMO_TIME_MODE": "fake"})


def test_demo_clock_per_mode():
    system = demo_time.demo_clock(Settings.from_env({}))
    assert isinstance(system, SystemClock)
    snap = demo_time.demo_clock(Settings.from_env({"SETUHAUL_DEMO_TIME_MODE": "snapshot"}))
    assert isinstance(snap, SimulatedClock)
    assert abs(snap.now() - SNAPSHOT_TS) < timedelta(seconds=5)
