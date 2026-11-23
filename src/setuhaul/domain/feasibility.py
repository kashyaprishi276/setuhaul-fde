"""Is a start slot feasible for this shipment, and why not (decision 4)? Pure.

Timing rule (STATUS.md I2 + I4 + I6 + I7):
  unload_start  = max(slot start, eta.latest + gate_to_dock_min, now)
  unload_end    = unload_start + expected_unload_min + dock_turnover_min
  slots needed  = consecutive slots on the same dock from the start slot until unload_end (I5)
  INFEASIBLE    if a needed slot is blocked, claimed or under an outage; dock type, reefer or weight
                fail; unload_start > slot start + no-show grace; outside opening hours; after the
                driver's latest finish
  NEEDS_APPROVAL if unload_start > last new start (RULE005) or the unload finishes after close
                (assumed); only when nothing makes the option infeasible

Compatibility comes from dock attributes (type, refrigeration, weight), never from facility rules
alone (A16). A standard load may use a reefer or heavy dock; such options are marked `scarce` so
priority can protect them for the trucks that have no alternative.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from setuhaul.config import Settings
from setuhaul.contracts import (
    DockView,
    EtaEstimate,
    FacilitySnapshot,
    Reason,
    ShipmentContext,
    SlotOption,
    SlotView,
    Verdict,
)

APPROVAL_REASONS = frozenset({Reason.STARTS_AFTER_LAST_START, Reason.FINISHES_AFTER_CLOSE})


def _on_day(day: datetime, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def needs_reefer(ctx: ShipmentContext) -> bool:
    return ctx.temperature_control_required or ctx.required_dock_type == "REEFER"


def is_scarce_for(ctx: ShipmentContext, dock: DockView) -> bool:
    """A reefer or heavy dock the shipment does not itself need: another truck may have no
    alternative to it."""
    if dock.dock_type == "REEFER" or dock.supports_refrigerated:
        return not needs_reefer(ctx)
    if dock.dock_type == "HEAVY":
        return ctx.required_dock_type != "HEAVY"
    return False


def _evaluate(
    ctx: ShipmentContext,
    eta: EtaEstimate,
    snapshot: FacilitySnapshot,
    dock: DockView,
    slots: list[SlotView],
    i: int,
    now: datetime,
    settings: Settings,
    latest_finish: datetime | None,
) -> SlotOption:
    gate = timedelta(minutes=settings.gate_to_dock_min)
    work = timedelta(minutes=ctx.expected_unload_min)
    turnover = timedelta(minutes=settings.dock_turnover_min)
    first = slots[i]

    unload_start = max(first.start, eta.latest + gate, now)
    work_end = unload_start + work
    unload_end = work_end + turnover
    open_dt = _on_day(first.start, snapshot.open_time)
    close_dt = _on_day(first.start, snapshot.close_time)

    reasons: list[Reason] = []

    def add(r: Reason) -> None:
        if r not in reasons:
            reasons.append(r)

    if snapshot.facility_id != ctx.facility_id:
        add(Reason.WRONG_FACILITY)

    # Compatibility (A16: from dock attributes).
    if needs_reefer(ctx) and not dock.supports_refrigerated:
        add(Reason.REEFER_REQUIRED)
    if ctx.required_dock_type == "HEAVY" and dock.dock_type != "HEAVY":
        add(Reason.DOCK_TYPE_MISMATCH)
    if ctx.load_weight_kg > dock.max_vehicle_weight_kg:
        add(Reason.OVERWEIGHT)
    if dock.dock_status != "ACTIVE":
        add(Reason.DOCK_UNAVAILABLE)

    # Consecutive slots the unload occupies (I5).
    span = [first]
    j = i
    while span[-1].end < unload_end and j + 1 < len(slots) and slots[j + 1].start == span[-1].end:
        j += 1
        span.append(slots[j])
    if span[-1].end < unload_end and span[-1].end < close_dt:
        add(Reason.NEXT_SLOT_UNAVAILABLE)  # the grid has a gap or ends before close

    for k, s in enumerate(span):
        blocked = s.slot_status != "OPEN"
        taken = s.claimed_by_shipment not in (None, ctx.shipment_id)
        if k == 0:
            if blocked:
                add(Reason.SLOT_BLOCKED)
            if taken:
                add(Reason.SLOT_TAKEN)
        elif blocked or taken:
            add(Reason.NEXT_SLOT_UNAVAILABLE)

    for o in snapshot.outages:
        if (
            o.dock_id == dock.dock_id
            and o.start < unload_end
            and (o.end is None or o.end > unload_start)
        ):
            add(Reason.DOCK_UNAVAILABLE)

    # Timing.
    grace = timedelta(minutes=snapshot.no_show_grace_min)
    if unload_start > first.start + grace or unload_start >= first.end:
        add(Reason.SLOT_ALREADY_STARTED)
    if unload_start < open_dt or unload_start >= close_dt:
        add(Reason.OUTSIDE_OPENING_HOURS)
    if latest_finish is not None and work_end > latest_finish:
        add(Reason.AFTER_DRIVER_DEADLINE)

    # Only a person may approve these (RULE005, I6). "After 21:00" means strictly later (A17).
    if snapshot.last_new_start and unload_start > _on_day(first.start, snapshot.last_new_start):
        add(Reason.STARTS_AFTER_LAST_START)
    if work_end > close_dt:
        add(Reason.FINISHES_AFTER_CLOSE)

    if any(r not in APPROVAL_REASONS for r in reasons):
        verdict = Verdict.INFEASIBLE
    elif reasons:
        verdict = Verdict.NEEDS_APPROVAL
    else:
        verdict = Verdict.FEASIBLE

    return SlotOption(
        option_id=f"{ctx.shipment_id}:{first.slot_id}",
        shipment_id=ctx.shipment_id,
        facility_id=snapshot.facility_id,
        dock_id=dock.dock_id,
        dock_code=dock.dock_code,
        slot_ids=tuple(s.slot_id for s in span),
        slot_start=first.start,
        report_by=unload_start - gate,
        unload_start=unload_start,
        unload_end=unload_end,
        verdict=verdict,
        reasons=tuple(reasons),
        scarce=is_scarce_for(ctx, dock),
    )


def evaluate_options(
    ctx: ShipmentContext,
    eta: EtaEstimate,
    snapshot: FacilitySnapshot,
    now: datetime,
    settings: Settings,
    latest_finish: datetime | None = None,
) -> list[SlotOption]:
    """One SlotOption per candidate start slot at the shipment's facility, each with a verdict
    and reasons, sorted by unload_start. Callers filter by verdict."""
    docks = {d.dock_id: d for d in snapshot.docks}
    by_dock: dict[str, list[SlotView]] = defaultdict(list)
    for s in snapshot.slots:
        by_dock[s.dock_id].append(s)
    options: list[SlotOption] = []
    for dock_id, slots in by_dock.items():
        slots.sort(key=lambda s: s.start)
        dock = docks[dock_id]
        for i in range(len(slots)):
            options.append(
                _evaluate(ctx, eta, snapshot, dock, slots, i, now, settings, latest_finish)
            )
    options.sort(key=lambda o: (o.unload_start, o.slot_start, o.dock_code))
    return options
