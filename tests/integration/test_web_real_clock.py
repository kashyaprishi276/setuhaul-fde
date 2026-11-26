"""D23 in the hosted app: the real clock, the working copy moved to today, Reset and the fallback.

The app is driven with a FixedClock on Sat 28 Nov 2026 (the demo day) where a test needs a known
"today"; one test uses the real SystemClock. Seed IDs: DRV006/SHP1006 (THR001), DRV013/SHP1013,
SLOT-JAI-019 (D2 12:00), SLOT-JAI-048 (the lab's slot, D4 13:00).
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest
from starlette.testclient import TestClient

from setuhaul import demo_time
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import DEFAULT_TZ, SNAPSHOT_TS, FixedClock, SystemClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ToolChoice
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

TARGET = date(2026, 11, 28)
NOW = datetime.combine(TARGET, time(10, 15), DEFAULT_TZ)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def client(settings, clock=None, llm=None) -> TestClient:
    return TestClient(create_app(settings, clock=clock, llm_factory=lambda _s: llm or FakeLLM()))


def slot(board: dict, slot_id: str) -> dict:
    return next(s for s in board["slots"] if s["slot_id"] == slot_id)


def as_snapshot_day(body: dict) -> dict:
    """The JSON with every date moved back by the shift (28 Nov -> 4 Aug, 25 Nov -> 1 Aug)."""
    days = timedelta(days=demo_time.day_offset(TARGET))

    def back(m: re.Match) -> str:
        return (date.fromisoformat(m.group(0)) - days).isoformat()

    return json.loads(re.sub(r"\d{4}-\d{2}-\d{2}", back, json.dumps(body)))


# --------------------------------------------------------------------------- system mode


def test_healthz_reports_the_clock_mode_and_data_day(settings):
    with client(settings, FixedClock(NOW)) as c:
        body = c.get("/healthz").json()
    assert body["now"].startswith("2026-11-28T10:15")
    assert body["time_mode"] == "system" and body["data_date"] == "2026-11-28"


def test_default_clock_is_the_real_system_clock(settings):
    with client(settings) as c:
        body = c.get("/healthz").json()
        start = slot(c.get("/api/board").json(), "SLOT-JAI-019")["start"]
    real = SystemClock(DEFAULT_TZ).now()
    assert abs(datetime.fromisoformat(body["now"]) - real) < timedelta(seconds=30)
    assert body["data_date"] == real.date().isoformat()
    assert start.startswith(f"{real.date().isoformat()}T12:00")


@pytest.mark.parametrize(
    "path",
    [
        "/api/board",
        "/api/feasibility?shipment_id=SHP1006",
        "/api/feasibility?shipment_id=SHP1013&eta=11:30",
        "/api/analytics/overview",
        "/api/timeline?shipment_id=SHP1006",
    ],
)
def test_screens_on_the_shifted_day_match_the_snapshot(tmp_path, settings, path):
    """Board, X-Ray lens, what-if, analytics and timeline at 28 Nov 10:15 on the moved copy say
    exactly what they said at 4 Aug 10:15 on the seed: only the date differs."""
    with client(settings, FixedClock(NOW)) as c:
        moved = c.get(path)
    snap_settings = replace(settings, working_db=tmp_path / "snap.sqlite")
    with client(snap_settings, FixedClock(SNAPSHOT_TS)) as c:
        seed = c.get(path)
    assert moved.status_code == seed.status_code == 200, moved.text
    assert without_recorded(as_snapshot_day(moved.json())) == without_recorded(seed.json())


def without_recorded(body: dict) -> dict:
    """Analytics also quotes recorded runs (eval/results), stamped when they ran: not seed time."""
    body.pop("recorded", None)
    for m in body.get("metrics", {}).values():
        if m.get("kind") == "recorded":
            m.pop("label_kind", None)
    return body


def test_reset_moves_the_copy_to_the_new_day(settings):
    clock = FixedClock(NOW)
    with client(settings, clock) as c:
        assert slot(c.get("/api/board").json(), "SLOT-JAI-019")["start"].startswith("2026-11-28")
        clock.advance(timedelta(days=1))
        body = c.post("/api/reset").json()
        assert body["data_date"] == "2026-11-29" and body["now"].startswith("2026-11-29T10:15")
        assert slot(c.get("/api/board").json(), "SLOT-JAI-019")["start"] == (
            "2026-11-29T12:00:00+05:30"
        )


def test_day_rollover_rebuilds_the_copy_without_a_reset(settings):
    """The machine stays up overnight: the first request after midnight (the health check) moves
    the copy to the new day, so Saturday morning never starts on Friday's slots."""
    clock = FixedClock(datetime.combine(TARGET, time(23, 59), DEFAULT_TZ))
    with client(settings, clock) as c:
        assert c.get("/healthz").json()["data_date"] == "2026-11-28"
        clock.advance(timedelta(minutes=2))  # 00:01 on the 29th
        assert c.get("/healthz").json()["data_date"] == "2026-11-29"
        start = slot(c.get("/api/board").json(), "SLOT-JAI-019")["start"]
    assert start == "2026-11-29T12:00:00+05:30"


