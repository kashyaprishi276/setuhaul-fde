import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from setuhaul.config import Settings

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "profile_db.py"
COMMITTED = REPO / "audit" / "profile.md"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def fresh_profile(tmp_path) -> tuple[str, Path]:
    """Run the profiler on the seed DB (read-only) and return (report, seed path)."""
    seed = Settings.from_env().seed_db
    out = tmp_path / "profile.md"
    rel = seed.relative_to(REPO) if seed.is_relative_to(REPO) else seed
    subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(rel), "--out", str(out)],
        cwd=REPO,
        check=True,
    )
    return out.read_text(encoding="utf-8"), seed


def test_profile_covers_all_18_tables(fresh_profile):
    report, _ = fresh_profile
    sections = [ln[3:] for ln in report.splitlines() if ln.startswith("## ")]
    assert len(sections) == 18
    assert "Tables: **18**" in report
    assert "| appointment_slots | 106 | 8 |" in report  # brief p6: 106 slots


def test_profile_does_not_modify_seed(tmp_path):
    seed = Settings.from_env().seed_db
    before = (_sha256(seed), seed.stat().st_mtime_ns)
    subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(seed), "--out", str(tmp_path / "p.md")],
        cwd=REPO,
        check=True,
    )
    assert (_sha256(seed), seed.stat().st_mtime_ns) == before


def test_committed_profile_is_up_to_date(fresh_profile):
    report, _ = fresh_profile
    assert COMMITTED.read_text(encoding="utf-8") == report, "run `make profile`"


def test_profile_refuses_missing_db(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(tmp_path / "nope.sqlite")],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert not (tmp_path / "nope.sqlite").exists()  # read-only open must not create it
