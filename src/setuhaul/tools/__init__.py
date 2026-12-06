"""Typed tools the agent may call (contracts.ToolName). Each takes a ToolContext, a pydantic input
and an idempotency key, and returns a pydantic output. The agent never supplies IDs it could
invent: the loop fills shipment, option and hold IDs from thread state.

Tools call Track A through module attributes (repo.*, eta.*, feasibility.*, priority.*,
capacity.*) so the real modules drop in without changes here.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict

from setuhaul import capacity, escalation, repo, scheduling
from setuhaul.contracts import (
    AppointmentView,
    ConfirmResult,
    DriverFacts,
    EscalationReason,
    EtaEstimate,
    HandoffRecord,
    HoldResult,
    SequenceProposal,
    ShipmentContext,
    SlotOption,
    Verdict,
)
from setuhaul.domain import eta, feasibility, priority
from setuhaul.log import get_logger
from setuhaul.scheduling import run as schedule_run
from setuhaul.tools.base import ToolContext, ToolError, idem_key, run_idempotent

__all__ = [
    "REGISTRY",
    "ToolContext",
    "ToolError",
    "idem_key",
]

log = get_logger(__name__)

MAX_APPROVAL_OPTIONS = 3
# Identification by ETA (D15): a stated arrival picks a shipment only when exactly one live
# shipment's current ETA is this close to it.
ETA_MATCH_WINDOW = timedelta(minutes=60)
# Escalations about capacity carry the facility scheduler's proposal (decision 8).
SCHEDULER_REASONS = frozenset(
    {
        EscalationReason.NO_FEASIBLE_SLOT,
        EscalationReason.NEEDS_APPROVAL,
        EscalationReason.PERISHABLE_URGENT,
    }
)


class _In(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --------------------------------------------------------------------------- models


class IdentifyInput(_In):
    driver_id: str
    hint: str | None = None
    text: str | None = None  # the driver's own message: code matches it against DB facts
    eta_at: datetime | None = None  # the driver's stated arrival, resolved by code
    # D25: the load the driver has open in the Driver app (/driver?shipment=…). Used only when the
    # driver's words and ETA leave more than one live shipment, and only if it is one of them.
    selected: str | None = None


class IdentifyOutput(_In):
    status: Literal["RESOLVED", "AMBIGUOUS", "NONE"]
    shipment: ShipmentContext | None = None
    candidates: tuple[ShipmentContext, ...] = ()


class ShipmentInput(_In):
    shipment_id: str


class AppointmentOutput(_In):
    shipment_id: str
    appointment: AppointmentView | None


class SearchInput(_In):
    shipment_id: str
    facts: DriverFacts | None = None
    latest_finish: datetime | None = None
    earliest_wanted: datetime | None = None
    # D27: code searches at the question limit without a time from the driver: the backend ETA
    # (latest update or plan), never earlier than now, LOW confidence (eta.backend_estimate).
    backend_eta: bool = False


class SearchOutput(_In):
    shipment_id: str
    eta: EtaEstimate
    options: tuple[SlotOption, ...]  # FEASIBLE, ranked, at most priority.MAX_OPTIONS_SHOWN
    needs_approval: tuple[SlotOption, ...]  # earliest few NEEDS_APPROVAL, for escalation
    infeasible_reasons: dict[str, int]  # reason -> count, for the "why not" message


class HoldInput(_In):
    option: SlotOption


class ConfirmInput(_In):
    hold_id: str


class ReleaseOutput(_In):
    hold_id: str
    released: bool


class StatusOutput(_In):
    shipment_id: str
    current_status: str
    appointment: AppointmentView | None
    active_hold_id: str | None
    active_hold_expires_at: datetime | None
    open_handoff_id: str | None


class EscalateInput(_In):
    reason: EscalationReason
    shipment_id: str | None = None
    facts: DriverFacts | None = None
    options_tried: tuple[SlotOption, ...] = ()
    needs_approval: tuple[SlotOption, ...] = ()


class SequenceInput(_In):
    facility_id: str
    shipment_id: str | None = None  # the truck asking, whose chat facts override its DB ETA
    facts: DriverFacts | None = None
    rule: Literal["FCFS", "SCORED_DISPATCH"] = "SCORED_DISPATCH"


# --------------------------------------------------------------------------- helpers


def _context(ctx: ToolContext, shipment_id: str) -> ShipmentContext:
    sc = repo.load_shipment_context(ctx.conn, shipment_id)
    if sc is None:
        raise ToolError(f"unknown shipment {shipment_id!r}")
    return sc


_LOAD_WORDS = {
    "HEAVY": {"heavy", "trailer"},
    "REEFER": {"reefer", "refrigerated", "frozen", "chilled", "cold"},
}


def _matches(hint: str, sc: ShipmentContext) -> bool:
    h = hint.lower()
    if sc.shipment_id.lower() in h:
        return True
    tokens = set(re.findall(r"[a-z]+", h))
    words = {w for w in sc.product_category.lower().split() if len(w) > 3}
    city = {c for c in sc.facility_name.lower().split() if len(c) > 4 and c != "setuhaul"}
    load = _LOAD_WORDS.get(sc.required_dock_type, set())
    return bool((words | city | load) & tokens)


def _narrow_from_db(
    live: list[ShipmentContext], text: str | None, eta_at: datetime | None
) -> ShipmentContext | None:
    """D15: tell a driver's live shipments apart from DB facts before asking (rule 2). The
    driver's own words (load type, destination city, product, shipment id) and a stated ETA
    that matches exactly one shipment's current ETA. If they point at different shipments, or
    neither is unique, return None and the agent asks (A18)."""
    by_text = {s.shipment_id for s in live if text and _matches(text, s)}
    by_eta: set[str] = set()
    if eta_at is not None:
        by_eta = {
            s.shipment_id
            for s in live
            if abs((s.latest_eta or s.original_eta) - eta_at) <= ETA_MATCH_WINDOW
        }
    everyone = {s.shipment_id for s in live}
    # A signal that matches nothing or everyone tells the shipments apart no better than none.
    informative = [ids for ids in (by_text, by_eta) if ids and ids != everyone]
    if not informative:
        return None
    agreed = set.intersection(*informative)
    if len(agreed) != 1:
        return None  # still more than one, or words and ETA disagree: ask, don't guess
    chosen = agreed.pop()
    return next(s for s in live if s.shipment_id == chosen)


# --------------------------------------------------------------------------- tools


def identify_shipment(ctx: ToolContext, inp: IdentifyInput, *, key: str) -> IdentifyOutput:
    """Resolve the shipment from the driver's live shipments, never from the thread alone (A19).
    Two live shipments and no narrowing hint → AMBIGUOUS, so the agent asks (A18), unless the
    driver has one of them open in the Driver app (`selected`, D25)."""

    def run() -> IdentifyOutput:
        live = repo.live_shipments_for_driver(ctx.conn, inp.driver_id)
        if inp.hint:
            narrowed = [s for s in live if _matches(inp.hint, s)]
            if len(narrowed) == 1:
                return IdentifyOutput(status="RESOLVED", shipment=narrowed[0])
        if len(live) == 1:
            return IdentifyOutput(status="RESOLVED", shipment=live[0])
        if not live:
            return IdentifyOutput(status="NONE")
        picked = _narrow_from_db(live, inp.text, inp.eta_at)
        if picked is not None:
            return IdentifyOutput(status="RESOLVED", shipment=picked)
        chosen = next((s for s in live if s.shipment_id == inp.selected), None)
        if chosen is not None:  # the app's selection, checked against the DB (rule 2)
            return IdentifyOutput(status="RESOLVED", shipment=chosen)
        return IdentifyOutput(status="AMBIGUOUS", candidates=tuple(live))

    return run_idempotent(ctx, "identify_shipment", key, IdentifyOutput, run)


def get_current_appointment(ctx: ToolContext, inp: ShipmentInput, *, key: str) -> AppointmentOutput:
    def run() -> AppointmentOutput:
        sc = _context(ctx, inp.shipment_id)
        return AppointmentOutput(shipment_id=sc.shipment_id, appointment=sc.current_appointment)

    return run_idempotent(ctx, "get_current_appointment", key, AppointmentOutput, run)


def search_options(ctx: ToolContext, inp: SearchInput, *, key: str) -> SearchOutput:
    """repo snapshot → eta → feasibility → priority. Showing changes nothing (decision 5)."""

    def run() -> SearchOutput:
        now = ctx.clock.now()
        sc = _context(ctx, inp.shipment_id)
        update = repo.latest_eta_update(ctx.conn, sc.shipment_id)
        estimate = eta.backend_estimate if inp.backend_eta else eta.estimate_eta
        est = estimate(sc, inp.facts, update, now, ctx.settings)
        snap = repo.load_facility_snapshot(ctx.conn, sc.facility_id, now)
        evaluated = feasibility.evaluate_options(
            sc, est, snap, now, ctx.settings, latest_finish=inp.latest_finish
        )
        if inp.earliest_wanted is not None:
            evaluated = [o for o in evaluated if o.slot_start >= inp.earliest_wanted]
        feasible = [o for o in evaluated if o.verdict is Verdict.FEASIBLE]
        approval = sorted(
            (o for o in evaluated if o.verdict is Verdict.NEEDS_APPROVAL),
            key=lambda o: o.unload_start,
        )[:MAX_APPROVAL_OPTIONS]
        reasons = Counter(
            r.value for o in evaluated if o.verdict is Verdict.INFEASIBLE for r in o.reasons
        )
        ranked = priority.rank_options(sc, feasible, snap) if feasible else []
        return SearchOutput(
            shipment_id=sc.shipment_id,
            eta=est,
            options=tuple(ranked),
            needs_approval=tuple(approval),
            infeasible_reasons=dict(reasons),
        )

    return run_idempotent(ctx, "search_options", key, SearchOutput, run)


def hold_option(ctx: ToolContext, inp: HoldInput, *, key: str) -> HoldResult:
    def run() -> HoldResult:
        return capacity.hold_option(
            ctx.conn,
            inp.option,
            key=key,
            thread_id=ctx.thread_id,
            clock=ctx.clock,
            settings=ctx.settings,
        )

    return run_idempotent(ctx, "hold_option", key, HoldResult, run)


def confirm_hold(ctx: ToolContext, inp: ConfirmInput, *, key: str) -> ConfirmResult:
    def run() -> ConfirmResult:
        return capacity.confirm_hold(
            ctx.conn, inp.hold_id, key=key, clock=ctx.clock, settings=ctx.settings
        )

    return run_idempotent(ctx, "confirm_hold", key, ConfirmResult, run)


def release_hold(ctx: ToolContext, inp: ConfirmInput, *, key: str) -> ReleaseOutput:
    def run() -> ReleaseOutput:
        ok = capacity.release_hold(ctx.conn, inp.hold_id, key=key, clock=ctx.clock)
        return ReleaseOutput(hold_id=inp.hold_id, released=bool(ok))

    return run_idempotent(ctx, "release_hold", key, ReleaseOutput, run)


def check_status(ctx: ToolContext, inp: ShipmentInput, *, key: str) -> StatusOutput:
    def run() -> StatusOutput:
        sc = _context(ctx, inp.shipment_id)
        hold = ctx.conn.execute(
            "SELECT hold_id, expires_at FROM holds WHERE shipment_id = ? "
            "AND hold_status = 'ACTIVE' AND julianday(expires_at) > julianday(?)",
            (sc.shipment_id, ctx.clock.now().isoformat()),
        ).fetchone()
        handoff = ctx.conn.execute(
            "SELECT handoff_id FROM handoffs WHERE shipment_id = ? AND taken_at IS NULL "
            "ORDER BY created_at DESC LIMIT 1",
            (sc.shipment_id,),
        ).fetchone()
        return StatusOutput(
            shipment_id=sc.shipment_id,
            current_status=sc.current_status,
            appointment=sc.current_appointment,
            active_hold_id=hold[0] if hold else None,
            active_hold_expires_at=datetime.fromisoformat(hold[1]) if hold else None,
            open_handoff_id=handoff[0] if handoff else None,
        )

    return run_idempotent(ctx, "check_status", key, StatusOutput, run)


def escalate(ctx: ToolContext, inp: EscalateInput, *, key: str) -> HandoffRecord:
    """Capacity escalations (no feasible slot, approval only, perishable) also ask the facility
    scheduler, and its proposal goes into the record's recommended action. It never books."""

    def run() -> HandoffRecord:
        sc = repo.load_shipment_context(ctx.conn, inp.shipment_id) if inp.shipment_id else None
        note = None
        if sc is not None and inp.reason in SCHEDULER_REASONS:
            try:
                proposal = propose_sequence(
                    ctx,
                    SequenceInput(
                        facility_id=sc.facility_id, shipment_id=sc.shipment_id, facts=inp.facts
                    ),
                    key=f"{key}:propose_sequence",
                )
                note = scheduling.recommendation(proposal, sc.shipment_id)
            except Exception:  # rule 6: the proposal is an extra; the hand-off always happens
                log.exception("scheduler failed during escalation; handing off without it")
                note = None
        return escalation.escalate(
            ctx.conn,
            inp.reason,
            key=key,
            clock=ctx.clock,
            thread_id=ctx.thread_id,
            ctx=sc,
            facts=inp.facts,
            options_tried=list(inp.options_tried),
            needs_approval=list(inp.needs_approval),
            scheduler_note=note,
        )

    return run_idempotent(ctx, "escalate", key, HandoffRecord, run)


def propose_sequence(ctx: ToolContext, inp: SequenceInput, *, key: str) -> SequenceProposal:
    """Facility-level scheduling tool (decision 8): every live truck at the facility, structured
    data only. Proposes an order; never holds or books anything."""

    def run() -> SequenceProposal:
        now = ctx.clock.now()
        facts = {inp.shipment_id: inp.facts} if inp.shipment_id and inp.facts else None
        trucks = schedule_run.load_trucks(ctx.conn, inp.facility_id, now, ctx.settings, facts=facts)
        snap = repo.load_facility_snapshot(ctx.conn, inp.facility_id, now)
        return scheduling.propose_sequence(snap, trucks, now, ctx.settings, inp.rule)

    return run_idempotent(ctx, "propose_sequence", key, SequenceProposal, run)


REGISTRY = {
    "identify_shipment": identify_shipment,
    "get_current_appointment": get_current_appointment,
    "search_options": search_options,
    "hold_option": hold_option,
    "confirm_hold": confirm_hold,
    "release_hold": release_hold,
    "check_status": check_status,
    "escalate": escalate,
    "propose_sequence": propose_sequence,
}
