"""Every audit query returns exactly the rows its header documents, on a working copy.

Each audit/Axx_*.sql file starts with a comment header (Issue, Why it matters, Decisions,
Seed IDs, Severity, Impact, Impact reason, Basis, Basis note, Expect). Clean checks
(audit/Cxx_*.sql) need only Issue and Expect. `Expect` lists the first-column values of
the result, or `none`.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

AUDIT = Path(__file__).resolve().parents[2] / "audit"
ISSUE_FILES = sorted(AUDIT.glob("A[0-9][0-9]_*.sql"))
CHECK_FILES = sorted(AUDIT.glob("C[0-9][0-9]_*.sql"))

SEVERITIES = {"blocks booking", "wrong promise", "unsafe failure", "cosmetic"}
IMPACTS = {"handle in code", "flag to client", "seed artifact"}
BASES = {"fact", "interpretation"}
ISSUE_FIELDS = (
    "Issue",
    "Why it matters",
    "Decisions",
    "Seed IDs",
    "Severity",
    "Impact",
    "Impact reason",
    "Basis",
    "Expect",
)
# The main-cluster end derived in A01. Every time-dependent query must use this same literal.
ASOF = "2026-08-04T10:15:00+05:30"

FIELD = re.compile(r"^--\s([A-Z][A-Za-z ]*?):\s?(.*)$")
CONTINUATION = re.compile(r"^--\s{2,}(\S.*)$")


def parse_header(path: Path) -> dict[str, str]:
    """Read the leading `-- Key: value` block; indented `--   more` lines continue a value."""
    fields: dict[str, str] = {}
    key: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("--"):
            break
        if m := FIELD.match(line):
            key = m.group(1)
            assert key not in fields, f"{path.name}: duplicate header field {key!r}"
            fields[key] = m.group(2).strip()
        elif (m := CONTINUATION.match(line)) and key is not None:
            fields[key] = f"{fields[key]} {m.group(1).strip()}".strip()
    return fields


def split_list(value: str) -> list[str]:
    return [] if value.strip().lower() == "none" else [v.strip() for v in value.split(",")]


def ids(paths: list[Path]) -> list[str]:
    return [p.stem for p in paths]


@pytest.fixture
def ro_db(working_db: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """The per-test working copy, switched to query-only as a runtime write guard."""
    working_db.execute("PRAGMA query_only = ON")
    yield working_db


@pytest.fixture(scope="module")
def seed_primary_keys() -> set[str]:
    """Every primary-key value in the seed, so header Seed IDs can be traced to real rows."""
    from setuhaul.config import Settings

    seed = Settings.from_env().seed_db
    conn = sqlite3.connect(f"{seed.resolve().as_uri()}?mode=ro", uri=True)
    try:
        keys: set[str] = set()
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for t in tables:
            for col in conn.execute(f'PRAGMA table_info("{t}")'):
                if col[5]:  # pk
                    keys.update(str(v) for (v,) in conn.execute(f'SELECT "{col[1]}" FROM "{t}"'))
        return keys
    finally:
        conn.close()


# --- structure ---------------------------------------------------------------------------


def test_issue_files_exist_and_are_numbered_contiguously():
    numbers = [int(p.name[1:3]) for p in ISSUE_FILES]
    assert numbers, "no audit/Axx_*.sql files"
    assert numbers == list(range(1, len(numbers) + 1)), numbers


@pytest.mark.parametrize("path", ISSUE_FILES, ids=ids(ISSUE_FILES))
def test_issue_header_is_complete(path: Path, seed_primary_keys: set[str]):
    h = parse_header(path)
    missing = [f for f in ISSUE_FIELDS if not h.get(f)]
    assert not missing, f"{path.name}: missing header fields {missing}"

    assert h["Severity"] in SEVERITIES, h["Severity"]
    assert h["Impact"] in IMPACTS, h["Impact"]
    assert h["Basis"] in BASES, h["Basis"]
    if h["Basis"] == "interpretation":
        assert h.get("Basis note"), f"{path.name}: an interpretation needs a Basis note"

    decisions = [int(d) for d in split_list(h["Decisions"])]
    assert decisions and all(1 <= d <= 13 for d in decisions), decisions

    unknown = [s for s in split_list(h["Seed IDs"]) if s not in seed_primary_keys]
    assert not unknown, f"{path.name}: Seed IDs not found in the seed: {unknown}"
    assert "TBD" not in h["Expect"]


@pytest.mark.parametrize("path", CHECK_FILES, ids=ids(CHECK_FILES))
def test_check_header_is_complete(path: Path):
    h = parse_header(path)
    assert h.get("Issue") and h.get("Expect"), f"{path.name}: needs Issue and Expect"


# --- results -----------------------------------------------------------------------------


@pytest.mark.parametrize("path", ISSUE_FILES + CHECK_FILES, ids=ids(ISSUE_FILES + CHECK_FILES))
def test_query_returns_documented_rows(path: Path, ro_db: sqlite3.Connection):
    expected = split_list(parse_header(path)["Expect"])
    rows = ro_db.execute(path.read_text(encoding="utf-8")).fetchall()
    got = [str(r[0]) for r in rows]
    assert sorted(got) == sorted(expected), f"{path.name}: got {got}"


def test_a01_derives_the_shared_asof(ro_db: sqlite3.Connection):
    sql = (AUDIT / "A01_snapshot_time_clusters.sql").read_text(encoding="utf-8")
    ends = {r["main_cluster_end"] for r in ro_db.execute(sql)}
    assert ends == {ASOF}


@pytest.mark.parametrize("path", ISSUE_FILES + CHECK_FILES, ids=ids(ISSUE_FILES + CHECK_FILES))
def test_time_dependent_queries_use_the_derived_asof(path: Path):
    text = path.read_text(encoding="utf-8")
    if "asof(ts)" not in text:
        return
    literals = set(re.findall(r"asof\(ts\) AS \(SELECT '([^']+)'\)", text))
    assert literals == {ASOF}, f"{path.name}: as-of literal {literals}"


def test_query_only_guard_rejects_writes(ro_db: sqlite3.Connection):
    with pytest.raises(sqlite3.OperationalError):
        ro_db.execute("DELETE FROM appointments")
