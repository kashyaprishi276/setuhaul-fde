"""End-to-end scenario replay over the real repo/domain/capacity (brief p. 5 items 1–6).

Skips with a clear reason until Track A's modules are merged (they raise NotImplementedError)."""

from dataclasses import replace

import pytest

from setuhaul import scenarios
from setuhaul.config import Settings
from setuhaul.db import connect, prepare_working_db

pytestmark = pytest.mark.scenario

FILES = sorted(scenarios.SCENARIO_DIR.glob("L*/*.yaml"))


@pytest.mark.parametrize("path", FILES, ids=[p.stem for p in FILES])
def test_scenario(path, tmp_path):
    settings = Settings.from_env()
    sc = scenarios.load(path)
    db = prepare_working_db(settings, tmp_path / f"{sc.id}.sqlite")
    conn = connect(db)
    try:
        try:
            res = scenarios.run_scenario(sc, conn, replace(settings, working_db=db))
        except NotImplementedError as exc:
            pytest.skip(f"Track A not merged yet ({exc}): repo/domain/capacity are stubs")
    finally:
        conn.close()
    assert res.passed, scenarios.transcript(sc, res)
