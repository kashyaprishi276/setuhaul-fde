"""Build the seed DB from the committed .sql with Python's sqlite3 (no sqlite3 CLI needed).

Used by the Docker image; `make db` does the same with the CLI. Usage:
    python scripts/build_db.py data/setuhaul_schema_and_seed.sql data/setuhaul.sqlite
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def build(sql_path: Path, db_path: Path) -> None:
    tmp = db_path.with_suffix(db_path.suffix + ".tmp")
    tmp.unlink(missing_ok=True)
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript(sql_path.read_text())
    finally:
        conn.close()
    tmp.replace(db_path)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: build_db.py <seed.sql> <out.sqlite>")
    build(Path(sys.argv[1]), Path(sys.argv[2]))
