"""The "Break it yourself" lab (round 3 WP3, D21): live guarded races on a throwaway copy.

The one rule that matters most: the lab never writes to the demo DB. Every test that runs the lab
checks the demo DB's watched row counts and a checksum of its full contents before and after.
Seed IDs: look-alikes SHPR001..SHPR050 copy SHP1012; the default slot is SLOT-JAI-048 (D4 13:00).
"""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from setuhaul import capacity
from setuhaul.clock import DEFAULT_TZ, SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.db import connect, prepare_working_db
from setuhaul.lab import runner as lab_runner
from setuhaul.lab.race import option_for
from setuhaul.lab.runner import (
    DEFAULT_SLOT,
    INVARIANT_NAMES,
    LabBusy,
    LabRunner,
    LabTimeout,
    LabUnavailable,
    run_lab,
)
from setuhaul.web.app import OPEN_PATHS, create_app

pytestmark = pytest.mark.integration

WATCHED = (
    "holds",
    "slot_claims",
    "appointments",
    "idempotency",
    "chat_messages",
    "thread_state",
    "handoffs",
)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return replace(
        Settings.from_env({}),
        working_db=tmp_path / "demo.sqlite",
        lab_scratch_dir=tmp_path / "scratch",
    )


@pytest.fixture
def demo_db(settings) -> Path:
    return prepare_working_db(settings)


