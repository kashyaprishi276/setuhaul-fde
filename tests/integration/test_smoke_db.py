import pytest

from setuhaul.config import Settings
from setuhaul.db import make_working_copy

pytestmark = pytest.mark.integration

EXPECTED_VIEWS = {
    "v_latest_eta",
    "v_slot_availability",
    "v_inbound_operational_state",
    "v_current_facility_queue",
}


# Tables the service adds to the working copy (src/setuhaul/migrations/); the seed has 18 others.
SERVICE_TABLES = {
    "schema_migrations",
    "slot_claims",
    "holds",
    "idempotency",
    "thread_state",
    "handoffs",
    "shipment_events",  # migrations/003 (D25)
    "case_actions",  # migrations/004 (D26)
    "case_resolutions",  # migrations/004 (D26)
}


def test_working_db_has_18_seed_tables(working_db):
    names = {
        r["name"]
        for r in working_db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    assert len(names - SERVICE_TABLES) == 18
    assert SERVICE_TABLES <= names


def test_working_db_has_the_4_views(working_db):
    names = {
        r["name"] for r in working_db.execute("SELECT name FROM sqlite_master WHERE type='view'")
    }
    assert names == EXPECTED_VIEWS


def test_foreign_keys_enabled(working_db):
    assert working_db.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_working_copy_does_not_touch_seed(tmp_path):
    settings = Settings.from_env()
    before = settings.seed_db.stat()
    dst = make_working_copy(settings.seed_db, tmp_path / "working.sqlite")
    after = settings.seed_db.stat()
    assert dst.exists()
    assert (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)


def test_default_working_copy_lands_in_var():
    settings = Settings.from_env({})
    dst = make_working_copy(settings.seed_db, settings.working_db)
    assert dst == settings.working_db
    assert dst.parent.name == "var"
    assert dst.exists()
