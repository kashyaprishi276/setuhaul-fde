"""Human review (round 6 WP8, D26): the pure ranking a person sees and the queue order (no DB).

Ranking rules (docs/specs/round6-human-review-spec.md): FEASIBLE slots first, earliest start first,
then the dock type that matches the load; NEEDS_APPROVAL next, each with code's approval reasons;
INFEASIBLE last, with reasons; slots already over are only counted. The ranking never changes a
verdict: it orders what domain/feasibility decided. Dock ids follow the Jaipur seed (D1-D4
STANDARD, D5 REEFER, D6 HEAVY)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from setuhaul.clock import SNAPSHOT_TS
from setuhaul.contracts import EscalationReason, Reason, SlotOption, Verdict
from setuhaul.domain import review

pytestmark = pytest.mark.unit

IST = SNAPSHOT_TS.tzinfo
DOCK_TYPES = {
    "DOCK-JAI-D1": "STANDARD",
    "DOCK-JAI-D2": "STANDARD",
    "DOCK-JAI-D5": "REEFER",
    "DOCK-JAI-D6": "HEAVY",
}


def at(hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, 8, 4, h, m, tzinfo=IST)


def opt(
    dock: str,
    start: str,
    verdict: Verdict = Verdict.FEASIBLE,
    reasons: tuple[Reason, ...] = (),
    scarce: bool = False,
    slot: str | None = None,
) -> SlotOption:
    s = at(start)
    return SlotOption(
        option_id=f"SHP1006:{slot or dock + start}",
        shipment_id="SHP1006",
        facility_id="FAC-JAI-01",
        dock_id=f"DOCK-JAI-{dock}",
        dock_code=dock,
        slot_ids=(slot or f"{dock}-{start}",),
        slot_start=s,
        report_by=s - timedelta(minutes=10),
        unload_start=s,
        unload_end=s + timedelta(minutes=45),
        verdict=verdict,
        reasons=reasons,
        scarce=scarce,
    )


def ends(options: list[SlotOption]) -> dict[str, datetime]:
    return {o.slot_ids[0]: o.slot_start + timedelta(hours=1) for o in options}


def rank(options: list[SlotOption], required: str = "STANDARD", now: datetime = SNAPSHOT_TS):
    return review.rank_slots(
        options, DOCK_TYPES, required_dock_type=required, slot_ends=ends(options), now=now
    )


# --------------------------------------------------------------------------- ranking


def test_feasible_first_then_needs_approval_then_infeasible():
    late = opt("D1", "21:00", Verdict.NEEDS_APPROVAL, (Reason.STARTS_AFTER_LAST_START,))
    taken = opt("D2", "11:00", Verdict.INFEASIBLE, (Reason.SLOT_TAKEN,))
    fits = opt("D2", "12:00")
    r = rank([late, taken, fits])
    assert [s.option for s in r.feasible] == [fits]
    assert [s.option for s in r.needs_approval] == [late]
    assert [s.option for s in r.infeasible] == [taken]
    # one running rank across the two lists a person may book from
    assert [s.rank for s in (*r.feasible, *r.needs_approval)] == [1, 2]
    assert r.infeasible[0].rank is None


def test_earliest_start_wins_over_dock_type_match():
    # SHP1006 at 10:15: D5 12:00 (reefer, not needed) starts before D1 13:00 (standard)
    reefer_noon = opt("D5", "12:00", scarce=True)
    std_one = opt("D1", "13:00")
    r = rank([std_one, reefer_noon])
    assert [s.option.dock_code for s in r.feasible] == ["D5", "D1"]


def test_same_start_puts_the_matching_dock_type_first():
    # Same start: the STANDARD load goes to a STANDARD dock before the scarce REEFER/HEAVY ones,
    # whatever the dock code order says.
    r = rank([opt("D6", "14:00", scarce=True), opt("D5", "14:00", scarce=True), opt("D2", "14:00")])
    assert [s.option.dock_code for s in r.feasible] == ["D2", "D5", "D6"]
    assert [s.dock_match for s in r.feasible] == [True, False, False]
    assert r.feasible[0].dock_type == "STANDARD"


def test_reefer_load_matches_the_reefer_dock():
    r = rank([opt("D5", "12:00")], required="REEFER")
    assert r.feasible[0].dock_match is True


def test_needs_approval_keeps_codes_approval_reasons_in_order_of_start():
    a = opt(
        "D2",
        "21:00",
        Verdict.NEEDS_APPROVAL,
        (Reason.STARTS_AFTER_LAST_START, Reason.FINISHES_AFTER_CLOSE),
    )
    b = opt("D1", "20:00", Verdict.NEEDS_APPROVAL, (Reason.FINISHES_AFTER_CLOSE,))
    r = rank([a, b])
    assert [s.option for s in r.needs_approval] == [b, a]
    assert r.needs_approval[1].option.reasons == (
        Reason.STARTS_AFTER_LAST_START,
        Reason.FINISHES_AFTER_CLOSE,
    )


def test_the_ranking_never_changes_a_verdict():
    options = [
        opt("D6", "12:30", Verdict.INFEASIBLE, (Reason.DOCK_TYPE_MISMATCH,)),
        opt("D2", "12:00"),
        opt("D1", "21:00", Verdict.NEEDS_APPROVAL, (Reason.STARTS_AFTER_LAST_START,)),
    ]
    r = rank(options)
    for s in r.feasible:
        assert s.option.verdict is Verdict.FEASIBLE
    for s in r.needs_approval:
        assert s.option.verdict is Verdict.NEEDS_APPROVAL
    for s in r.infeasible:
        assert s.option.verdict is Verdict.INFEASIBLE
    assert sorted(o.option_id for o in options) == sorted(
        s.option.option_id for s in (*r.feasible, *r.needs_approval, *r.infeasible)
    )


def test_slots_already_over_are_counted_not_listed():
    gone = opt("D1", "08:00", Verdict.INFEASIBLE, (Reason.SLOT_ALREADY_STARTED,))
    r = rank([gone, opt("D2", "12:00")])
    assert r.past == 1
    assert gone not in [s.option for s in r.infeasible]
    assert "SLOT_ALREADY_STARTED" not in r.reason_counts  # counts cover live slots only


def test_reason_counts_when_nothing_fits():
    # SHP1015's shape: every live slot refused, no approval option, the counts say why.
    r = rank(
        [
            opt("D1", "19:00", Verdict.INFEASIBLE, (Reason.REEFER_REQUIRED,)),
            opt("D2", "19:00", Verdict.INFEASIBLE, (Reason.REEFER_REQUIRED,)),
            opt("D5", "19:00", Verdict.INFEASIBLE, (Reason.SLOT_BLOCKED, Reason.DOCK_UNAVAILABLE)),
        ],
        required="REEFER",
    )
    assert r.feasible == () and r.needs_approval == ()
    assert r.reason_counts == {"REEFER_REQUIRED": 2, "DOCK_UNAVAILABLE": 1, "SLOT_BLOCKED": 1}
    assert list(r.reason_counts) == ["REEFER_REQUIRED", "DOCK_UNAVAILABLE", "SLOT_BLOCKED"]


def test_every_slot_reason_has_plain_words():
    assert set(review.SLOT_REASON_TEXT) == set(Reason)
    assert all(review.SLOT_REASON_TEXT[r] for r in Reason)


# --------------------------------------------------------------------------- the queue


def test_every_escalation_reason_has_plain_words():
    assert set(review.CASE_REASON_TEXT) == {r.value for r in EscalationReason}
    assert review.CASE_REASON_TEXT["PERISHABLE_URGENT"] == "Perishable load, no slot fits"
    assert review.CASE_REASON_TEXT["DRIVER_REQUEST"] == "Driver asked for a person"


def test_queue_order_urgent_first_then_oldest():
    cases = [
        ("HO-A", "NORMAL", at("09:00")),
        ("HO-B", "URGENT", at("10:00")),
        ("HO-C", "NORMAL", at("08:00")),
        ("HO-D", "URGENT", at("09:30")),
    ]
    ordered = sorted(cases, key=lambda c: review.queue_key(c[1], c[2], c[0]))
    assert [c[0] for c in ordered] == ["HO-D", "HO-B", "HO-C", "HO-A"]


def test_waiting_minutes_are_whole_minutes_never_negative():
    assert review.minutes_between(at("10:03"), at("10:15")) == 12
    assert review.minutes_between(at("10:00"), at("10:00") + timedelta(seconds=59)) == 0
    assert review.minutes_between(at("10:20"), at("10:15")) == 0


def test_median_minutes():
    assert review.median_minutes([]) is None
    assert review.median_minutes([4]) == 4
    assert review.median_minutes([1, 9, 3]) == 3
    assert review.median_minutes([2, 3]) == 3  # 2.5 rounds half up
    assert review.median_minutes([2, 4, 6, 10]) == 5


@pytest.mark.parametrize(
    ("taken_by", "resolved", "status"),
    [(None, False, "OPEN"), ("CON003", False, "TAKEN"), ("CON003", True, "RESOLVED")],
)
def test_case_status(taken_by, resolved, status):
    assert review.case_status(taken_by, resolved) == status


# --------------------------------------------------------------------------- hand-back (D27)


@pytest.mark.parametrize("outcome", ["DRIVER_WILL_CALL", "NO_SLOT_TODAY", "OTHER", "BOOKED"])
def test_resolved_case_returns_the_thread_to_the_agent(outcome):
    # Any reason, any reviewer: once a person resolved it (except a cancelled load), it is over.
    d = review.handback("PERISHABLE_URGENT", "CON003", outcome)
    assert d.verdict == "RETURN" and outcome in d.why


def test_cancelled_load_stays_closed():
    assert review.handback("NO_FEASIBLE_SLOT", "CON003", "CANCELLED_LOAD").verdict == "STAY"


@pytest.mark.parametrize("reason", ["NO_FEASIBLE_SLOT", "SHIPMENT_UNRESOLVED", "LLM_FAILURE"])
def test_untaken_case_a_new_time_can_change_is_closed_by_the_agent(reason):
    d = review.handback(reason, None, None)
    assert d.verdict == "AGENT_CLOSE" and reason in d.why


@pytest.mark.parametrize("reason", ["NO_FEASIBLE_SLOT", "SHIPMENT_UNRESOLVED", "LLM_FAILURE"])
def test_case_a_person_has_taken_stays_with_them(reason):
    d = review.handback(reason, "CON003", None)
    assert d.verdict == "STAY" and "person" in d.why


@pytest.mark.parametrize(
    "reason",
    ["SAFETY", "DRIVER_REQUEST", "NEEDS_APPROVAL", "PERISHABLE_URGENT", "CONTRADICTORY_DATA"],
)
def test_reasons_a_new_time_cannot_change_stay_with_a_person(reason):
    assert review.handback(reason, None, None).verdict == "STAY"


def test_no_case_on_record_stays():
    assert review.handback(None, None, None).verdict == "STAY"


def test_agent_identity_is_not_a_reviewer_id():
    assert review.AGENT_ACTOR not in {"DESK"} and not review.AGENT_ACTOR.startswith("CON")
