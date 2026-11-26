"""Settings loaded from SETUHAUL_* environment variables, with safe defaults. No secrets here."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_SEED_DB = "data/setuhaul.sqlite"
DEFAULT_WORKING_DB = "var/working.sqlite"
DEFAULT_TIMEZONE = "Asia/Kolkata"
# Decision register D6 / U4: a hold lasts 5 minutes, long enough to read and reply, short enough
# not to block capacity during a spike.
DEFAULT_HOLD_TTL_SECONDS = 300
DEFAULT_LLM_MODEL = "claude-opus-5-5"
DEFAULT_LLM_EFFORT = "medium"
LLM_EFFORTS = ("low", "medium", "high", "xhigh", "max")
# Where the Anthropic SDK sends requests (decision D13). "openrouter" = OpenRouter's
# Anthropic-compatible endpoint, which rejects some Anthropic-only parameters.
LLM_PROVIDERS = ("anthropic", "openrouter")
# Assumed operational timings (STATUS.md I2, I4, I7; open questions U14). All are per-run settings.
DEFAULT_GATE_TO_DOCK_MIN = 10
DEFAULT_DOCK_TURNOVER_MIN = 0
DEFAULT_ETA_BUFFER_HIGH_MIN = 0
DEFAULT_ETA_BUFFER_MEDIUM_MIN = 15
DEFAULT_ETA_BUFFER_LOW_MIN = 30
DEFAULT_MAX_TURNS_PER_SESSION = 30
DEFAULT_WEB_PORT = 8000
# "Break it yourself" lab (/lab, round 3 WP3): races run on a throwaway copy, never the demo DB.
# 50 is a hard ceiling (LAB_HARD_MAX_DRIVERS); the setting can only lower it.
LAB_HARD_MAX_DRIVERS = 50
DEFAULT_LAB_MAX_DRIVERS = 50
DEFAULT_LAB_TIMEOUT_SECONDS = 30
# Hosted demo time (D23): "system" = the real clock with the seed's dates moved to today;
# "snapshot" = the old simulated clock from 4 Aug 2026 10:15 (fallback). Tests never use either.
DEMO_TIME_MODES = ("system", "snapshot")
DEFAULT_DEMO_TIME_MODE = "system"


def _path(raw: str) -> Path:
    p = Path(raw).expanduser()
    return p if p.is_absolute() else REPO_ROOT / p


def _int(env: Mapping[str, str], name: str, default: int, *, minimum: int) -> int:
    raw = env.get(name, str(default))
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from None
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    seed_db: Path
    working_db: Path
    timezone: str
    hold_ttl_seconds: int
    llm_model: str
    llm_effort: str
    gate_to_dock_min: int
    dock_turnover_min: int
    eta_buffer_high_min: int
    eta_buffer_medium_min: int
    eta_buffer_low_min: int
    max_turns_per_session: int
    demo_passcode: str | None
    web_port: int = DEFAULT_WEB_PORT
    llm_provider: str = "anthropic"
    lab_max_drivers: int = DEFAULT_LAB_MAX_DRIVERS
    lab_timeout_seconds: int = DEFAULT_LAB_TIMEOUT_SECONDS
    lab_scratch_dir: Path | None = None  # None = the system temp directory
    demo_time_mode: str = DEFAULT_DEMO_TIME_MODE

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env

        tz = env.get("SETUHAUL_TIMEZONE", DEFAULT_TIMEZONE)
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"SETUHAUL_TIMEZONE is not a valid IANA zone: {tz!r}") from None

        effort = env.get("SETUHAUL_LLM_EFFORT", DEFAULT_LLM_EFFORT)
        if effort not in LLM_EFFORTS:
            raise ValueError(f"SETUHAUL_LLM_EFFORT must be one of {LLM_EFFORTS}, got {effort!r}")

        inferred = (
            "openrouter" if "openrouter.ai" in env.get("ANTHROPIC_BASE_URL", "") else "anthropic"
        )
        lab_max = _int(env, "SETUHAUL_LAB_MAX_DRIVERS", DEFAULT_LAB_MAX_DRIVERS, minimum=2)
        if lab_max > LAB_HARD_MAX_DRIVERS:
            raise ValueError(f"SETUHAUL_LAB_MAX_DRIVERS must be <= {LAB_HARD_MAX_DRIVERS}")
        lab_dir = env.get("SETUHAUL_LAB_SCRATCH_DIR")

        time_mode = env.get("SETUHAUL_DEMO_TIME_MODE") or DEFAULT_DEMO_TIME_MODE
        if time_mode not in DEMO_TIME_MODES:
            raise ValueError(
                f"SETUHAUL_DEMO_TIME_MODE must be one of {DEMO_TIME_MODES}, got {time_mode!r}"
            )

        provider = env.get("SETUHAUL_LLM_PROVIDER") or inferred
        if provider not in LLM_PROVIDERS:
            raise ValueError(
                f"SETUHAUL_LLM_PROVIDER must be one of {LLM_PROVIDERS}, got {provider!r}"
            )

        return cls(
            llm_provider=provider,
            seed_db=_path(env.get("SETUHAUL_SEED_DB", DEFAULT_SEED_DB)),
            working_db=_path(env.get("SETUHAUL_WORKING_DB", DEFAULT_WORKING_DB)),
            timezone=tz,
            hold_ttl_seconds=_int(
                env, "SETUHAUL_HOLD_TTL_SECONDS", DEFAULT_HOLD_TTL_SECONDS, minimum=1
            ),
            llm_model=env.get("SETUHAUL_LLM_MODEL", DEFAULT_LLM_MODEL),
            llm_effort=effort,
            gate_to_dock_min=_int(
                env, "SETUHAUL_GATE_TO_DOCK_MIN", DEFAULT_GATE_TO_DOCK_MIN, minimum=0
            ),
            dock_turnover_min=_int(
                env, "SETUHAUL_DOCK_TURNOVER_MIN", DEFAULT_DOCK_TURNOVER_MIN, minimum=0
            ),
            eta_buffer_high_min=_int(
                env, "SETUHAUL_ETA_BUFFER_HIGH_MIN", DEFAULT_ETA_BUFFER_HIGH_MIN, minimum=0
            ),
            eta_buffer_medium_min=_int(
                env, "SETUHAUL_ETA_BUFFER_MEDIUM_MIN", DEFAULT_ETA_BUFFER_MEDIUM_MIN, minimum=0
            ),
            eta_buffer_low_min=_int(
                env, "SETUHAUL_ETA_BUFFER_LOW_MIN", DEFAULT_ETA_BUFFER_LOW_MIN, minimum=0
            ),
            max_turns_per_session=_int(
                env, "SETUHAUL_MAX_TURNS_PER_SESSION", DEFAULT_MAX_TURNS_PER_SESSION, minimum=1
            ),
            demo_passcode=env.get("SETUHAUL_DEMO_PASSCODE") or None,
            # Hosts such as Render inject PORT; it is the one setting without our prefix.
            web_port=_int(env, "PORT", DEFAULT_WEB_PORT, minimum=1),
            lab_max_drivers=lab_max,
            lab_timeout_seconds=_int(
                env, "SETUHAUL_LAB_TIMEOUT_SECONDS", DEFAULT_LAB_TIMEOUT_SECONDS, minimum=1
            ),
            lab_scratch_dir=_path(lab_dir) if lab_dir else None,
            demo_time_mode=time_mode,
        )
