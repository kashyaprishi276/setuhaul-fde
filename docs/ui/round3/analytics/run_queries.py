"""Run every `-- name:` block in queries.sql and write query-results.txt next to it.

Research helper for the round 3 analytics mockups; not part of src/. Builds two throwaway DBs
under var/ (never touches data/setuhaul.sqlite):
  var/r3.sqlite      seed only
  var/r3-svc.sqlite  seed + src/setuhaul/migrations/*.sql (the service's own tables)
Blocks tagged [svc] run on the second one. Usage: python3 docs/ui/round3/analytics/run_queries.py
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SEED = ROOT / "data" / "setuhaul_schema_and_seed.sql"
MIGRATIONS = sorted((ROOT / "src" / "setuhaul" / "migrations").glob("*.sql"))


def build(path: Path, with_service: bool) -> sqlite3.Connection:
    path.parent.mkdir(exist_ok=True)
    path.unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SEED.read_text())
    if with_service:
        for m in MIGRATIONS:
            conn.executescript(m.read_text())
    conn.commit()
    return conn


def blocks(sql: str) -> list[tuple[str, str, str]]:
    out = []
    for chunk in re.split(r"^-- name: ", sql, flags=re.M)[1:]:
        header, _, body = chunk.partition("\n")
        name = header.split()[0]
        tags = header[len(name) :].strip()
        out.append((name, tags, body.strip()))
    return out


def table(cur: sqlite3.Cursor) -> str:
    cols = [d[0] for d in cur.description]
    rows = [[("" if v is None else str(v)) for v in r] for r in cur.fetchall()]
    if not rows:
        return "  (0 rows)"
    widths = [max(len(c), *(len(r[i]) for r in rows)) for i, c in enumerate(cols)]
    line = lambda vals: "  " + "  ".join(v.ljust(w) for v, w in zip(vals, widths, strict=True))  # noqa: E731
    return "\n".join([line(cols), line(["-" * w for w in widths]), *map(line, rows)])


def main() -> None:
    seed = build(ROOT / "var" / "r3.sqlite", with_service=False)
    svc = build(ROOT / "var" / "r3-svc.sqlite", with_service=True)
    parts = ["# Results of queries.sql on the 4 Aug 2026 seed (clock 10:15).\n"]
    for name, tags, body in blocks((HERE / "queries.sql").read_text()):
        conn = svc if "svc" in tags else seed
        body_sql = "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("--"))
        parts.append(f"== {name} {tags}".rstrip())
        parts.append(table(conn.execute(body_sql)))
        parts.append("")
    (HERE / "query-results.txt").write_text("\n".join(parts))


if __name__ == "__main__":
    main()
