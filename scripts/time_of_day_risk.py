"""D23 time-of-day risk: how much of the seed situation is still live on the real clock, by hour.

Read-only on the seed; every copy goes to a temp directory. No LLM: driver facts are given, and
options come from `tools.search_options`, exactly as the conversation loop calls it.

For each hour H (08:00-21:00) on a target date, and two ways to move the seed:
  day   every date moved by whole days to the target date; now = H:00 (what D23 ships)
  hour  moved by whole days AND (H - 10) hours, so the snapshot's 10:15 lands at H:15; facility
        hours (open/close times, LAST_NEW_START_TIME) are times of day and stay put
it reports FEASIBLE slots for SHP1006, SHP1013 and SHP1015 in three ways a driver can talk:
  db     no message: the ETA code already has (latest update or plan; stale -> from now, LOW)
  rel    a message with the seed's lead time kept: DRV006 "reaching <now+65m>, any slot after
         <now+105m>", DRV013 "late, reaching <now+45m>" (vague), DRV015 "ETA <now+2h>"
  fixed  the UI's canned texts as typed: 11:20 / after 12, 11:00, 6:30 (18:30)
which shipment DRV006's message resolves to when it names no destination (DRV006 also drives
SHP1021 to Gurugram, ETA 14:00), and whether the L4 race is still contested: a slot shown to
BOTH DRV006 and DRV013 (the two-tab race books it for one and refuses the other), with the `rel`
messages and with both drivers giving the same ETA (now + 60 min). "slots outside hours"
counts slot rows that start before opening or end after closing (or cross midnight).

Usage: PYTHONPATH=src python scripts/time_of_day_risk.py [YYYY-MM-DD]   (default 2026-11-28)
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

from setuhaul import db, demo_time, repo, tools
from setuhaul.agent import extraction
from setuhaul.clock import DEFAULT_TZ, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, Verdict
from setuhaul.domain import eta, feasibility
from setuhaul.tools.base import ToolContext

HOURS = range(8, 22)


def _hour_shift(conn: sqlite3.Connection, hours: int) -> None:
    """Measurement only (not shipped): move every registered timestamp by `hours`."""
    if not hours:
        return

    def move(v: str | None, h: int) -> str | None:
        if v is None:
            return None
        return (datetime.fromisoformat(v) + timedelta(hours=h)).isoformat()

    conn.create_function("_mv", 2, move)
    far = 24 * 3650  # two passes, via a far-off date, so UNIQUE(dock, start, end) never collides
    with db.transaction(conn):
        for step in (hours + far, -far):
            for table, cols in demo_time.TIMESTAMP_COLUMNS.items():
                sets = ", ".join(f'"{c}" = _mv("{c}", {step})' for c in cols)
                conn.execute(f'UPDATE "{table}" SET {sets}')


def _copy(settings: Settings, dst: Path, days: int, hours: int) -> sqlite3.Connection:
    path = db.prepare_working_db(settings, dst)
    conn = db.connect(path)
    demo_time.shift_dates(conn, days)
    _hour_shift(conn, hours)
    return conn


def _hhmm(dt: datetime) -> str:
    return f"{dt:%H:%M}"


def _search(conn, now, s, sid, facts):
    ctx = ToolContext(conn=conn, clock=FixedClock(now), settings=s)
    out = tools.search_options(
        ctx,
        tools.SearchInput(
            shipment_id=sid,
            facts=facts,
            earliest_wanted=extraction.to_local_datetime(
                facts.earliest_wanted if facts else None, now
            ),
        ),
        key=f"tod-{sid}-{now.isoformat()}-{facts.model_dump_json() if facts else ''}",
    )
    return out


def _feasible(conn, now, s, sid, facts) -> int:
    """Every FEASIBLE start slot after the driver's filters (search caps what it shows)."""
    sc = repo.load_shipment_context(conn, sid)
    est = eta.estimate_eta(sc, facts, repo.latest_eta_update(conn, sid), now, s)
    snap = repo.load_facility_snapshot(conn, sc.facility_id, now)
    ev = feasibility.evaluate_options(sc, est, snap, now, s)
    if facts and facts.earliest_wanted:
        ew = extraction.to_local_datetime(facts.earliest_wanted, now)
        ev = [o for o in ev if o.slot_start >= ew]
    return sum(o.verdict is Verdict.FEASIBLE for o in ev)


def _identify(conn, now, s, eta_hhmm: str) -> str:
    """Which shipment DRV006's message resolves to with no destination word (DRV006 also has
    SHP1021 for Gurugram, ETA 14:00; D15 narrows by a stated ETA within 60 min)."""
    ctx = ToolContext(conn=conn, clock=FixedClock(now), settings=s)
    out = tools.identify_shipment(
        ctx,
        tools.IdentifyInput(
            driver_id="DRV006",
            text="Traffic after Shahpura. Any slot?",
            eta_at=extraction.to_local_datetime(eta_hhmm, now),
        ),
        key=f"tod-id-{now.isoformat()}-{eta_hhmm}",
    )
    return out.shipment.shipment_id if out.status == "RESOLVED" else out.status


