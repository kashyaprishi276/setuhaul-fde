"""Facility-level scheduling tool (brief p. 10, decision 8). Pure: no I/O, no clock, no LLM.

It looks at one facility and every live truck at once and **proposes** an order. It reads
structured data only (never driver text) and never books: a proposal goes to a person (the
hand-off record) or to the planner.

The model (docs/scheduler-spec.md):
  job        a live truck for the facility (not COMPLETED, CANCELLED or IN_DOCK)
  fixed      a truck already unloading (IN_DOCK, or its appointment IN_PROGRESS: SHP1002). Its
             claims stay and it is never moved
  release r  gate-in + gate-to-dock if checked in, else eta.latest + gate-to-dock; never < now
  process p  expected_unload_min + dock_turnover_min
  due d      the live appointment's slot start + no-show grace; with no appointment,
             original_eta + gate-to-dock

Every assignment is a FEASIBLE `SlotOption` from `feasibility.evaluate_options`, so it stays on
the warehouse's slot grid. Planning starts from the facility snapshot with the planned jobs' own
claims removed (fixed work and trucks outside the set keep theirs), and each assignment adds its
claims before the next job is placed, so two assignments can never share a slot.

Objective: less waiting, fewer missed appointments, fewer changes to slots already promised.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from setuhaul.config import Settings
from setuhaul.contracts import (
    EtaEstimate,
    FacilitySnapshot,
    Reason,
    SequenceProposal,
    ShipmentContext,
    SlotOption,
    Verdict,
)
from setuhaul.domain import feasibility

Rule = Literal["FCFS", "SCORED_DISPATCH"]
RULES: tuple[Rule, ...] = ("FCFS", "SCORED_DISPATCH")

# Objective weights, in minutes of waiting. These are OUR ASSUMPTION, not a client rule, and are
# recorded in decision 8 as a question for the planner. Do not tune them to win the comparison.
W_WAITING = 1  # one minute a truck waits past its release
W_MISSED = 60  # missing an appointment costs as much as an hour of waiting
W_CHANGED = 30  # breaking a promised slot costs half an hour
W_UNASSIGNED = 240  # leaving a truck with no answer today costs four hours

OBJECTIVE = (
    f"total = waiting_min + {W_MISSED} x missed + {W_CHANGED} x changed + "
    f"{W_UNASSIGNED} x unassigned (weights are our assumption, decision 8)"
)

PRIORITY_WEIGHT = {"CRITICAL": 3, "HIGH": 2, "NORMAL": 1, "LOW": 0}
SLACK_PER_PRIORITY_MIN = 30

DONE_STATUSES = frozenset({"COMPLETED", "CANCELLED"})
FIXED_SHIPMENT_STATUSES = frozenset({"IN_DOCK"})
FIXED_APPOINTMENT_STATUSES = frozenset({"IN_PROGRESS"})
# A dock that fails one of these for a truck is not compatible with it (from feasibility).
COMPATIBILITY_REASONS = frozenset(
    {
        Reason.WRONG_FACILITY,
        Reason.REEFER_REQUIRED,
        Reason.DOCK_TYPE_MISMATCH,
        Reason.OVERWEIGHT,
    }
)
MAX_APPROVAL_OPTIONS = 3


@dataclass(frozen=True)
class Job:
    shipment_id: str
    ctx: ShipmentContext
    eta: EtaEstimate
    release: datetime
    processing_min: int
    due: datetime
    promised_slot_id: str | None
    compatible_docks: int
    priority: int

    @property
    def slack_min(self) -> float:
        """(d - r - p) - 30 x priority: lower goes first."""
        raw = (self.due - self.release).total_seconds() / 60 - self.processing_min
        return raw - SLACK_PER_PRIORITY_MIN * self.priority


@dataclass(frozen=True)
class Plan:
    """The proposal plus what explains it (for the readout and the hand-off record)."""

    proposal: SequenceProposal
    jobs: tuple[Job, ...]  # in the order the rule placed them
    fixed: tuple[str, ...]
    needs_approval: dict[str, tuple[SlotOption, ...]]  # unassigned job -> earliest approvals


def is_fixed(ctx: ShipmentContext) -> bool:
    appt = ctx.current_appointment
    return ctx.current_status in FIXED_SHIPMENT_STATUSES or (
        appt is not None and appt.status in FIXED_APPOINTMENT_STATUSES
    )


def _minutes(td: timedelta) -> float:
    return td.total_seconds() / 60


def _with_claims(
    snapshot: FacilitySnapshot, release: Iterable[str], claims: dict[str, str]
) -> FacilitySnapshot:
    """The snapshot with the given shipments' claims removed and `claims` (slot -> shipment)
    added."""
    gone = set(release)
    slots = tuple(
        s.model_copy(
            update={
                "claimed_by_shipment": claims.get(
                    s.slot_id, None if s.claimed_by_shipment in gone else s.claimed_by_shipment
                )
            }
        )
        for s in snapshot.slots
    )
    return snapshot.model_copy(update={"slots": slots})


def _job(
    ctx: ShipmentContext,
    est: EtaEstimate,
    planning: FacilitySnapshot,
    now: datetime,
    settings: Settings,
) -> Job:
    gate = timedelta(minutes=settings.gate_to_dock_min)
    arrival = ctx.gate_in_ts if ctx.gate_in_ts is not None else est.latest
    release = max(arrival + gate, now)
    appt = ctx.current_appointment
    if appt is not None:
        due = appt.slot_start + timedelta(minutes=planning.no_show_grace_min)
    else:
        due = ctx.original_eta + gate
    options = feasibility.evaluate_options(ctx, est, planning, now, settings)
    compatible = {o.dock_id for o in options if not set(o.reasons) & COMPATIBILITY_REASONS}
    return Job(
        shipment_id=ctx.shipment_id,
        ctx=ctx,
        eta=est,
        release=release,
        processing_min=ctx.expected_unload_min + settings.dock_turnover_min,
        due=due,
        promised_slot_id=appt.slot_id if appt is not None else None,
        compatible_docks=len(compatible),
        priority=PRIORITY_WEIGHT.get(ctx.priority_code, 1),
    )


def _promised_option(job: Job, options: list[SlotOption]) -> SlotOption | None:
    if job.promised_slot_id is None:
        return None
    return next(
        (
            o
            for o in options
            if o.slot_ids[0] == job.promised_slot_id and o.verdict is Verdict.FEASIBLE
        ),
        None,
    )


def _order(
    jobs: list[Job],
    rule: Rule,
    planning: FacilitySnapshot,
    now: datetime,
    settings: Settings,
) -> list[Job]:
    if rule == "FCFS":
        return sorted(jobs, key=lambda j: (j.release, j.shipment_id))

    def protected(j: Job) -> bool:
        opts = feasibility.evaluate_options(j.ctx, j.eta, planning, now, settings)
        return _promised_option(j, opts) is not None

    flags = {j.shipment_id: protected(j) for j in jobs}
    return sorted(
        jobs,
        key=lambda j: (
            0 if flags[j.shipment_id] else 1,
            j.compatible_docks,
            j.slack_min,
            j.release,
            j.shipment_id,
        ),
    )


def plan(
    snapshot: FacilitySnapshot,
    trucks: list[tuple[ShipmentContext, EtaEstimate]],
    now: datetime,
    settings: Settings,
    rule: str = "SCORED_DISPATCH",
) -> Plan:
    if rule not in RULES:
        raise ValueError(f"unknown rule {rule!r}; expected one of {RULES}")
    rule_: Rule = rule  # type: ignore[assignment]

    live = [(c, e) for c, e in trucks if c.current_status not in DONE_STATUSES]
    fixed = sorted(c.shipment_id for c, _ in live if is_fixed(c))
    planned = [(c, e) for c, e in live if not is_fixed(c)]
    planned_ids = {c.shipment_id for c, _ in planned}

    planning = _with_claims(snapshot, planned_ids, {})
    jobs = [_job(c, e, planning, now, settings) for c, e in planned]
    ordered = _order(jobs, rule_, planning, now, settings)

    claims: dict[str, str] = {}
    assignments: list[SlotOption] = []
    unassigned: list[str] = []
    approvals: dict[str, tuple[SlotOption, ...]] = {}
    waiting = 0.0
    missed = 0
    changed = 0

    for job in ordered:
        current = _with_claims(snapshot, planned_ids, claims)
        options = feasibility.evaluate_options(job.ctx, job.eta, current, now, settings)
        chosen = _promised_option(job, options) if rule_ == "SCORED_DISPATCH" else None
        if chosen is None:
            chosen = next((o for o in options if o.verdict is Verdict.FEASIBLE), None)
        if chosen is None:
            unassigned.append(job.shipment_id)
            approvals[job.shipment_id] = tuple(
                sorted(
                    (o for o in options if o.verdict is Verdict.NEEDS_APPROVAL),
                    key=lambda o: (o.unload_start, o.dock_code),
                )[:MAX_APPROVAL_OPTIONS]
            )
            continue
        assignments.append(chosen)
        for slot_id in chosen.slot_ids:
            claims[slot_id] = job.shipment_id
        waiting += _minutes(chosen.unload_start - job.release)
        if chosen.unload_start > job.due:
            missed += 1
        if job.promised_slot_id is not None and chosen.slot_ids[0] != job.promised_slot_id:
            changed += 1

    total = (
        W_WAITING * waiting
        + W_MISSED * missed
        + W_CHANGED * changed
        + W_UNASSIGNED * len(unassigned)
    )
    proposal = SequenceProposal(
        facility_id=snapshot.facility_id,
        as_of=now,
        objective=OBJECTIVE + (f"; fixed (never moved): {', '.join(fixed)}" if fixed else ""),
        rule=rule_,
        assignments=tuple(assignments),
        unassigned=tuple(sorted(unassigned)),
        score={
            "waiting_min": float(waiting),
            "missed_appointments": float(missed),
            "changed_promises": float(changed),
            "unassigned": float(len(unassigned)),
            "total": float(total),
        },
    )
    return Plan(
        proposal=proposal,
        jobs=tuple(ordered),
        fixed=tuple(fixed),
        needs_approval=approvals,
    )


def propose_sequence(
    snapshot: FacilitySnapshot,
    trucks: list[tuple[ShipmentContext, EtaEstimate]],
    now: datetime,
    settings: Settings,
    rule: str = "SCORED_DISPATCH",
) -> SequenceProposal:
    """Propose an order for every live truck at one facility. Proposes only; never books."""
    return plan(snapshot, trucks, now, settings, rule).proposal


def recommendation(proposal: SequenceProposal, shipment_id: str) -> str:
    """One sentence for a hand-off record's recommended action. Plain words, no new facts."""
    mine = next((o for o in proposal.assignments if o.shipment_id == shipment_id), None)
    n = len(proposal.assignments) + len(proposal.unassigned)
    head = f"Facility scheduler ({proposal.rule}, a proposal only, nothing booked)"
    tail = (
        f" (that plan changes {int(proposal.score.get('changed_promises', 0))} promised slots "
        f"and leaves {len(proposal.unassigned)} trucks unassigned)."
    )
    if mine is None:
        return (
            f"{head}: no slot today for {shipment_id} even after re-sequencing all {n} trucks"
            + tail
        )
    return (
        f"{head}: {shipment_id} could take {mine.dock_code} {mine.slot_start:%H:%M} if the "
        f"planner re-sequences all {n} trucks" + tail
    )
