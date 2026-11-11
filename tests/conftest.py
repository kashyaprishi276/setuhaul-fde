import sqlite3
from collections.abc import Iterator
from dataclasses import replace

import pytest

from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.db import working_connection


@pytest.fixture
def clock() -> FixedClock:
    """Deterministic clock pinned to the seed snapshot time."""
    return FixedClock(SNAPSHOT_TS)


@pytest.fixture
def working_db(tmp_path) -> Iterator[sqlite3.Connection]:
    """Fresh, isolated working copy of the seed DB per test."""
    settings = replace(Settings.from_env(), working_db=tmp_path / "working.sqlite")
    conn = working_connection(settings)
    try:
        yield conn
    finally:
        conn.close()
