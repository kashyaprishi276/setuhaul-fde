"""Ladder L4: five delayed trucks chase the noon slots (SHP1006, SHP1009, SHP1012, SHP1013,
SHP1014). Every offer is feasible, protects scarce docks, and respects each truck's limits."""

from __future__ import annotations

import pytest

from setuhaul import repo
from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import Verdict
from setuhaul.domain.eta import estimate_eta
from setuhaul.domain.feasibility import evaluate_options
from setuhaul.domain.priority import rank_options

pytestmark = pytest.mark.integration

S = Settings.from_env({})
L4 = ("SHP1006", "SHP1009", "SHP1012", "SHP1013", "SHP1014")


def offers(conn, sid):
    ctx = repo.load_shipment_context(conn, sid)
    eta = estimate_eta(ctx, None, repo.latest_eta_update(conn, sid), SNAPSHOT_TS, S)
    snap = repo.load_facility_snapshot(conn, ctx.facility_id, SNAPSHOT_TS)
    return ctx, rank_options(ctx, evaluate_options(ctx, eta, snap, SNAPSHOT_TS, S), snap)


@pytest.mark.parametrize("sid", L4)
def test_l4_every_truck_gets_ranked_feasible_standard_offers(working_db, sid):
    _, ranked = offers(working_db, sid)
    assert 1 <= len(ranked) <= 3
    assert [o.rank for o in ranked] == list(range(1, len(ranked) + 1))
    assert all(o.verdict is Verdict.FEASIBLE and not o.scarce for o in ranked)
    assert {o.dock_code for o in ranked} <= {"D1", "D2", "D3", "D4"}


def test_l4_shp1014_never_offered_a_20t_dock(working_db):
    # A15: 21,000 kg. D1 and D3 cap at 20,000 kg; the earlier assistant proposed D1 (APT1014A).
    _, ranked = offers(working_db, "SHP1014")
    assert {o.dock_code for o in ranked} <= {"D2", "D4"}


def test_l4_75_min_trucks_get_two_slot_spans(working_db):
    for sid in ("SHP1009", "SHP1014"):
        _, ranked = offers(working_db, sid)
        assert all(len(o.slot_ids) == 2 for o in ranked), sid


def test_l4_noon_contention_is_visible(working_db):
    # D2 12:00 and D4 12:00 are the first offer for most of the five: only booking decides.
    noon = {"SLOT-JAI-019", "SLOT-JAI-047"}
    wanted = {sid: {o.slot_ids[0] for o in offers(working_db, sid)[1]} for sid in L4}
    assert sum(1 for ids in wanted.values() if ids & noon) >= 4
