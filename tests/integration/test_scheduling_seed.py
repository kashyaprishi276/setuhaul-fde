"""Facility scheduler on the seed at 10:15 (decision 8): Jaipur with every live truck, the L7
subset (SHP1002 fixed, SHP1003, SHP1004, SHP1006) and the L4 subset (SHP1006, SHP1009, SHP1012,
SHP1013, SHP1014). Safety properties for both rules, then the comparison numbers as computed.
FCFS wins two of the three cases on the weighted total; that is reported, not tuned away."""

from __future__ import annotations

import json

import pytest

from setuhaul import repo
from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.contracts import Verdict
from setuhaul.domain.feasibility import evaluate_options
from setuhaul.scheduling import RULES, is_fixed, plan
from setuhaul.scheduling.run import JAIPUR, L4, L7, build_report, load_trucks, main

pytestmark = pytest.mark.integration

S = Settings.from_env({})
CASES = {"jaipur": None, "L7": L7, "L4": L4}


def run(conn, ids, rule):
    trucks = load_trucks(conn, JAIPUR, SNAPSHOT_TS, S, ids)
    snap = repo.load_facility_snapshot(conn, JAIPUR, SNAPSHOT_TS)
    return trucks, snap, plan(snap, trucks, SNAPSHOT_TS, S, rule)


@pytest.mark.parametrize("rule", RULES)
@pytest.mark.parametrize("case", list(CASES))
def test_safety_properties(working_db, case, rule):
    trucks, snap, result = run(working_db, CASES[case], rule)
    p = result.proposal
    planned = {c.shipment_id for c, _ in trucks if not is_fixed(c)}
    used = [s for o in p.assignments for s in o.slot_ids]
    # No two assignments share a slot.
    assert len(used) == len(set(used))
    # No assignment lands on a slot claimed by fixed work or a truck outside the set.
    foreign = {
        s.slot_id
        for s in snap.slots
        if s.claimed_by_shipment is not None and s.claimed_by_shipment not in planned
    }
    assert not set(used) & foreign
    # Every planned truck is either assigned once or listed as unassigned.
    assigned = [o.shipment_id for o in p.assignments]
    assert len(assigned) == len(set(assigned))
    assert set(assigned) | set(p.unassigned) == planned
    assert not set(assigned) & set(p.unassigned)
    # Every assignment is FEASIBLE when re-checked against the final plan (others' claims in).
    by_id = dict(trucks)
    ctxs = {c.shipment_id: c for c, _ in trucks}
    for o in p.assignments:
        claims = {s: x.shipment_id for x in p.assignments if x is not o for s in x.slot_ids}
        final = snap.model_copy(
            update={
                "slots": tuple(
                    s.model_copy(
                        update={
                            "claimed_by_shipment": claims.get(
                                s.slot_id,
                                None if s.claimed_by_shipment in planned else s.claimed_by_shipment,
                            )
                        }
                    )
                    for s in snap.slots
                )
            }
        )
        ctx = ctxs[o.shipment_id]
        recheck = evaluate_options(ctx, by_id[ctx], final, SNAPSHOT_TS, S)
        same = next(x for x in recheck if x.option_id == o.option_id)
        assert o.verdict is Verdict.FEASIBLE and same.verdict is Verdict.FEASIBLE


@pytest.mark.parametrize("rule", RULES)
@pytest.mark.parametrize("case", ["jaipur", "L7"])
def test_shp1002_is_fixed_and_never_moved(working_db, case, rule):
    # SHP1002 is IN_DOCK with appointment APT1002 IN_PROGRESS: its claims stay where they are.
    _, snap, result = run(working_db, CASES[case], rule)
    assert result.fixed == ("SHP1002",)
    p = result.proposal
    assert "SHP1002" not in {o.shipment_id for o in p.assignments} | set(p.unassigned)
    own = {s.slot_id for s in snap.slots if s.claimed_by_shipment == "SHP1002"}
    assert own and not own & {s for o in p.assignments for s in o.slot_ids}


@pytest.mark.parametrize("rule", RULES)
def test_shp1015_is_listed_unassigned(working_db, rule):
    # L6: the reefer truck reaches the gate 18:30; D5, the only reefer dock, is under planned
    # maintenance 18:00-22:00 (DEVT002). No FEASIBLE or approvable slot today: an escalation.
    _, _, result = run(working_db, None, rule)
    assert result.proposal.unassigned == ("SHP1015",)
    assert result.needs_approval["SHP1015"] == ()


def test_report_is_deterministic(working_db):
    assert build_report(working_db, S) == build_report(working_db, S)


# The comparison, asserted as computed (eval/results/scheduling.json). Columns: waiting_min,
# missed_appointments, changed_promises, unassigned, total.
EXPECTED = {
    "jaipur_all_live_10_15": {
        "FCFS": (510, 13, 11, 1, 1860),
        "SCORED_DISPATCH": (1005, 11, 8, 1, 2145),
        "winner": "FCFS",
    },
    "L7": {
        "FCFS": (270, 3, 3, 0, 540),
        "SCORED_DISPATCH": (270, 3, 3, 0, 540),
        "winner": "tie",
    },
    "L4": {
        "FCFS": (165, 4, 4, 0, 525),
        "SCORED_DISPATCH": (205, 4, 3, 0, 535),
        "winner": "FCFS",
    },
}
KEYS = ("waiting_min", "missed_appointments", "changed_promises", "unassigned", "total")


def test_comparison_numbers_as_computed(working_db):
    report = build_report(working_db, S)
    got = {
        c["name"]: {
            **{r: tuple(int(c["rules"][r]["score"][k]) for k in KEYS) for r in RULES},
            "winner": c["winner"],
        }
        for c in report["cases"]
    }
    assert got == EXPECTED


def test_scored_dispatch_keeps_the_scarce_dock_promises_fcfs_breaks(working_db):
    """Why FCFS's lower total is not the whole story at Jaipur: it seats standard SHP1007 on the
    reefer dock D5 at 11:00, so reefer SHP1010 loses its promised D5 slot, and it moves CRITICAL
    SHP1009 off its promised D4 11:00. Scored dispatch keeps both promises."""
    report = build_report(working_db, S)
    jai = next(c for c in report["cases"] if c["name"] == "jaipur_all_live_10_15")

    def row(rule, sid):
        return next(a for a in jai["rules"][rule]["assignments"] if a["shipment_id"] == sid)

    assert (row("FCFS", "SHP1007")["dock"], row("FCFS", "SHP1007")["slot_start"]) == ("D5", "11:00")
    assert row("FCFS", "SHP1010")["changed"] and row("FCFS", "SHP1009")["changed"]
    assert not row("SCORED_DISPATCH", "SHP1010")["changed"]
    assert not row("SCORED_DISPATCH", "SHP1009")["changed"]


def test_main_writes_the_results_file(tmp_path):
    out = tmp_path / "scheduling.json"
    assert main(["--out", str(out)]) == 0
    data = json.loads(out.read_text())
    assert [c["name"] for c in data["cases"]] == ["jaipur_all_live_10_15", "L7", "L4"]
    assert data["weights"] == {"waiting_min": 1, "missed": 60, "changed": 30, "unassigned": 240}
