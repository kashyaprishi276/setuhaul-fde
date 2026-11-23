"""The scenario runner itself, against the faked Track A world. End-to-end runs over the real
modules live in tests/scenarios/ (skipped until Track A merges)."""

import pytest
import trackb_fakes as fakes

from setuhaul import scenarios
from setuhaul.clock import SNAPSHOT_TS
from setuhaul.contracts import HoldOutcome

pytestmark = pytest.mark.integration

NOON = SNAPSHOT_TS.replace(hour=12, minute=0)
ONE = SNAPSHOT_TS.replace(hour=13, minute=0)


@pytest.fixture
def world(monkeypatch, working_db):
    return fakes.install_world(monkeypatch)


def sc(turns, **kw):
    return scenarios.Scenario.model_validate(
        {"id": "T", "level": "L0", "title": "t", "turns": turns, **kw}
    )


def test_every_scenario_file_parses_and_cites_real_seed_ids(working_db):
    files = sorted(scenarios.SCENARIO_DIR.glob("L*/*.yaml"))
    assert {p.parent.name for p in files} == {"L1", "L2", "L3", "L4", "L5", "L6"}
    covered = set()
    for path in files:
        s = scenarios.load(path)
        covered |= set(s.brief_items)
        for sid in s.seed_ids:
            table, col = {
                "SHP": ("shipments", "shipment_id"),
                "THR": ("chat_threads", "thread_id"),
                "DRV": ("drivers", "driver_id"),
                "APT": ("appointments", "appointment_id"),
                "OM0": ("operational_messages", "operational_message_id"),
                "RUL": ("facility_rules", "rule_id"),
                "DEV": ("dock_status_events", "dock_event_id"),
            }[sid[:3]]
            assert working_db.execute(
                f"SELECT 1 FROM {table} WHERE {col} = ?", (sid,)
            ).fetchone(), f"{path.name}: {sid}"
    assert covered >= {1, 2, 3, 4, 5, 6}  # brief p. 5 items 1–6


def test_runner_passes_a_good_conversation_and_writes_transcript(world, working_db, settings):
    world.options = [fakes.option("X", "D4", NOON), fakes.option("X", "D1", ONE)]
    s = sc(
        [
            {
                "thread": "THR011",
                "driver": "DRV001",
                "text": "What slots after 1 PM?",
                "facts": {"eta_time": "12:45", "intent": "ASK_OPTIONS"},
                "choices": [{"action": "identify_shipment"}, {"action": "search_options"}],
                "expect": {"state": "OPTIONS_SHOWN", "min_options": 2, "hold": False},
            },
            {
                "thread": "THR011",
                "driver": "DRV001",
                "text": "2",
                "facts": {"intent": "CHOOSE_OPTION", "chosen_option": 2},
                "choices": [{"action": "hold_option", "arguments": {"option": 2}}],
                "expect": {"state": "HELD", "hold": True, "reply_contains": ["D1", "13:00"]},
            },
        ]
    )
    res = scenarios.run_scenario(s, working_db, settings)
    assert res.passed, res
    md = scenarios.transcript(s, res)
    assert "PASS" in md and "Dock D1 at 13:00" in md


def test_runner_reports_failed_expectations(world, working_db, settings):
    world.options = [fakes.option("X", "D4", NOON)]
    s = sc(
        [
            {
                "thread": "THR011",
                "driver": "DRV001",
                "text": "slots?",
                "facts": {"intent": "ASK_OPTIONS"},
                "choices": [{"action": "identify_shipment"}, {"action": "search_options"}],
                "expect": {"state": "CONFIRMED", "reply_contains": ["D9"]},
            }
        ]
    )
    res = scenarios.run_scenario(s, working_db, settings)
    assert not res.passed
    assert any("state" in f for f in res.turns[0].failures)
    assert any("D9" in f for f in res.turns[0].failures)


def test_same_slot_as_forces_competition(world, working_db, settings):
    world.options = [fakes.option("X", "D4", NOON), fakes.option("X", "D1", ONE)]
    world.hold_outcomes = [HoldOutcome.HELD, HoldOutcome.TAKEN_BY_OTHER]
    base = {"facts": {"eta_time": "11:20", "intent": "ASK_OPTIONS"}}
    s = sc(
        [
            {
                "thread": "THR003",
                "driver": "DRV013",
                "text": "slots?",
                **base,
                "choices": [{"action": "identify_shipment"}, {"action": "search_options"}],
            },
            {
                "thread": "THR011",
                "driver": "DRV001",
                "text": "slots please",
                **base,
                "choices": [{"action": "identify_shipment"}, {"action": "search_options"}],
            },
            {
                "thread": "THR003",
                "driver": "DRV013",
                "text": "2",
                "facts": {"intent": "CHOOSE_OPTION", "chosen_option": 2},
                "choices": [{"action": "hold_option", "arguments": {"option": 2}}],
                "expect": {"state": "HELD"},
            },
            {
                "thread": "THR011",
                "driver": "DRV001",
                "text": "same one",
                "facts": {"intent": "CHOOSE_OPTION", "chosen_option": 1},
                "choices": [
                    {"action": "hold_option", "same_slot_as": {"thread": "THR003", "option": 2}},
                    {"action": "reply"},
                ],
                "expect": {"hold": False, "reply_contains": ["another truck"]},
            },
        ]
    )
    res = scenarios.run_scenario(s, working_db, settings)
    assert res.passed, res
    assert world.hold_calls[-1].endswith("SLOT-D1-1300")  # THR011 aimed at THR003's slot


def test_outage_event_inserts_a_breakdown_on_the_option_dock(world, working_db, settings):
    world.options = [fakes.option("X", "D4", NOON)]
    s = sc(
        [
            {
                "thread": "THR011",
                "driver": "DRV001",
                "text": "slots?",
                "facts": {"intent": "ASK_OPTIONS"},
                "choices": [{"action": "identify_shipment"}, {"action": "search_options"}],
            },
            {
                "thread": "THR011",
                "driver": "DRV001",
                "text": "ok",
                "before": [{"kind": "outage", "thread": "THR011", "option": 1}],
                "facts": {"intent": "OTHER"},
                "choices": [{"action": "reply"}],
            },
        ]
    )
    scenarios.run_scenario(s, working_db, settings)
    row = working_db.execute(
        "SELECT dock_id, event_type FROM dock_status_events WHERE dock_event_id LIKE 'SCN-%'"
    ).fetchone()
    assert tuple(row) == ("DOCK-JAI-D4", "BREAKDOWN")


def test_invariants_catch_a_double_claim(working_db):
    from setuhaul.db import transaction

    slot, apt = working_db.execute(
        "SELECT slot_id, appointment_id FROM slot_claims WHERE claim_status='ACTIVE' LIMIT 1"
    ).fetchone()
    with transaction(working_db):
        working_db.execute("DROP INDEX ux_active_claim_per_slot")
        working_db.execute(
            "INSERT INTO slot_claims (claim_id, slot_id, shipment_id, claim_kind, claim_status, "
            "appointment_id, created_at, updated_at) VALUES ('X', ?, 'SHP1001', 'BOOKING', "
            "'ACTIVE', ?, 'n', 'n')",
            (slot, apt),
        )
    assert any("2 active claims" in f for f in scenarios.invariants(working_db))


def test_clean_seed_has_no_invariant_failures(working_db):
    assert scenarios.invariants(working_db) == []
