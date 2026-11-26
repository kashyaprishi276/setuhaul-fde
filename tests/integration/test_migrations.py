"""Migrations on the working copy: idempotent, never touch seed rows, backfill seed bookings."""

import sqlite3
from dataclasses import replace

import pytest

from setuhaul.config import Settings
from setuhaul.db import applied_migrations, apply_migrations, connect, transaction

pytestmark = pytest.mark.integration

LIVE = ("PENDING_CONFIRMATION", "CONFIRMED", "IN_PROGRESS")


def test_migrations_recorded(working_db):
    assert applied_migrations(working_db) == [
        "001_capacity",
        "002_seed_overrun_claims",
        "003_shipment_events",
        "004_case_actions",
    ]


def test_reapplying_is_a_no_op(working_db):
    assert apply_migrations(working_db) == []
    (n,) = working_db.execute("SELECT COUNT(*) FROM slot_claims").fetchone()
    assert n == 15  # 14 booked slots + SHP1009's overrun into D4 12:00 (002)


def test_backfill_claims_every_live_seed_appointment(working_db):
    # 11 CONFIRMED + 2 PENDING_CONFIRMATION + 1 IN_PROGRESS in the seed.
    live = working_db.execute(
        f"SELECT appointment_id, slot_id FROM appointments "
        f"WHERE appointment_status IN ({','.join('?' * len(LIVE))})",
        LIVE,
    ).fetchall()
    claims = working_db.execute(
        "SELECT appointment_id, slot_id FROM slot_claims "
        "WHERE claim_status = 'ACTIVE' AND claim_kind = 'BOOKING' AND seq = 0"
    ).fetchall()
    assert len(live) == 14
    assert {tuple(r) for r in claims} == {tuple(r) for r in live}


def test_backfill_does_not_claim_overrun_slots(working_db):
    # A13: SHP1014 needs 75 min on D1 11:00, but D1 12:00 belongs to SHP1017. Only booked slots
    # are claimed, so the seed's own overrun conflict stays visible to feasibility.
    rows = working_db.execute(
        "SELECT shipment_id FROM slot_claims WHERE shipment_id IN ('SHP1014','SHP1017')"
    ).fetchall()
    assert sorted(r[0] for r in rows) == ["SHP1014", "SHP1017"]


def test_one_active_claim_per_slot_is_enforced(working_db):
    slot_id, appointment_id = working_db.execute(
        "SELECT slot_id, appointment_id FROM slot_claims WHERE claim_status='ACTIVE' LIMIT 1"
    ).fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(working_db):
            working_db.execute(
                "INSERT INTO slot_claims (claim_id, slot_id, shipment_id, claim_kind, "
                "claim_status, appointment_id, created_at, updated_at) "
                "VALUES ('CLM-X', ?, 'SHP1001', 'BOOKING', 'ACTIVE', ?, 'now', 'now')",
                (slot_id, appointment_id),
            )


def test_transaction_rolls_back_on_error(working_db):
    with pytest.raises(RuntimeError):
        with transaction(working_db):
            working_db.execute("UPDATE slot_claims SET claim_status = 'ENDED'")
            raise RuntimeError("boom")
    (n,) = working_db.execute(
        "SELECT COUNT(*) FROM slot_claims WHERE claim_status = 'ACTIVE'"
    ).fetchone()
    assert n == 15


def test_transaction_takes_the_write_lock_up_front(tmp_path):
    from setuhaul.db import prepare_working_db

    path = prepare_working_db(replace(Settings.from_env()), tmp_path / "w.sqlite")
    a, b = connect(path), connect(path)
    b.execute("PRAGMA busy_timeout = 0")
    try:
        with transaction(a):
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                b.execute("BEGIN IMMEDIATE")
    finally:
        a.close()
        b.close()


def test_working_copy_is_wal(working_db):
    assert working_db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_seed_overrun_claims_next_free_slot(working_db):
    # 002 (D11): APT1009 (SHP1009, 75 min) on D4 11:00 also claims D4 12:00, which is free.
    # SHP1014 (D1 11:00 → D1 12:00, SHP1017's), SHP1002 (D2 08:00 → SHP1004's 09:00) and SHP1005
    # (D3 09:00 → D3 10:00, blocked by the breakdown) claim nothing extra.
    rows = working_db.execute(
        "SELECT c.shipment_id, d.dock_code, substr(sl.slot_start_ts, 12, 5) FROM slot_claims c "
        "JOIN appointment_slots sl USING (slot_id) JOIN docks d ON d.dock_id = sl.dock_id "
        "WHERE c.seq = 1"
    ).fetchall()
    assert [tuple(r) for r in rows] == [("SHP1009", "D4", "12:00")]