def fingerprint(path: Path) -> dict[str, object]:
    """Watched row counts plus a SHA-256 of the whole DB's logical contents (every table, every
    row) and of the file bytes on disk. Opened read-only so the check itself cannot write."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in WATCHED}
        dump = hashlib.sha256("\n".join(conn.iterdump()).encode()).hexdigest()
    finally:
        conn.close()
    files = hashlib.sha256()
    for suffix in ("", "-wal"):
        f = Path(f"{path}{suffix}")
        if f.exists():
            files.update(f.read_bytes())
    return {"counts": counts, "dump_sha256": dump, "file_sha256": files.hexdigest()}


def scratch_leftovers(settings: Settings) -> list[Path]:
    d = settings.lab_scratch_dir
    return list(d.iterdir()) if d is not None and d.exists() else []


def assert_all_invariants_hold(result: dict) -> None:
    assert [i["name"] for i in result["invariants"]] == list(INVARIANT_NAMES)
    assert len(result["invariants"]) == 7
    assert all(i["ok"] and i["violations"] == [] for i in result["invariants"])
    assert result["conflicts"] == 0


# --------------------------------------------------------------------------- the runner


def test_fingerprint_detects_a_write_to_the_demo_db(demo_db, settings):
    """Negative control: the check the other tests rely on does notice a real booking."""
    before = fingerprint(demo_db)
    conn = connect(demo_db)
    try:
        opt = option_for(demo_db, "SHP1012", DEFAULT_SLOT, SNAPSHOT_TS, settings)
        clock = FixedClock(SNAPSHOT_TS)
        h = capacity.hold_option(
            conn, opt, key="neg-h", thread_id=None, clock=clock, settings=settings
        )
        capacity.confirm_hold(conn, h.hold_id or "", key="neg-c", clock=clock, settings=settings)
    finally:
        conn.close()
    after = fingerprint(demo_db)
    assert after["dump_sha256"] != before["dump_sha256"]
    assert after["counts"] != before["counts"]


def test_race_10_drivers_books_exactly_one_on_slot_jai_048(demo_db, settings):
    before = fingerprint(demo_db)
    r = run_lab(demo_db, "race", 10, SNAPSHOT_TS, settings)
    assert r["slot"] == {
        "slot_id": DEFAULT_SLOT,
        "dock_code": "D4",
        "start": "13:00",
        "preferred": True,
    }
    assert r["booked"] == 1 and r["told_booked"] == 1
    assert r["refused"] == 9 and r["refused_by_reason"] == {"TAKEN_BY_OTHER": 9}
    assert r["winner"] is not None and r["winner"].startswith("SHPR")
    assert r["errors"] == {} and r["timed_out"] is False
    assert_all_invariants_hold(r)
    assert r["scratch_deleted"] is True and scratch_leftovers(settings) == []
    assert fingerprint(demo_db) == before


def test_race_50_drivers_books_exactly_one(demo_db, settings):
    r = run_lab(demo_db, "race", 50, SNAPSHOT_TS, settings)
    assert r["booked"] == 1 and r["refused_by_reason"] == {"TAKEN_BY_OTHER": 49}
    assert len(r["lanes"]) == 50 and r["requests"] == 100
    assert_all_invariants_hold(r)


def test_duplicates_20_messages_create_one_hold_and_one_booking(demo_db, settings):
    """20x the same hold key + 1 resend under a new key (A20), then 20x the same confirm key."""
    before = fingerprint(demo_db)
    r = run_lab(demo_db, "duplicates", 20, SNAPSHOT_TS, settings)
    assert r["requests"] == 41
    assert r["holds_created"] == 1 and r["booked"] == 1
    assert r["distinct_hold_ids"] == 1 and r["distinct_appointment_ids"] == 1
    assert r["refused"] == 0 and r["repeats_absorbed"] == 39
    assert r["slot"]["slot_id"] == DEFAULT_SLOT
    assert_all_invariants_hold(r)
    assert scratch_leftovers(settings) == []
    assert fingerprint(demo_db) == before


def test_falls_back_to_first_free_slot_when_slot_jai_048_is_taken(demo_db, settings):
    """A live hold on SLOT-JAI-048 in the demo DB: the lab races for the earliest feasible slot."""
    conn = connect(demo_db)
    try:
        held = capacity.hold_option(
            conn,
            option_for(demo_db, "SHP1012", DEFAULT_SLOT, SNAPSHOT_TS, settings),
            key="test-take-048",
            thread_id=None,
            clock=FixedClock(SNAPSHOT_TS),
            settings=settings,
        )
    finally:
        conn.close()
    assert held.outcome.value == "HELD"
    before = fingerprint(demo_db)
    r = run_lab(demo_db, "race", 10, SNAPSHOT_TS, settings)
    assert r["slot"]["slot_id"] != DEFAULT_SLOT and r["slot"]["preferred"] is False
    assert r["booked"] == 1 and r["conflicts"] == 0
    assert fingerprint(demo_db) == before


def test_no_free_slot_left_is_refused_and_cleaned_up(demo_db, settings):
    late = datetime(2026, 8, 4, 23, 50, tzinfo=DEFAULT_TZ)
    with pytest.raises(LabUnavailable):
        run_lab(demo_db, "race", 10, late, settings)
    assert scratch_leftovers(settings) == []


def test_scratch_copy_deleted_even_when_the_run_fails(demo_db, settings, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("simulated failure mid-run")

    monkeypatch.setattr(lab_runner, "pick_option", boom)
    before = fingerprint(demo_db)
    with pytest.raises(RuntimeError, match="simulated"):
        run_lab(demo_db, "race", 10, SNAPSHOT_TS, settings)
    assert settings.lab_scratch_dir is not None and settings.lab_scratch_dir.exists()
    assert scratch_leftovers(settings) == []
    assert fingerprint(demo_db) == before


def test_driver_cap_and_mode_are_enforced(demo_db, settings):
    for bad in (51, 100, 1, 0):
        with pytest.raises(ValueError, match="drivers"):
            run_lab(demo_db, "race", bad, SNAPSHOT_TS, settings)
    with pytest.raises(ValueError, match="drivers must be between 2 and 20"):
        run_lab(demo_db, "race", 50, SNAPSHOT_TS, replace(settings, lab_max_drivers=20))
    with pytest.raises(ValueError, match="mode"):
        run_lab(demo_db, "unguarded", 10, SNAPSHOT_TS, settings)  # control arm not built
    assert scratch_leftovers(settings) == []  # refused before any copy is made


def test_lab_settings_defaults_and_hard_ceiling():
    s = Settings.from_env({})
    assert (s.lab_max_drivers, s.lab_timeout_seconds, s.lab_scratch_dir) == (50, 30, None)
    assert Settings.from_env({"SETUHAUL_LAB_MAX_DRIVERS": "20"}).lab_max_drivers == 20
    with pytest.raises(ValueError):
        Settings.from_env({"SETUHAUL_LAB_MAX_DRIVERS": "51"})


def test_timeout_interrupts_stuck_drivers(demo_db, settings, monkeypatch):
    """A driver stuck in SQL is interrupted at the timeout; the run reports it, books nothing."""

    def stuck(conn, option, **kw):
        conn.execute(
            "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT COUNT(*) FROM c"
        ).fetchone()
        raise AssertionError("never reached")

    monkeypatch.setattr(capacity, "hold_option", stuck)
    before = fingerprint(demo_db)
    started = time.perf_counter()
    r = run_lab(demo_db, "race", 10, SNAPSHOT_TS, replace(settings, lab_timeout_seconds=1))
    assert time.perf_counter() - started < 10
    assert r["timed_out"] is True and r["errors"] == {"interrupted": 10}
    assert r["booked"] == 0 and r["conflicts"] == 0
    assert scratch_leftovers(settings) == []
    assert fingerprint(demo_db) == before


def _blocking_run_lab(release: threading.Event):
    def fake(*a, **k):
        release.wait(20)
        return {"run_id": "LAB-FAKE"}

    return fake


def test_runner_timeout_raises_and_holds_the_lock_until_the_run_ends(
    demo_db, settings, monkeypatch
):
    release = threading.Event()
    monkeypatch.setattr(lab_runner, "run_lab", _blocking_run_lab(release))
    runner = LabRunner(
        demo_db, replace(settings, lab_timeout_seconds=1), FixedClock(SNAPSHOT_TS), grace_s=0.1
    )
    with pytest.raises(LabTimeout):
        runner.run("race", 10)
    assert runner.busy  # the overrunning run still owns the lab
    with pytest.raises(LabBusy):
        runner.run("race", 10)
    release.set()
    for _ in range(100):
        if not runner.busy:
            break
        time.sleep(0.02)
    assert not runner.busy


def test_runner_keeps_only_the_latest_result_in_memory(demo_db, settings):
    runner = LabRunner(demo_db, settings, FixedClock(SNAPSHOT_TS))
    assert runner.latest() is None
    first = runner.run("race", 10)
    second = runner.run("duplicates", 20)
    assert runner.latest() == second and first["run_id"] != second["run_id"]


# --------------------------------------------------------------------------- the HTTP API


def make_client(settings: Settings) -> TestClient:
    def no_llm(_s):
        raise AssertionError("the lab must never build an LLM client")

    return TestClient(create_app(settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=no_llm))


def test_post_race_10_books_one_and_leaves_the_demo_db_and_board_unchanged(settings):
    with make_client(settings) as c:
        board_before = c.get("/api/board").json()
        before = fingerprint(settings.working_db)
        res = c.post("/api/lab/race", json={"drivers": 10, "mode": "race"})
        assert res.status_code == 200
        r = res.json()
        assert r["booked"] == 1 and r["refused"] == 9 and r["conflicts"] == 0
        assert_all_invariants_hold(r)
        assert c.get("/api/lab/runs/latest").json() == r
        assert fingerprint(settings.working_db) == before
        assert c.get("/api/board").json() == board_before


def test_demo_db_row_counts_and_checksum_unchanged_after_every_mode(settings):
    with make_client(settings) as c:
        before = fingerprint(settings.working_db)
        for body in (
            {"drivers": 10, "mode": "race"},
            {"drivers": 50, "mode": "race"},
            {"drivers": 20, "mode": "duplicates"},
        ):
            res = c.post("/api/lab/race", json=body)
            assert res.status_code == 200, res.text
            assert res.json()["booked"] == 1 and res.json()["conflicts"] == 0
        assert fingerprint(settings.working_db) == before
    assert scratch_leftovers(settings) == []


def test_a_second_concurrent_run_gets_409(settings, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(lab_runner, "run_lab", _blocking_run_lab(release))
    with make_client(settings) as c:
        first: dict = {}
        t = threading.Thread(
            target=lambda: first.update(res=c.post("/api/lab/race", json={"drivers": 10}))
        )
        t.start()
        for _ in range(200):
            if c.app.state.lab.busy:
                break
            time.sleep(0.01)
        assert c.app.state.lab.busy
        second = c.post("/api/lab/race", json={"drivers": 50})
        assert second.status_code == 409
        release.set()
        t.join(10)
        assert first["res"].status_code == 200


def test_http_driver_cap_and_mode(settings):
    with make_client(settings) as c:
        for body in (
            {"drivers": 51},
            {"drivers": 100},
            {"drivers": 5},
            {"drivers": 10, "mode": "unguarded"},
        ):
            assert c.post("/api/lab/race", json=body).status_code == 422, body
    capped = replace(settings, lab_max_drivers=20)
    with make_client(capped) as c:
        res = c.post("/api/lab/race", json={"drivers": 50})
        assert res.status_code == 422 and "between 2 and 20" in res.json()["detail"]


def test_http_504_when_a_run_overruns(settings, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(lab_runner, "run_lab", _blocking_run_lab(release))
    monkeypatch.setattr(lab_runner, "TIMEOUT_GRACE_S", 0.1)
    with make_client(replace(settings, lab_timeout_seconds=1)) as c:
        assert c.post("/api/lab/race", json={"drivers": 10}).status_code == 504
        release.set()


def test_latest_is_404_before_any_run(settings):
    with make_client(settings) as c:
        assert c.get("/api/lab/runs/latest").status_code == 404


def test_lab_page_is_served_calm_and_gated(settings):
    with make_client(settings) as c:
        page = c.get("/lab")
        assert page.status_code == 200
        html = page.text
        assert '<link rel="stylesheet" href="/static/calm.css">' in html
        assert "/static/js/lab.js" in html
        for href in ("/board", "/stage", "/chat", "/analytics", "/lab", "/whatif"):
            assert f'href="{href}"' in html
        assert c.get("/static/js/lab.js").status_code == 200
    gated = replace(settings, demo_passcode="dock-demo")
    with make_client(gated) as c:
        assert c.post("/api/lab/race", json={"drivers": 10}).status_code == 401
        assert c.get("/api/lab/runs/latest").status_code == 401
        assert c.get("/lab", follow_redirects=False).headers["location"] == "/login"
    assert frozenset({"/login", "/healthz"}) == OPEN_PATHS
