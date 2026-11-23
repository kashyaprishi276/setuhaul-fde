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


def test_operational_defaults():
    s = Settings.from_env({})
    assert s.llm_model == "claude-opus-5-5"
    assert s.llm_effort == "medium"
    assert s.gate_to_dock_min == 10
    assert s.dock_turnover_min == 0  # I4: the slot grid argues against a buffer (STATUS.md)
    assert (s.eta_buffer_high_min, s.eta_buffer_medium_min, s.eta_buffer_low_min) == (0, 15, 30)
    assert s.max_turns_per_session == 30
    assert s.demo_passcode is None


def test_operational_overrides():
    s = Settings.from_env(
        {
            "SETUHAUL_GATE_TO_DOCK_MIN": "5",
            "SETUHAUL_DOCK_TURNOVER_MIN": "10",
            "SETUHAUL_ETA_BUFFER_LOW_MIN": "45",
            "SETUHAUL_LLM_EFFORT": "high",
            "SETUHAUL_DEMO_PASSCODE": "letmein",
            "SETUHAUL_MAX_TURNS_PER_SESSION": "12",
        }
    )
    assert s.gate_to_dock_min == 5
    assert s.dock_turnover_min == 10
    assert s.eta_buffer_low_min == 45
    assert s.llm_effort == "high"
    assert s.demo_passcode == "letmein"
    assert s.max_turns_per_session == 12


@pytest.mark.parametrize(
    "var",
    [
        "SETUHAUL_GATE_TO_DOCK_MIN",
        "SETUHAUL_DOCK_TURNOVER_MIN",
        "SETUHAUL_ETA_BUFFER_HIGH_MIN",
        "SETUHAUL_ETA_BUFFER_MEDIUM_MIN",
        "SETUHAUL_ETA_BUFFER_LOW_MIN",
    ],
)
@pytest.mark.parametrize("bad", ["-1", "abc", ""])
def test_bad_minutes_rejected(var, bad):
    with pytest.raises(ValueError):
        Settings.from_env({var: bad})


@pytest.mark.parametrize("bad", ["0", "-3", "x"])
def test_bad_turn_cap_rejected(bad):
    with pytest.raises(ValueError):
        Settings.from_env({"SETUHAUL_MAX_TURNS_PER_SESSION": bad})


def test_bad_effort_rejected():
    with pytest.raises(ValueError):
        Settings.from_env({"SETUHAUL_LLM_EFFORT": "extreme"})


def test_empty_passcode_means_none():
    assert Settings.from_env({"SETUHAUL_DEMO_PASSCODE": ""}).demo_passcode is None


def test_web_port_from_host_env():
    assert Settings.from_env({}).web_port == 8000
    assert Settings.from_env({"PORT": "10000"}).web_port == 10000
    with pytest.raises(ValueError):
        Settings.from_env({"PORT": "0"})
