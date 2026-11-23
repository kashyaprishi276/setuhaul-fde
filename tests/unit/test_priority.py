"""Offer ranking (decision 7, U2 working policy): feasible only, protect scarce docks, top 3."""

from __future__ import annotations

import pytest
from test_feasibility import SNAP, at, run, snap, truck  # tests/unit is on sys.path (prepend)

from setuhaul.contracts import Verdict
from setuhaul.domain.priority import MAX_OPTIONS_SHOWN, rank_options

pytestmark = pytest.mark.unit


def test_only_feasible_earliest_first_top_three_ranked():
    ranked = rank_options(truck(), run(truck(), latest="11:20", now="10:15"), SNAP)
    assert len(ranked) == MAX_OPTIONS_SHOWN == 3
    assert [o.rank for o in ranked] == [1, 2, 3]
    assert all(o.verdict is Verdict.FEASIBLE for o in ranked)
    starts = [o.unload_start for o in ranked]
    # 11:20 + 10 to the dock = 11:30, still inside the 11:00 slot's 30-min no-show grace.
    assert starts == sorted(starts) and starts[0] == at("11:30")
    assert ranked[0].slot_ids == ("S1-11", "S1-12")  # 45 min from 11:30 runs into 12:00


def test_scarce_docks_withheld_when_a_standard_option_exists():
    # A standard truck must not take D5 (reefer) or D6 (heavy) while D1/D2 can serve it.
    ranked = rank_options(truck(), run(truck(), latest="11:20", now="10:15"), SNAP)
    assert {o.dock_code for o in ranked} <= {"D1", "D2"}
    assert not any(o.scarce for o in ranked)


def test_scarce_docks_offered_when_nothing_else_fits():
    every_standard = {s.slot_id: "SHP1020" for s in SNAP.slots if s.dock_id in {"S1", "S2"}}
    s = snap(every_standard)
    ranked = rank_options(truck(), run(truck(), latest="11:20", now="10:15", snapshot=s), s)
    assert ranked and all(o.scarce for o in ranked)
    assert {o.dock_code for o in ranked} <= {"D5", "D6"}


def test_reefer_truck_keeps_its_reefer_options():
    t = truck("SHP1010", kg=16000, unload=55, dock_type="REEFER", reefer=True)
    ranked = rank_options(t, run(t, latest="10:55", now="10:15"), SNAP)
    assert ranked and {o.dock_code for o in ranked} == {"D5"}


def test_no_feasible_options_gives_empty_list():
    s = snap({x.slot_id: "SHP1020" for x in SNAP.slots})
    assert rank_options(truck(), run(truck(), snapshot=s), s) == []
