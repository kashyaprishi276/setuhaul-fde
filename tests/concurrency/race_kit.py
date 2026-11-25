"""Helpers for the integrity proof races (imported by tests/concurrency/*).

`race`, `option_for` and `timed` live in `setuhaul.lab.race` (shared with the live /lab page)."""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path
from typing import Any

from setuhaul.config import Settings
from setuhaul.lab.race import option_for, race, timed

__all__ = ["RESULTS", "RUNS", "WRITE", "S", "Report", "option_for", "race", "timed"]

RUNS = int(os.environ.get("SETUHAUL_INTEGRITY_RUNS", "10"))
WRITE = os.environ.get("SETUHAUL_WRITE_INTEGRITY") == "1"
RESULTS = Path(__file__).resolve().parents[2] / "eval" / "results" / "integrity.json"
S = Settings.from_env({})


class Report:
    def __init__(self) -> None:
        self.races: dict[str, dict[str, Any]] = {}

    def record(
        self,
        race: str,
        *,
        threads: int,
        outcomes: Counter,
        conflicts: int,
        seconds: float,
        note: str,
    ) -> None:
        r = self.races.setdefault(
            race,
            {
                "note": note,
                "threads": threads,
                "runs": 0,
                "conflicts": 0,
                "outcomes": Counter(),
                "seconds": 0.0,
            },
        )
        r["runs"] += 1
        r["conflicts"] += conflicts
        r["outcomes"].update(outcomes)
        r["seconds"] += seconds
