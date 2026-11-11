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


def test_a30_counts_only_an_active_after_hours_contact(working_db: sqlite3.Connection):
    """A30 is defined by an absence, so prove it on a working copy: an inactive night contact
    for Jaipur (CON901) does not clear it; an active one (CON900) does."""
    sql = (AUDIT / "A30_no_after_hours_owner.sql").read_text(encoding="utf-8")
    insert = "INSERT INTO facility_contacts VALUES (?, 'FAC-JAI-01', ?, 'Test Person', ?, ?, ?)"

    assert [r[0] for r in working_db.execute(sql)] == ["FAC-JAI-01"]
    working_db.execute(insert, ("CON901", "NIGHT_SHIFT_COORDINATOR", None, "+91-0", 0))
    assert [r[0] for r in working_db.execute(sql)] == ["FAC-JAI-01"]
    working_db.execute(insert, ("CON900", "AFTER_HOURS_MANAGER", "ah@test.example", "+91-1", 1))
    assert working_db.execute(sql).fetchall() == []


def test_query_only_guard_rejects_writes(ro_db: sqlite3.Connection):
    with pytest.raises(sqlite3.OperationalError):
        ro_db.execute("DELETE FROM appointments")


# --- findings.md agrees with the query headers ---------------------------------------------

FINDINGS = AUDIT / "findings.md"
FINDING_ROW = re.compile(r"^\| (A\d\d) \| ")


def findings_rows() -> dict[str, list[str]]:
    """Map finding ID -> its table cells (ID, Issue, Evidence, Rows, Severity, Impact, Basis,
    Decisions)."""
    rows: dict[str, list[str]] = {}
    for line in FINDINGS.read_text(encoding="utf-8").splitlines():
        if m := FINDING_ROW.match(line):
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
            assert len(cells) == 8, f"findings.md row {m.group(1)} has {len(cells)} cells"
            assert m.group(1) not in rows, f"findings.md lists {m.group(1)} twice"
            rows[m.group(1)] = cells
    return rows


def test_findings_lists_every_issue_file_once():
    assert set(findings_rows()) == {p.name[:3] for p in ISSUE_FILES}


@pytest.mark.parametrize("path", ISSUE_FILES, ids=ids(ISSUE_FILES))
def test_findings_row_matches_header(path: Path):
    h = parse_header(path)
    _id, issue, evidence, nrows, severity, impact, basis, decisions = findings_rows()[path.name[:3]]
    assert issue
    assert f"({path.name})" in evidence
    assert int(nrows) == len(split_list(h["Expect"]))
    assert severity == h["Severity"]
    assert impact == f"{h['Impact']}: {h['Impact reason']}"
    expected_basis = h["Basis"]
    if h["Basis"] == "interpretation":
        expected_basis += f": {h['Basis note']}"
    assert basis == expected_basis
    assert split_list(decisions) == split_list(h["Decisions"])


def test_findings_has_a_top_5_summary():
    text = FINDINGS.read_text(encoding="utf-8")
    assert text.index("## Top 5 findings") < text.index("## Findings")
    section = text.split("## Top 5 findings", 1)[1].split("\n## ", 1)[0]
    items = re.findall(r"^(\d)\. \*\*", section, flags=re.MULTILINE)
    assert items == ["1", "2", "3", "4", "5"]
    cited = set(re.findall(r"\((A\d\d)_", section))
    assert cited and cited <= {p.name[:3] for p in ISSUE_FILES}


def test_findings_mentions_every_check_and_ladder_file():
    text = FINDINGS.read_text(encoding="utf-8")
    for p in CHECK_FILES + LADDER_FILES:
        assert p.name in text, p.name


# --- ladder walk -----------------------------------------------------------------------------

LADDER_FILES = sorted((AUDIT / "ladder").glob("L[0-9]_*.sql"))


def test_ladder_has_seven_levels():
    assert [p.name[:2] for p in LADDER_FILES] == [f"L{i}" for i in range(1, 8)]


@pytest.mark.parametrize("path", LADDER_FILES, ids=ids(LADDER_FILES))
def test_ladder_walk_covers_its_seed_ids(path: Path, ro_db: sqlite3.Connection):
    h = parse_header(path)
    for field in ("Level", "Situation", "Seed IDs", "As of", "What it proves", "Related findings"):
        assert h.get(field), f"{path.name}: missing {field}"
    level = h["Level"].split()[0]
    assert level == path.name[:2]

    cur = ro_db.execute(path.read_text(encoding="utf-8"))
    assert [d[0] for d in cur.description] == ["level", "seed_id", "fact", "value"]
    rows = cur.fetchall()
    assert rows and {r["level"] for r in rows} == {level}
    assert all(r["value"] is not None for r in rows), "a fact with no value hides missing data"
    missing = set(split_list(h["Seed IDs"])) - {r["seed_id"] for r in rows}
    assert not missing, f"{path.name}: no rows for {missing}"

    related = set(split_list(h["Related findings"]))
    assert related <= {p.name[:3] for p in ISSUE_FILES}
