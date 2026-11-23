"""Fixtures for the integrity proof (decision 13).

Each run gets a fresh copy of one migrated template DB; each racing thread opens its own
connection to it. After every run the invariants in `capacity.integrity_violations` must be empty.

Env (test harness only, not app config):
  SETUHAUL_INTEGRITY_RUNS   runs per race type (default 10; `make integrity` uses 100)
  SETUHAUL_WRITE_INTEGRITY  "1" writes eval/results/integrity.json at the end of the session
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from race_kit import RESULTS, RUNS, WRITE, Report

from setuhaul.clock import SystemClock
from setuhaul.config import Settings
from setuhaul.db import connect, make_working_copy, prepare_working_db


@pytest.fixture(scope="session")
def integrity_report() -> Iterator[Report]:
    report = Report()
    yield report
    if WRITE and report.races:
        RESULTS.parent.mkdir(parents=True, exist_ok=True)
        races = {
            name: {
                **r,
                "outcomes": dict(sorted(r["outcomes"].items())),
                "seconds": round(r["seconds"], 2),
            }
            for name, r in sorted(report.races.items())
        }
        payload = {
            "generated_at": SystemClock().now().isoformat(timespec="seconds"),
            "runs_per_race": RUNS,
            "total_runs": sum(r["runs"] for r in races.values()),
            "total_conflicts": sum(r["conflicts"] for r in races.values()),
            "invariants": [
                "at most one ACTIVE claim per slot",
                "every ACTIVE booking claim has a live appointment",
                "every live appointment claims its slot",
                "at most one live appointment per slot (seed index)",
                "at most one current live appointment per shipment (seed index)",
                "at most one ACTIVE hold per shipment",
                "no ACTIVE hold claim under a non-ACTIVE hold",
            ],
            "races": races,
        }
        RESULTS.write_text(json.dumps(payload, indent=2) + "\n")


@pytest.fixture(scope="session")
def template_db(tmp_path_factory) -> Path:
    """A migrated working copy with synthetic look-alike shipments for the races.

    SHPR001..SHPR060 copy SHP1012 (8,000 kg, 45 min, standard). SHPM001 copies SHP1009 but at
    20,000 kg / 75 min (a two-slot unload, I5)."""
    path = prepare_working_db(
        Settings.from_env(), tmp_path_factory.mktemp("integrity") / "t.sqlite"
    )
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        for n in range(1, 61):
            sid = f"SHPR{n:03d}"
            conn.execute(
                "INSERT INTO shipments SELECT ?, ?, carrier_id, driver_id, vehicle_id, origin_name,"
                " origin_city, destination_facility_id, customer_name, product_category,"
                " load_weight_kg, pallet_count, required_dock_type, temperature_control_required,"
                " priority_code, planned_departure_ts, actual_departure_ts, original_eta_ts,"
                " latest_eta_ts, expected_unload_min, current_status, created_at, updated_at"
                " FROM shipments WHERE shipment_id = 'SHP1012'",
                (sid, f"ORD-RACE-{n:03d}"),
            )
        conn.execute(
            "INSERT INTO shipments SELECT 'SHPM001', 'ORD-RACE-M01', carrier_id, driver_id,"
            " vehicle_id, origin_name, origin_city, destination_facility_id, customer_name,"
            " product_category, 20000, pallet_count, required_dock_type,"
            " temperature_control_required, priority_code, planned_departure_ts,"
            " actual_departure_ts, original_eta_ts, '2026-08-04T11:10:00+05:30', 75,"
            " current_status, created_at, updated_at FROM shipments WHERE shipment_id = 'SHP1009'"
        )
        conn.execute("COMMIT")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    return path


@pytest.fixture
def fresh_db(template_db, tmp_path) -> Callable[[int], Path]:
    """Factory: a new copy of the template for run `i`."""

    def make(i: int) -> Path:
        dst = make_working_copy(template_db, tmp_path / f"run{i}.sqlite")
        c = connect(dst)
        try:
            c.execute("PRAGMA journal_mode = WAL")
        finally:
            c.close()
        return dst

    return make
