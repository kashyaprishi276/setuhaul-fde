"""Human review (decision D26): how a person sees a case. Pure: no DB, no clock, no LLM.

`rank_slots` orders the options domain/feasibility.evaluate_options already judged; it never
changes a verdict. A person may book only FEASIBLE options, or NEEDS_APPROVAL options with a
manager's approval (APPROVAL_REASONS); INFEASIBLE options are listed with code's reasons only.

  FEASIBLE        earliest slot start first, then the dock type that matches the load (a
                  STANDARD load on a STANDARD dock before a scarce REEFER/HEAVY one), then unload
                  start and dock code
  NEEDS_APPROVAL  the same order, each with the approval reasons code gave
  INFEASIBLE      by start, then dock code
  past            slots already over are counted, not listed (as the lens's `past`)

The queue: URGENT first, then oldest; waiting time in whole minutes.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from setuhaul.contracts import Reason, SlotOption, Verdict
from setuhaul.domain.feasibility import APPROVAL_REASONS

# Escalation reasons in plain words for the queue (contracts.EscalationReason values).
CASE_REASON_TEXT: dict[str, str] = {
    "PERISHABLE_URGENT": "Perishable load, no slot fits",
    "DRIVER_REQUEST": "Driver asked for a person",
    "NO_FEASIBLE_SLOT": "No slot fits today",
    "NEEDS_APPROVAL": "Only slots that need a manager's approval",
    "CONTRADICTORY_DATA": "The records contradict each other",
    "SHIPMENT_UNRESOLVED": "Could not tell which shipment",
    "SAFETY": "Driver reported a safety concern",
    "LLM_FAILURE": "The assistant could not read the message",
}

# Why a slot is refused, in plain words (one per contracts.Reason).
SLOT_REASON_TEXT: dict[Reason, str] = {
    Reason.WRONG_FACILITY: "Slot is at another facility",
    Reason.DOCK_TYPE_MISMATCH: "Dock type does not fit the load",
    Reason.REEFER_REQUIRED: "Chilled load needs a reefer dock",
    Reason.OVERWEIGHT: "Load is heavier than the dock allows",
    Reason.DOCK_UNAVAILABLE: "Dock is down (outage or maintenance)",
    Reason.SLOT_BLOCKED: "Slot is blocked",
    Reason.SLOT_TAKEN: "Another truck has this slot",
    Reason.NEXT_SLOT_UNAVAILABLE: "The unload runs into a slot that is not free",
    Reason.SLOT_ALREADY_STARTED: "Truck cannot reach the dock in time for this slot",
    Reason.OUTSIDE_OPENING_HOURS: "Outside the facility's opening hours",
    Reason.STARTS_AFTER_LAST_START: "Starts after the facility's last new start: needs a manager",
    Reason.FINISHES_AFTER_CLOSE: "Finishes after closing: needs a manager",
    Reason.AFTER_DRIVER_DEADLINE: "Finishes after the driver must leave",
}

Status = Literal["OPEN", "TAKEN", "RESOLVED"]


@dataclass(frozen=True)
class RankedSlot:
    option: SlotOption
    dock_type: str
    dock_match: bool
    rank: int | None  # 1.. over FEASIBLE then NEEDS_APPROVAL; None when it cannot be booked

    @property
    def approval_reasons(self) -> tuple[Reason, ...]:
        if self.option.verdict is not Verdict.NEEDS_APPROVAL:
            return ()
        return tuple(r for r in self.option.reasons if r in APPROVAL_REASONS)


@dataclass(frozen=True)
class SlotRanking:
    feasible: tuple[RankedSlot, ...]
    needs_approval: tuple[RankedSlot, ...]
    infeasible: tuple[RankedSlot, ...]
    past: int
    reason_counts: dict[str, int]  # over live slots, most common first, then by name


def dock_matches(required_dock_type: str, dock_type: str) -> bool:
    """The dock is the kind the load asked for (ANY takes a STANDARD dock as its match)."""
    if required_dock_type == "ANY":
        return dock_type == "STANDARD"
    return required_dock_type == dock_type


def rank_slots(
    options: Iterable[SlotOption],
    dock_types: Mapping[str, str],
    *,
    required_dock_type: str,
    slot_ends: Mapping[str, datetime],
    now: datetime,
) -> SlotRanking:
    """Order code's verdicts for a person. `dock_types` maps dock_id → dock_type and `slot_ends`
    maps a start slot id → its end (a slot whose end is at or before `now` is past)."""
    feasible: list[RankedSlot] = []
    approval: list[RankedSlot] = []
    refused: list[RankedSlot] = []
    past = 0
    reasons: Counter[str] = Counter()
    for o in options:
        end = slot_ends.get(o.slot_ids[0])
        if end is not None and end <= now:
            past += 1
            continue
        reasons.update(r.value for r in o.reasons)
        dt = dock_types.get(o.dock_id, "")
        item = RankedSlot(
            option=o, dock_type=dt, dock_match=dock_matches(required_dock_type, dt), rank=None
        )
        if o.verdict is Verdict.FEASIBLE:
            feasible.append(item)
        elif o.verdict is Verdict.NEEDS_APPROVAL:
            approval.append(item)
        else:
            refused.append(item)

    def bookable_key(s: RankedSlot) -> tuple[datetime, bool, bool, datetime, str]:
        o = s.option
        return (o.slot_start, not s.dock_match, o.scarce, o.unload_start, o.dock_code)

    feasible.sort(key=bookable_key)
    approval.sort(key=bookable_key)
    refused.sort(key=lambda s: (s.option.slot_start, s.option.dock_code))
    ranked = [
        RankedSlot(option=s.option, dock_type=s.dock_type, dock_match=s.dock_match, rank=i + 1)
        for i, s in enumerate([*feasible, *approval])
    ]
    return SlotRanking(
        feasible=tuple(ranked[: len(feasible)]),
        needs_approval=tuple(ranked[len(feasible) :]),
        infeasible=tuple(refused),
        past=past,
        reason_counts=dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
    )


# --------------------------------------------------------------------------- the queue


def queue_key(urgency: str, created_at: datetime, handoff_id: str) -> tuple[bool, datetime, str]:
    """Sort key: URGENT first, then the oldest hand-off, then the id (stable)."""
    return (urgency != "URGENT", created_at, handoff_id)


def minutes_between(start: datetime, end: datetime) -> int:
    """Whole minutes from start to end, rounded down, never negative."""
    return max(0, int((end - start).total_seconds() // 60))


def median_minutes(values: Sequence[float]) -> int | None:
    """Median in whole minutes (half rounds up); None for no values."""
    if not values:
        return None
    xs = sorted(values)
    n = len(xs)
    mid = xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2
    return int(mid + 0.5)


def case_status(taken_by: str | None, resolved: bool) -> Status:
    if resolved:
        return "RESOLVED"
    return "TAKEN" if taken_by else "OPEN"


# --------------------------------------------------------------------------- hand-back (D27)

# The agent's identity on /cases when it closes a case itself. Never a facility contact id or
# DESK, so no reviewer can act as it (casework.run accepts only web.cases.reviewers()).
AGENT_ACTOR = "setuhaul-agent"
AGENT_NAME = "the SetuHaul agent"

# Reasons a new arrival time or shipment reference from the driver can change: an untaken case
# with one of these goes back to the agent. Every other reason needs a person (D27).
AGENT_CLOSE_REASONS = frozenset({"NO_FEASIBLE_SLOT", "SHIPMENT_UNRESOLVED", "LLM_FAILURE"})

Handback = Literal["RETURN", "AGENT_CLOSE", "STAY"]


@dataclass(frozen=True)
class HandbackDecision:
    verdict: Handback
    why: str


def handback(
    reason_code: str | None, taken_by: str | None, outcome: str | None
) -> HandbackDecision:
    """Who owns an escalated thread once the driver sends new details, from its latest case.

    RETURN       the case was resolved on /cases (any outcome but CANCELLED_LOAD): the thread goes
                 back to the agent, which writes nothing to the case
    AGENT_CLOSE  nobody has taken it and a new time can change its reason: the agent closes it
                 (guarded, audited) and takes the thread back
    STAY         a person has it, the load was cancelled, or the reason needs a person
    """
    if reason_code is None:
        return HandbackDecision("STAY", "no case on record for this thread")
    if outcome is not None:
        if outcome == "CANCELLED_LOAD":
            return HandbackDecision("STAY", "the case was resolved as CANCELLED_LOAD")
        return HandbackDecision("RETURN", f"the case was resolved on /cases ({outcome})")
    if taken_by is not None:
        return HandbackDecision("STAY", "a person has taken the case")
    if reason_code in AGENT_CLOSE_REASONS:
        return HandbackDecision(
            "AGENT_CLOSE", f"nobody has taken the case and a new time can change {reason_code}"
        )
    return HandbackDecision("STAY", f"{reason_code} needs a person")
