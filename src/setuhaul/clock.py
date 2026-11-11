"""The only source of "now" in the codebase. Inject a Clock; never call datetime.now() elsewhere."""

from __future__ import annotations

from datetime import datetime, timedelta, tzinfo
from typing import Protocol
from zoneinfo import ZoneInfo

DEFAULT_TZ = ZoneInfo("Asia/Kolkata")

# TODO(audit): seed has no metadata table; only the SQL header comment gives the date
# ("Operational snapshot: 2026-08-04, Asia/Kolkata"). Derive the time-of-day in the audit.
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
