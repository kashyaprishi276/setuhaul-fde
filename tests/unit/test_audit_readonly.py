"""Static guard: nothing under audit/ may contain a write statement.

Audit queries are evidence, so they must be read-only. `make audit` also opens the DB with
`sqlite3 -readonly`, and test_audit.py runs with `PRAGMA query_only=ON`. This test is the
static layer that catches a write before it is ever executed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

AUDIT_DIR = Path(__file__).resolve().parents[2] / "audit"
GENERATED_DIR = AUDIT_DIR / "out"  # git-ignored query results, not source
ALLOWED_SUFFIXES = {".sql", ".md"}
ALLOWED_NAMES = {".gitkeep"}

READ_STARTS = {"SELECT", "WITH"}
# Keywords that write, change the schema, change connection state or touch other files.
WRITE_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "REPLACE",
    "UPSERT",
    "CREATE",
    "DROP",
    "ALTER",
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "VACUUM",
    "REINDEX",
    "ANALYZE",
    "BEGIN",
    "COMMIT",
    "ROLLBACK",
    "SAVEPOINT",
    "RELEASE",
}
# Functions that write to disk or load code (sqlite3 CLI and core). replace() is a harmless
# string function, so REPLACE is allowed only when it is called as a function.
WRITE_FUNCTIONS = {"WRITEFILE", "EDIT", "LOAD_EXTENSION"}
CALLABLE_KEYWORDS = {"REPLACE"}

# Statement-shaped text anywhere in a file, comments and prose included.
STATEMENT_LIKE = re.compile(
    r"\b(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|REPLACE\s+INTO|UPDATE\s+\S+\s+SET|DELETE\s+FROM"
    r"|CREATE\s+(?:UNIQUE\s+|TEMP\s+|TEMPORARY\s+|VIRTUAL\s+)?(?:TABLE|INDEX|VIEW|TRIGGER)"
    r"|DROP\s+(?:TABLE|INDEX|VIEW|TRIGGER)|ALTER\s+TABLE|(?:ATTACH|DETACH)\s+DATABASE"
    r"|VACUUM\s+INTO)\b",
    re.IGNORECASE,
)
SQL_FENCE = re.compile(r"```sql\s*\n(.*?)```", re.IGNORECASE | re.DOTALL)
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\S")


def strip_sql(sql: str, *, keep_comments: bool = False) -> str:
    """Replace comments with whitespace and literals/quoted identifiers with placeholders.

    Newlines are kept so line-based checks (dot-commands) still see the original lines.
    With keep_comments=True only literals are replaced, so comments can still be scanned.
    """
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            stop = n if end == -1 else end
            if keep_comments:
                out.append(sql[i:stop])
            i = stop
        elif sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            stop = n if end == -1 else end + 2
            if keep_comments:
                out.append(sql[i:stop])
                i = stop
                continue
            out.append("\n" * sql.count("\n", i, stop) or " ")
            i = stop
        elif ch in "'\"`[":
            close = "]" if ch == "[" else ch
            j = i + 1
            while j < n:
                if sql[j] == close:
                    if close != "]" and j + 1 < n and sql[j + 1] == close:
                        j += 2  # doubled quote is an escape
                        continue
                    break
                j += 1
            out.append(" '' " if ch == "'" else " _ident_ ")
            i = j + 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def find_write_violations(sql: str) -> list[str]:
    """Return human-readable reasons why `sql` is not purely read-only (empty if it is)."""
    # Statement-shaped text is checked in code *and* comments, but not inside string literals.
    scanned = strip_sql(sql, keep_comments=True)
    problems = [f"statement-like text: {m.group(0)!r}" for m in STATEMENT_LIKE.finditer(scanned)]
    code = strip_sql(sql)

    for line in code.splitlines():
        if line.lstrip().startswith("."):
            problems.append(f"sqlite3 dot-command: {line.strip()!r}")

    tokens = TOKEN.findall(
        "\n".join(ln for ln in code.splitlines() if not ln.lstrip().startswith("."))
    )
    statements: list[list[str]] = [[]]
    for tok in tokens:
        if tok == ";":
            statements.append([])
        else:
            statements[-1].append(tok)

    for stmt in (s for s in statements if s):
        first = stmt[0].upper()
        if first not in READ_STARTS:
            problems.append(f"statement starts with {stmt[0]!r}, not SELECT/WITH")
        for idx, tok in enumerate(stmt):
            word = tok.upper()
            is_call = idx + 1 < len(stmt) and stmt[idx + 1] == "("
            if word in CALLABLE_KEYWORDS and is_call:
                continue
            if word in WRITE_KEYWORDS or (word in WRITE_FUNCTIONS and is_call):
                problems.append(f"write keyword {tok!r}")
    return problems


def audit_files() -> list[Path]:
    return sorted(p for p in AUDIT_DIR.rglob("*") if p.is_file() and GENERATED_DIR not in p.parents)


# --- the guard itself --------------------------------------------------------------------


def test_audit_dir_exists():
    assert AUDIT_DIR.is_dir()


@pytest.mark.parametrize("path", audit_files(), ids=lambda p: str(p.relative_to(AUDIT_DIR)))
def test_audit_file_has_no_write_statement(path: Path):
    assert path.suffix in ALLOWED_SUFFIXES or path.name in ALLOWED_NAMES, (
        f"{path.name}: only .sql and .md files belong in audit/"
    )
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".sql":
        problems = find_write_violations(text)
    elif path.suffix == ".md":
        problems = [f"statement-like text: {m.group(0)!r}" for m in STATEMENT_LIKE.finditer(text)]
        for block in SQL_FENCE.findall(text):
            problems += find_write_violations(block)
    else:
        problems = []
    assert problems == [], f"{path.relative_to(AUDIT_DIR)}: {problems}"


# --- self-tests: the detector catches writes and lets reads through ------------------------

WRITES = [
    "INSERT INTO appointments VALUES (1)",
    "insert or ignore into t values (1)",
    "UPDATE appointments SET is_current = 0",
    "DELETE FROM appointments",
    "REPLACE INTO t VALUES (1)",
    "WITH x AS (SELECT 1) DELETE FROM t",
    "WITH x AS (SELECT 1) INSERT INTO t SELECT * FROM x",
    "SELECT 1; DROP TABLE appointments",
    "/* harmless? */ DROP TABLE t",
    "CREATE TEMP TABLE t AS SELECT 1",
    "create view v as select 1",
    "ALTER TABLE t ADD COLUMN c",
    "ATTACH DATABASE 'x.db' AS x",
    "PRAGMA foreign_keys = OFF",
    "VACUUM INTO 'copy.db'",
    "BEGIN; SELECT 1; COMMIT",
    ".shell rm -rf /",
    ".output audit/out/x.csv\nSELECT 1",
    "SELECT writefile('x.txt', 'data')",
    "SELECT load_extension('evil')",
    "SELECT 1 -- fine\n; UPDATE t SET a = 1",
    "SELECT 1 -- then DELETE FROM appointments",
    "SELECT 1 /* CREATE INDEX ix ON t(a) */",
]

READS = [
    "SELECT 1",
    "select * from appointments where appointment_status = 'CANCELLED'",
    "WITH a AS (SELECT 1 AS x) SELECT x FROM a",
    "SELECT 'DROP TABLE appointments' AS harmless_text",
    "SELECT replace(slot_id, 'SLOT-', '') FROM appointment_slots",
    "-- this comment mentions delete and update as words\nSELECT 1",
    'SELECT "updated_at", [delete] FROM t',
    "SELECT updated_at, created_at FROM shipments;",
    "SELECT 1;\n\n",
    "SELECT 'it''s -- not a comment', 'DELETE FROM x' FROM t",
]


@pytest.mark.parametrize("sql", WRITES)
def test_detector_flags_writes(sql: str):
    assert find_write_violations(sql), sql


@pytest.mark.parametrize("sql", READS)
def test_detector_allows_reads(sql: str):
    assert find_write_violations(sql) == [], sql


def test_markdown_sql_fence_is_checked():
    md = "Some prose.\n\n```sql\nSELECT 1;\nDELETE FROM t;\n```\n"
    assert any(find_write_violations(b) for b in SQL_FENCE.findall(md))


def test_markdown_prose_with_statement_is_flagged():
    assert STATEMENT_LIKE.search("Run `UPDATE appointments SET is_current = 0` to fix it.")
    assert not STATEMENT_LIKE.search("SQLite accepts an insert of an overlapping slot.")
