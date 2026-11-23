"""The only source of "now" in the codebase. Inject a Clock; never call datetime.now() elsewhere."""

from __future__ import annotations

from datetime import datetime, timedelta, tzinfo
from typing import Protocol
from zoneinfo import ZoneInfo

DEFAULT_TZ = ZoneInfo("Asia/Kolkata")

# Scenario clock (decision register D0). The audit found no single snapshot time
# (audit/A01_snapshot_time_clusters.sql): the main cluster of events on 4 Aug ends at 10:15
# (THR012 closed), with later clusters at 12:20-12:35 and 16:24-16:30 (the THR005 reefer case).
# "Now" is 10:15, where the audit judges staleness; the L6 evening scenario runs at 16:30.
SNAPSHOT_TS = datetime(2026, 8, 4, 10, 15, tzinfo=DEFAULT_TZ)
EVENING_TS = datetime(2026, 8, 4, 16, 30, tzinfo=DEFAULT_TZ)


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def __init__(self, tz: tzinfo = DEFAULT_TZ) -> None:
        self.tz = tz

    def now(self) -> datetime:
        return datetime.now(self.tz)


class FixedClock:
    def __init__(self, dt: datetime) -> None:
        if dt.tzinfo is None or dt.utcoffset() is None:
            raise ValueError("FixedClock requires a timezone-aware datetime")
        self._dt = dt

    def now(self) -> datetime:
        return self._dt

    def advance(self, delta: timedelta) -> None:
        self._dt = self._dt + delta


class SimulatedClock:
    """Starts at `start` and moves forward with real time (times `speed`). For the hosted demo:
    the seed is a 4 Aug snapshot, so "now" must start there and still let holds expire."""

    def __init__(self, start: datetime, speed: float = 1.0, base: Clock | None = None) -> None:
        if start.tzinfo is None or start.utcoffset() is None:
            raise ValueError("SimulatedClock requires a timezone-aware start")
        if speed <= 0:
            raise ValueError("speed must be positive")
        self._start = start
        self._speed = speed
        self._base = base or SystemClock(start.tzinfo)
        self._origin = self._base.now()

    def now(self) -> datetime:
        return self._start + (self._base.now() - self._origin) * self._speed

    def reset(self, start: datetime | None = None) -> None:
        """Restart from `start` (default: the original start), e.g. after a demo reset."""
        if start is not None:
            self._start = start
        self._origin = self._base.now()
