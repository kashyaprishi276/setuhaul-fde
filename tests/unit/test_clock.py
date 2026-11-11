from datetime import datetime, timedelta

import pytest

from setuhaul.clock import SNAPSHOT_TS, FixedClock, SystemClock

pytestmark = pytest.mark.unit


def test_fixed_clock_returns_snapshot_time_in_kolkata(clock):
    now = clock.now()
    assert now == SNAPSHOT_TS
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(hours=5, minutes=30)
    assert now.date().isoformat() == "2026-08-04"


def test_fixed_clock_advance_moves_time(clock):
    clock.advance(timedelta(seconds=300))
    assert clock.now() - SNAPSHOT_TS == timedelta(seconds=300)


def test_fixed_clock_rejects_naive_datetime():
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 8, 4, 9, 0))  # noqa: DTZ001 - deliberately naive


def test_system_clock_is_timezone_aware():
    now = SystemClock().now()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(hours=5, minutes=30)
