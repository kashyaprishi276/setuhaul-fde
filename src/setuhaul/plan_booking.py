"""D29 (amends D25): a shipment planned on the portal gets its dock slot from code, at once.

Right after `planning.create_shipment` commits, `book_new_shipment` runs the driver chat's own
search for the planned ETA (`tools.search_options`: feasibility, then priority ranking) and books
the top-ranked FEASIBLE option through the same guarded path every booking uses
(`capacity.hold_option` → `capacity.confirm_hold`: BEGIN IMMEDIATE, re-check at commit, the
partial unique index). The appointment's booking_source is PLANNER, like the seed's planned
bookings. If another truck takes the slot between search and hold, the next option is tried, and
when all tried options were lost that way, code searches again on fresh rows.

No FEASIBLE option means no booking: code opens a hand-off case with the reason the driver chat
would give (PERISHABLE_URGENT for a temperature-controlled load, NEEDS_APPROVAL when only
approval options are left, else NO_FEASIBLE_SLOT), so a person decides on /cases (rule 6).

Two transactions follow the create, each atomic. Every step's key is derived from the create
request's Idempotency-Key (`plan:<key>:…`), so a retry replays the same search, hold, booking or
hand-off and never makes a second one. Delays afterwards go through the driver chat, which offers
new slots and rebooks only after the driver's YES (decision 5 unchanged).
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from typing import Any, Literal

from setuhaul import capacity, repo, tools
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.contracts import ConfirmOutcome, EscalationReason, HoldOutcome
from setuhaul.log import bind, get_logger

log = get_logger(__name__)

SOURCE = "PLANNER"
KEY_PREFIX = "plan:"
MAX_TRIES = 3  # ranked options tried per search when a slot is taken between search and hold
MAX_ROUNDS = 5  # fresh searches while other trucks keep winning the race for the top options


@dataclass(frozen=True)
class PlanBooking:
    status: Literal["BOOKED", "HANDED_OFF"]
    appointment_id: str | None = None
    slot_id: str | None = None
    dock_code: str | None = None
    slot_start: str | None = None
    report_by: str | None = None
    handoff_id: str | None = None
    reason: str | None = None
    summary: str | None = None
    recommended_action: str | None = None

    def out(self) -> dict[str, Any]:
        return asdict(self)


def book_new_shipment(
    conn: sqlite3.Connection, shipment_id: str, *, key: str, clock: Clock, settings: Settings
) -> PlanBooking:
    """Book the top-ranked FEASIBLE slot for the planned ETA, or open a hand-off. Idempotent by
    `key` (the create request's Idempotency-Key)."""
    base = f"{KEY_PREFIX}{key}"
    tctx = tools.ToolContext(conn=conn, clock=clock, settings=settings, thread_id=None)
    with bind(shipment_id=shipment_id, request_id=key):
        for rnd in range(MAX_ROUNDS):
            found = tools.search_options(
                tctx, tools.SearchInput(shipment_id=shipment_id), key=f"{base}:search:{rnd}"
            )
            lost_race = False
            for i, option in enumerate(found.options[:MAX_TRIES]):
                step = f"{rnd}:{i}"
                hold = capacity.hold_option(
                    conn,
                    option,
                    key=f"{base}:hold:{step}",
                    thread_id=None,
                    clock=clock,
                    settings=settings,
                )
                if hold.outcome is not HoldOutcome.HELD or hold.hold_id is None:
                    lost_race |= hold.outcome is HoldOutcome.TAKEN_BY_OTHER
                    log.info("plan booking: %s %s, trying the next", option.option_id, hold.outcome)
                    continue
                done = capacity.confirm_hold(
                    conn,
                    hold.hold_id,
                    key=f"{base}:confirm:{step}",
                    clock=clock,
                    settings=settings,
                    source=SOURCE,
                    replaced_by="planner booking",
                )
                if done.outcome is ConfirmOutcome.CONFIRMED and done.option is not None:
                    o = done.option
                    log.info("plan booking: booked %s %s", o.dock_code, o.slot_ids[0])
                    return PlanBooking(
                        status="BOOKED",
                        appointment_id=done.appointment_id,
                        slot_id=o.slot_ids[0],
                        dock_code=o.dock_code,
                        slot_start=o.slot_start.isoformat(),
                        report_by=o.report_by.isoformat(),
                    )
                capacity.release_hold(conn, hold.hold_id, key=f"{base}:release:{step}", clock=clock)
                log.info("plan booking: confirm %s at %s, trying the next", done.outcome, step)
            if not lost_race:  # nothing was taken from under us: the search's answer stands
                break

        sc = repo.load_shipment_context(conn, shipment_id)
        if sc is not None and sc.temperature_control_required:
            reason = EscalationReason.PERISHABLE_URGENT
        elif found.needs_approval:
            reason = EscalationReason.NEEDS_APPROVAL
        else:
            reason = EscalationReason.NO_FEASIBLE_SLOT
        record = tools.escalate(
            tctx,
            tools.EscalateInput(
                reason=reason,
                shipment_id=shipment_id,
                options_tried=found.options,
                needs_approval=found.needs_approval,
            ),
            key=f"{base}:escalate",
        )
        log.info("plan booking: no slot, handed off %s as %s", record.handoff_id, reason)
        return PlanBooking(
            status="HANDED_OFF",
            handoff_id=record.handoff_id,
            reason=reason.value,
            summary=record.summary,
            recommended_action=record.recommended_action,
        )
