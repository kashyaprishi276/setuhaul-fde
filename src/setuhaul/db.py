"""Working-copy setup and connections. The seed DB is only ever opened read-only."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from setuhaul.config import Settings


def make_working_copy(src: Path, dst: Path) -> Path:
    """Copy the seed DB at `src` to `dst`, replacing any previous working copy."""
    if not src.exists():
        raise FileNotFoundError(f"Seed DB not found at {src}; run `make db` first.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{dst}{suffix}").unlink(missing_ok=True)

    source = sqlite3.connect(f"{src.resolve().as_uri()}?mode=ro", uri=True)
    try:
        target = sqlite3.connect(dst)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    return dst


def connect(path: Path) -> sqlite3.Connection:
    """Open `path` with Row results and foreign keys enforced."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        conn.close()
        raise RuntimeError("SQLite build does not support foreign key enforcement")
    return conn


def working_connection(settings: Settings | None = None) -> sqlite3.Connection:
    """Fresh copy of the seed DB at settings.working_db, opened via `connect`."""
    s = settings or Settings.from_env()
    return connect(make_working_copy(s.seed_db, s.working_db))
