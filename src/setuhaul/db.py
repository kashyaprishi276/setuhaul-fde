"""Working-copy setup, migrations, connections and write transactions.

The seed DB is only ever opened read-only. Every write goes to a working copy, inside
`transaction()`, which takes SQLite's write lock up front (BEGIN IMMEDIATE) so a read-then-write
inside it cannot race another writer (CLAUDE.md rule 4).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from setuhaul.config import Settings

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
# How long a connection waits for another writer's lock before raising "database is locked".
BUSY_TIMEOUT_MS = 5000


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
    """Open `path` with Row results, foreign keys enforced and a busy timeout.

    The connection is in autocommit mode: nothing is wrapped in an implicit transaction, so every
    write must go through `transaction()`.
    """
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        conn.close()
        raise RuntimeError("SQLite build does not support foreign key enforcement")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE … COMMIT, or ROLLBACK if the block raises."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def applied_migrations(conn: sqlite3.Connection) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations "
        "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    return [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]


def apply_migrations(conn: sqlite3.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply every `NNN_*.sql` in `directory` not yet applied, each in its own transaction.

    Returns the versions applied by this call. Safe to call repeatedly.
    """
    done = set(applied_migrations(conn))
    applied: list[str] = []
    for path in sorted(directory.glob("[0-9][0-9][0-9]_*.sql")):
        version = path.stem
        if version in done:
            continue
        script = path.read_text()
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in _split_sql(script):
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
        applied.append(version)
    return applied


def _split_sql(script: str) -> list[str]:
    """Split a migration into complete statements (sqlite3.complete_statement decides)."""
    statements: list[str] = []
    buf = ""
    for line in script.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            if buf.strip():
                statements.append(buf.strip())
            buf = ""
    if buf.strip() and not all(
        ln.strip().startswith("--") or not ln.strip() for ln in buf.splitlines()
    ):
        raise ValueError(f"Incomplete SQL statement at end of migration: {buf[:80]!r}")
    return statements


def prepare_working_db(settings: Settings, dst: Path | None = None) -> Path:
    """Fresh working copy of the seed at `dst` (default settings.working_db), migrated, in WAL."""
    path = make_working_copy(settings.seed_db, dst or settings.working_db)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        apply_migrations(conn)
    finally:
        conn.close()
    return path


def working_connection(settings: Settings | None = None) -> sqlite3.Connection:
    """Fresh migrated copy of the seed DB at settings.working_db, opened via `connect`."""
    s = settings or Settings.from_env()
    return connect(prepare_working_db(s))