def _overlap(conn, now, s, f6, f13) -> str:
    """Slots shown to BOTH DRV006 and DRV013 (what the two-tab race can contest)."""
    a = [o.slot_ids[0] for o in _search(conn, now, s, "SHP1006", f6).options]
    b = {o.slot_ids[0] for o in _search(conn, now, s, "SHP1013", f13).options}
    both = [x for x in a if x in b]
    return f"{both[0]}" + (f" +{len(both) - 1}" if len(both) > 1 else "") if both else "none"


def _facts(now: datetime, kind: str) -> dict[str, DriverFacts | None]:
    if kind == "db":
        return {"SHP1006": None, "SHP1013": None, "SHP1015": None}
    if kind == "rel":
        return {
            "SHP1006": DriverFacts(
                eta_time=_hhmm(now + timedelta(minutes=65)),
                vague_time=True,
                delay_reason="TRAFFIC",
                earliest_wanted=_hhmm(now + timedelta(minutes=105)),
            ),
            "SHP1013": DriverFacts(
                eta_time=_hhmm(now + timedelta(minutes=45)), delay_minutes=60, vague_time=True
            ),
            "SHP1015": DriverFacts(
                eta_time=_hhmm(now + timedelta(hours=2)), delay_reason="TRAFFIC"
            ),
        }
    return {
        "SHP1006": DriverFacts(
            eta_time="11:20", vague_time=True, delay_reason="TRAFFIC", earliest_wanted="12:00"
        ),
        "SHP1013": DriverFacts(eta_time="11:00", delay_minutes=60, vague_time=True),
        "SHP1015": DriverFacts(eta_time="18:30", delay_reason="TRAFFIC"),
    }


def _outside_hours(conn: sqlite3.Connection, day: date) -> int:
    n = 0
    for r in conn.execute(
        "SELECT s.slot_start_ts, s.slot_end_ts, f.open_time, f.close_time FROM appointment_slots s"
        " JOIN facilities f ON f.facility_id = s.facility_id"
    ):
        a, b = datetime.fromisoformat(r[0]), datetime.fromisoformat(r[1])
        op = datetime.combine(a.date(), time.fromisoformat(r[2]), a.tzinfo)
        cl = datetime.combine(a.date(), time.fromisoformat(r[3]), a.tzinfo)
        if a.date() != day or b.date() != day and b.time() != time(0) or a < op or b > cl:
            n += 1
    return n


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


def main(target: date) -> None:
    base = Settings.from_env({})
    days = demo_time.day_offset(target)
    _out(f"target {target} (offset {days:+d} days); FEASIBLE slots per shipment (db/rel/fixed)")
    _out(
        "| shift | now | SHP1006 | SHP1013 | SHP1015 | race: shown to both (rel) "
        "| race: shown to both (same ETA now+60) | DRV006 resolves to (rel, no 'Jaipur') "
        "| slot rows outside facility hours |"
    )
    _out("|---|---|---|---|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as tmp:
        for mode in ("day", "hour"):
            for h in HOURS:
                hours = 0 if mode == "day" else h - 10
                now = datetime.combine(target, time(h, 0 if mode == "day" else 15), DEFAULT_TZ)
                s = replace(base, working_db=Path(tmp) / f"{mode}-{h}.sqlite")
                conn = _copy(s, s.working_db, days, hours)
                try:
                    cells = {
                        (sid, kind): _feasible(conn, now, s, sid, f)
                        for kind in ("db", "rel", "fixed")
                        for sid, f in _facts(now, kind).items()
                    }
                    rel = _facts(now, "rel")
                    same = DriverFacts(eta_time=_hhmm(now + timedelta(minutes=60)))
                    race_rel = _overlap(conn, now, s, rel["SHP1006"], rel["SHP1013"])
                    race_same = _overlap(conn, now, s, same, same)
                    who = _identify(conn, now, s, rel["SHP1006"].eta_time)
                    outside = _outside_hours(conn, target)
                finally:
                    conn.close()
                row = " | ".join(
                    "/".join(str(cells[(sid, k)]) for k in ("db", "rel", "fixed"))
                    for sid in ("SHP1006", "SHP1013", "SHP1015")
                )
                _out(
                    f"| {mode} | {now:%H:%M} | {row} | {race_rel} | {race_same} | {who} "
                    f"| {outside} |"
                )


if __name__ == "__main__":
    main(date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 11, 28))
