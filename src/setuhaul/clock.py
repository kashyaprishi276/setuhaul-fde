"""The only source of "now" in the codebase. Inject a Clock; never call datetime.now() elsewhere."""

from __future__ import annotations

from datetime import datetime, timedelta, tzinfo
from typing import Protocol
from zoneinfo import ZoneInfo

DEFAULT_TZ = ZoneInfo("Asia/Kolkata")

# TODO(decision-register): pick the scenario clock. The audit found no single snapshot time
# (audit/A01_snapshot_time_clusters.sql). Observed events on 4 Aug form a main cluster
# 04:00-10:15 (131 events, last: THR012 closed 10:15) plus two later clusters: 12:20-12:35
# (SHP1015 departs, APT1018 NO_SHOW) and 16:24-16:30 (THR005 reefer case). Any one "now" makes
# part of the data wrong, so this stays at midnight until the decision is registered. The
# audit judges staleness at 10:15; the L6 ladder walk uses 16:30.
SNAPSHOT_TS = datetime(2026, 8, 4, 0, 0, tzinfo=DEFAULT_TZ)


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
