"""Minutes from julianday() arithmetic are rounded before any comparison (WP2, round 3 research:
SHP1017's exact 30-minute slip computes as 30.000000223517 and would wrongly read "late past the
30-minute grace")."""

import sqlite3

import pytest

from setuhaul.analytics import past_grace, round_minutes

pytestmark = pytest.mark.unit


def test_julianday_makes_shp1017_slip_a_hair_over_30():
    # SHP1017: original ETA 12:15, driver-declared 12:45 (v_latest_eta). The trap, reproduced.
    sql = (
        "SELECT (julianday('2026-08-04T12:45:00+05:30')"
        " - julianday('2026-08-04T12:15:00+05:30')) * 1440"
    )
    raw = sqlite3.connect(":memory:").execute(sql).fetchone()[0]
    assert raw > 30 and raw != 30.0
    assert round_minutes(raw) == 30


def test_shp1017_is_not_past_a_30_minute_grace_but_shp1004_is():
    assert past_grace(30.000000223517, 30) is False  # SHP1017, FAC-JAI-01 grace 30
    assert past_grace(34.999999925494, 30) is True  # SHP1004: 35 min
    assert past_grace(30.4, 30) is False and past_grace(30.6, 30) is True


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(2.999999821186, 3), (34.999999925494, 35), (0.0, 0), (-4.9999, -5), (None, None)],
)
def test_round_minutes(raw, expected):
    assert round_minutes(raw) == expected
