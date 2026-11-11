from pathlib import Path

import pytest

from setuhaul.config import REPO_ROOT, Settings

pytestmark = pytest.mark.unit


def test_defaults_without_env():
    s = Settings.from_env({})
    assert s.seed_db == REPO_ROOT / "data" / "setuhaul.sqlite"
    assert s.working_db == REPO_ROOT / "var" / "working.sqlite"
    assert s.timezone == "Asia/Kolkata"
    assert s.hold_ttl_seconds == 300
    assert s.llm_model


def test_env_overrides_apply(tmp_path):
    s = Settings.from_env(
        {
            "SETUHAUL_WORKING_DB": str(tmp_path / "w.sqlite"),
            "SETUHAUL_SEED_DB": "data/other.sqlite",
            "SETUHAUL_TIMEZONE": "UTC",
            "SETUHAUL_HOLD_TTL_SECONDS": "120",
            "SETUHAUL_LLM_MODEL": "some-model",
        }
    )
    assert s.working_db == tmp_path / "w.sqlite"
    assert s.seed_db == REPO_ROOT / Path("data/other.sqlite")
    assert s.timezone == "UTC"
    assert s.hold_ttl_seconds == 120
    assert s.llm_model == "some-model"


@pytest.mark.parametrize("bad", ["0", "-5", "abc", ""])
def test_bad_ttl_rejected(bad):
    with pytest.raises(ValueError):
        Settings.from_env({"SETUHAUL_HOLD_TTL_SECONDS": bad})


def test_bad_timezone_rejected():
    with pytest.raises(ValueError):
        Settings.from_env({"SETUHAUL_TIMEZONE": "Mars/Olympus"})
