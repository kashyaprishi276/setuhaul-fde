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


def test_snapshot_is_the_audit_now_and_evening_is_l6():
    from setuhaul.clock import EVENING_TS

    assert (SNAPSHOT_TS.hour, SNAPSHOT_TS.minute) == (10, 15)
    assert (EVENING_TS.hour, EVENING_TS.minute) == (16, 30)


def test_simulated_clock_starts_at_snapshot_and_follows_base(clock):
    from setuhaul.clock import SimulatedClock

    base = FixedClock(datetime(2030, 1, 1, 0, 0, tzinfo=SNAPSHOT_TS.tzinfo))
    sim = SimulatedClock(SNAPSHOT_TS, speed=2.0, base=base)
    assert sim.now() == SNAPSHOT_TS
    base.advance(timedelta(minutes=5))
    assert sim.now() == SNAPSHOT_TS + timedelta(minutes=10)
    sim.reset()
    assert sim.now() == SNAPSHOT_TS


@pytest.mark.parametrize("speed", [0, -1])
def test_simulated_clock_rejects_bad_speed(speed):
    from setuhaul.clock import SimulatedClock

    with pytest.raises(ValueError):
        SimulatedClock(SNAPSHOT_TS, speed=speed)