def test_drv006_gets_options_and_books_on_the_shifted_day(settings):
    # DRV006 / SHP1006 (THR001): "Traffic after Shahpura. Reaching around 11:20. Any slot after
    # 12?" said at 10:15 on the demo day, then "1", then "yes".
    llm = FakeLLM(
        facts=[
            DriverFacts(
                eta_time="11:20",
                vague_time=True,
                delay_reason="TRAFFIC",
                earliest_wanted="12:00",
                intent="ASK_OPTIONS",
            ),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
            DriverFacts(intent="CONFIRM"),
        ],
        choices=[
            ToolChoice(action="identify_shipment"),
            ToolChoice(action="search_options"),
            ToolChoice(action="hold_option", arguments={"option": 1}),
            ToolChoice(action="confirm_hold"),
        ],
    )
    with client(settings, FixedClock(NOW), llm) as c:

        def say(text: str, mid: str) -> dict:
            r = c.post(
                "/api/chat", json={"driver_id": "DRV006", "text": text, "client_msg_id": mid}
            )
            assert r.status_code == 200, r.text
            return r.json()

        assert say("Traffic after Shahpura. Reaching around 11:20.", "m-real-1")["state"] == (
            "OPTIONS_SHOWN"
        )
        assert say("1", "m-real-2")["state"] == "HELD"
        assert say("yes", "m-real-3")["state"] == "CONFIRMED"
        booked = slot(c.get("/api/board").json(), "SLOT-JAI-019")
    assert (booked["state"], booked["shipment_id"]) == ("BOOKED", "SHP1006")
    assert booked["start"] == "2026-11-28T12:00:00+05:30"


def test_lab_races_on_the_shifted_copy_at_the_clock_time(settings):
    with client(settings, FixedClock(NOW)) as c:
        r = c.post("/api/lab/race", json={"drivers": 10, "mode": "race"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["booked"] == 1 and body["slot"]["slot_id"] == "SLOT-JAI-048"
    assert body["as_of"].startswith("2026-11-28T10:15")


# --------------------------------------------------------------------------- snapshot fallback


def test_snapshot_mode_behaves_exactly_as_before(settings):
    snap = replace(settings, demo_time_mode="snapshot")
    with client(snap) as c:  # no injected clock: the simulated 4 Aug 10:15 clock
        body = c.get("/healthz").json()
        assert body["time_mode"] == "snapshot" and body["data_date"] == "2026-08-04"
        now = datetime.fromisoformat(body["now"])
        assert SNAPSHOT_TS <= now < SNAPSHOT_TS + timedelta(minutes=1)
        assert slot(c.get("/api/board").json(), "SLOT-JAI-019")["start"] == (
            "2026-08-04T12:00:00+05:30"
        )
        reset = c.post("/api/reset").json()
        assert reset["data_date"] == "2026-08-04"
        assert (
            SNAPSHOT_TS <= datetime.fromisoformat(reset["now"]) < SNAPSHOT_TS + timedelta(seconds=5)
        )


def test_snapshot_mode_ignores_an_injected_clock_date(settings):
    """snapshot mode never moves the data, whatever the clock says."""
    snap = replace(settings, demo_time_mode="snapshot")
    clock = FixedClock(NOW)
    with client(snap, clock) as c:
        clock.advance(timedelta(days=1))
        assert c.get("/healthz").json()["data_date"] == "2026-08-04"
        assert slot(c.get("/api/board").json(), "SLOT-JAI-019")["start"].startswith("2026-08-04")
