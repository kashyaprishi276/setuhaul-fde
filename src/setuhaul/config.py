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
# PLACEHOLDER: hold TTL is a state-model decision; register it before relying on this value.
DEFAULT_HOLD_TTL_SECONDS = 300
DEFAULT_LLM_MODEL = "claude-sonnet-5-5"


def _path(raw: str) -> Path:
    p = Path(raw).expanduser()
    return p if p.is_absolute() else REPO_ROOT / p


@dataclass(frozen=True)
class Settings:
    seed_db: Path
    working_db: Path
    timezone: str
    hold_ttl_seconds: int
    llm_model: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env

        raw_ttl = env.get("SETUHAUL_HOLD_TTL_SECONDS", str(DEFAULT_HOLD_TTL_SECONDS))
        try:
            ttl = int(raw_ttl)
        except ValueError:
            raise ValueError(
                f"SETUHAUL_HOLD_TTL_SECONDS must be an integer, got {raw_ttl!r}"
            ) from None
        if ttl <= 0:
            raise ValueError(f"SETUHAUL_HOLD_TTL_SECONDS must be positive, got {ttl}")

        tz = env.get("SETUHAUL_TIMEZONE", DEFAULT_TIMEZONE)
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"SETUHAUL_TIMEZONE is not a valid IANA zone: {tz!r}") from None

        return cls(
            seed_db=_path(env.get("SETUHAUL_SEED_DB", DEFAULT_SEED_DB)),
            working_db=_path(env.get("SETUHAUL_WORKING_DB", DEFAULT_WORKING_DB)),
            timezone=tz,
            hold_ttl_seconds=ttl,
            llm_model=env.get("SETUHAUL_LLM_MODEL", DEFAULT_LLM_MODEL),
        )
