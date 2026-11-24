"""Hand-off records for cases with no safe automatic outcome (decisions 10 and 12).

`escalate()` builds a record a coordinator can act on without opening the chat, stores it in
`handoffs` (idempotent by key) and routes it. Delivery is checked, not assumed: the recipient
must be an active, named `facility_contacts` row with a phone or email that is on duty now.
Otherwise the case goes to the ops queue, flagged (A22: OM004 went to an address that exists
nowhere; A30: Jaipur has no after-hours contact on file).
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, time

from setuhaul.clock import Clock
from setuhaul.contracts import (
    DriverFacts,
    EscalationReason,
    HandoffRecord,
    ShipmentContext,
    SlotOption,
    Urgency,
)
from setuhaul.db import transaction
from setuhaul.log import bind, get_logger

log = get_logger(__name__)

# Day contacts are on duty from facility open until this time; after it only night roles count.
# The seed has no shift hours, so 18:00 is our assumption (U3).
AFTER_HOURS_FROM = time(18, 0)
DAY_ROLE_PREFERENCE = ("SHIFT_MANAGER", "WAREHOUSE_COORDINATOR", "GATE_SUPERVISOR")
NIGHT_ROLE_MARKERS = ("NIGHT", "AFTER_HOURS")

_REASON_TEXT = {
    EscalationReason.NO_FEASIBLE_SLOT: "no feasible slot remains today",
    EscalationReason.NEEDS_APPROVAL: "the only options left need a person's approval",
    EscalationReason.PERISHABLE_URGENT: "temperature-controlled load with no usable slot",
    EscalationReason.CONTRADICTORY_DATA: "the records contradict each other",
    EscalationReason.SHIPMENT_UNRESOLVED: "the shipment could not be identified",
    EscalationReason.SAFETY: "the driver reported a safety concern",
    EscalationReason.LLM_FAILURE: "the assistant could not process the message",
    EscalationReason.DRIVER_REQUEST: "the driver asked for a person",
}


def _hhmm(dt: datetime | None) -> str:
    return f"{dt:%H:%M}" if dt else "unknown"


def _option_text(o: SlotOption) -> str:
    text = f"{o.dock_code} {_hhmm(o.slot_start)}"
    if o.reasons:
        text += " (" + ", ".join(r.value.lower().replace("_", " ") for r in o.reasons) + ")"
    return text


def _is_after_hours(now: datetime, open_time: str | None) -> bool:
    t = now.timetz().replace(tzinfo=None)
    opens = time.fromisoformat(open_time) if open_time else time(6, 0)
    return t >= AFTER_HOURS_FROM or t < opens


def _route(conn: sqlite3.Connection, facility_id: str | None, now: datetime) -> sqlite3.Row | None:
    """The on-duty, reachable contact for the facility, or None (→ ops queue)."""
    if facility_id is None:
        return None
    fac = conn.execute(
        "SELECT open_time FROM facilities WHERE facility_id = ?", (facility_id,)
    ).fetchone()
    contacts = conn.execute(
        "SELECT contact_id, contact_role, contact_name, email, phone FROM facility_contacts "
        "WHERE facility_id = ? AND active_flag = 1 "
        "AND (COALESCE(TRIM(phone), '') <> '' OR COALESCE(TRIM(email), '') <> '') "
        "AND contact_name NOT LIKE 'Vacant%' ORDER BY contact_id",
        (facility_id,),
    ).fetchall()
    if _is_after_hours(now, fac["open_time"] if fac else None):
        night = [c for c in contacts if any(m in c["contact_role"] for m in NIGHT_ROLE_MARKERS)]
        return night[0] if night else None
    day = [c for c in contacts if not any(m in c["contact_role"] for m in NIGHT_ROLE_MARKERS)]
    day.sort(
        key=lambda c: (
            DAY_ROLE_PREFERENCE.index(c["contact_role"])
            if c["contact_role"] in DAY_ROLE_PREFERENCE
            else len(DAY_ROLE_PREFERENCE)
        )
    )
    return day[0] if day else None


def _urgency(reason: EscalationReason, ctx: ShipmentContext | None) -> Urgency:
    if reason in (EscalationReason.SAFETY, EscalationReason.PERISHABLE_URGENT):
        return Urgency.URGENT
    if ctx is not None and ctx.temperature_control_required:
        return Urgency.URGENT
    return Urgency.NORMAL


def _recommended_action(
    reason: EscalationReason,
    ctx: ShipmentContext | None,
    needs_approval: list[SlotOption],
    phone: str | None,
) -> str:
    call = f"Call the driver on {phone}." if phone else "Contact the driver."
    approvals = ", ".join(_option_text(o) for o in needs_approval[:3])
    if reason is EscalationReason.SAFETY:
        return f"{call} First check the driver is safe; discuss the slot only after that."
    if reason is EscalationReason.SHIPMENT_UNRESOLVED:
        return f"{call} Confirm which shipment the message is about, then reply in the chat."
    if reason is EscalationReason.LLM_FAILURE:
        return f"Read the chat and reply to the driver yourself. {call}"
    if reason is EscalationReason.CONTRADICTORY_DATA:
        return f"Check the shipment and appointment records before any rebooking. {call}"
    if reason is EscalationReason.DRIVER_REQUEST:
        return f"{call} The driver asked to speak to a person."
    load = ""
    if ctx is not None and ctx.temperature_control_required:
        load = (
            f"Cold-chain load ({ctx.product_category}): decide within 30 minutes whether to "
            "approve an after-hours unload, divert, or keep the truck refrigerated overnight. "
        )
    if approvals:
        return (
            f"{load}Approve one of: {approvals}, or book the first feasible slot tomorrow "
            f"morning. {call}"
        )
    return f"{load}No slot fits today: approve an after-hours unload or rebook tomorrow. {call}"


def _summary(
    reason: EscalationReason,
    ctx: ShipmentContext | None,
    facts: DriverFacts | None,
    contact: sqlite3.Row | None,
    facility_id: str | None,
    after_hours: bool,
) -> str:
    parts: list[str] = []
    if ctx is not None:
        appt = ctx.current_appointment
        parts.append(
            f"{ctx.shipment_id}: {ctx.product_category}, {ctx.required_dock_type} dock, "
            f"{ctx.load_weight_kg} kg, priority {ctx.priority_code}, to {ctx.facility_name}."
        )
        parts.append(
            "Current appointment: "
            + (f"{appt.dock_code} {_hhmm(appt.slot_start)} ({appt.status})." if appt else "none.")
        )
    else:
        parts.append("Shipment not identified.")
    if facts is not None:
        eta = facts.eta_time or (
            f"{facts.eta_window[0]}-{facts.eta_window[1]}" if facts.eta_window else None
        )
        bits = [f"ETA {eta}" if eta else None]
        if facts.delay_minutes is not None:
            bits.append(f"late by {facts.delay_minutes} min")
        if facts.delay_reason:
            bits.append(f"cause {facts.delay_reason.lower()}")
        if facts.latest_finish:
            bits.append(f"must leave by {facts.latest_finish}")
        said = ", ".join(b for b in bits if b)
        if said:
            parts.append(f"Driver says: {said}.")
    parts.append(f"Escalated because {_REASON_TEXT[reason]}.")
    if contact is None and facility_id is not None:
        if after_hours:
            parts.append(
                "No after-hours contact is on file for this facility (A30): sent to the ops queue."
            )
        else:
            parts.append("No reachable contact is on file for this facility: sent to ops queue.")
    return " ".join(parts)


def _facts_dict(
    ctx: ShipmentContext | None, facts: DriverFacts | None, phone: str | None
) -> dict[str, str | int | bool | None]:
    out: dict[str, str | int | bool | None] = {"driver_phone": phone}
    if ctx is not None:
        out.update(
            shipment_id=ctx.shipment_id,
            driver_id=ctx.driver_id,
            required_dock_type=ctx.required_dock_type,
            temperature_control_required=ctx.temperature_control_required,
            load_weight_kg=ctx.load_weight_kg,
            expected_unload_min=ctx.expected_unload_min,
            current_status=ctx.current_status,
        )
    if facts is not None:
        out.update(
            eta_time=facts.eta_time,
            eta_window="-".join(facts.eta_window) if facts.eta_window else None,
            delay_minutes=facts.delay_minutes,
            delay_reason=facts.delay_reason,
            cause_resolved=facts.cause_resolved,
            latest_finish=facts.latest_finish,
            safety_concern=facts.safety_concern,
            language=facts.language,
        )
    return out


def handoff_id_for(key: str) -> str:
    return "HO-" + hashlib.sha256(key.encode()).hexdigest()[:12].upper()


def escalate(
    conn: sqlite3.Connection,
    reason: EscalationReason,
    *,
    key: str,
    clock: Clock,
    thread_id: str | None,
    ctx: ShipmentContext | None,
    facts: DriverFacts | None,
    options_tried: list[SlotOption],
    needs_approval: list[SlotOption],
    scheduler_note: str | None = None,
) -> HandoffRecord:
    """Build, store (handoffs) and route the record. The recipient must be an active
    facility_contacts row with a phone or email; otherwise OPS_QUEUE, flagged (A22, A30).
    Perishable loads are URGENT. `scheduler_note` (decision 8) is appended to the recommended
    action."""
    shipment_id = ctx.shipment_id if ctx else None
    with bind(thread_id=thread_id, shipment_id=shipment_id, request_id=key):
        existing = conn.execute(
            "SELECT record_json FROM handoffs WHERE idempotency_key = ?", (key,)
        ).fetchone()
        if existing is not None:
            log.info("escalation replayed", extra={})
            return HandoffRecord.model_validate_json(existing[0])

        now = clock.now()
        facility_id = ctx.facility_id if ctx else None
        phone = None
        if ctx is not None:
            row = conn.execute(
                "SELECT phone FROM drivers WHERE driver_id = ?", (ctx.driver_id,)
            ).fetchone()
            phone = row[0] if row else None
        fac = (
            conn.execute(
                "SELECT open_time FROM facilities WHERE facility_id = ?", (facility_id,)
            ).fetchone()
            if facility_id
            else None
        )
        after_hours = _is_after_hours(now, fac["open_time"] if fac else None)
        contact = _route(conn, facility_id, now)
        record = HandoffRecord(
            handoff_id=handoff_id_for(key),
            reason=reason,
            urgency=_urgency(reason, ctx),
            thread_id=thread_id,
            shipment_id=shipment_id,
            facility_id=facility_id,
            summary=_summary(reason, ctx, facts, contact, facility_id, after_hours),
            facts=_facts_dict(ctx, facts, phone),
            options_tried=tuple(options_tried),
            needs_approval_options=tuple(needs_approval),
            recommended_action=" ".join(
                x
                for x in (_recommended_action(reason, ctx, needs_approval, phone), scheduler_note)
                if x
            ),
            recipient_contact_id=contact["contact_id"] if contact else None,
            delivery_status="DELIVERED" if contact else "OPS_QUEUE",
            created_at=now,
        )
        with transaction(conn):
            conn.execute(
                "INSERT INTO handoffs (handoff_id, thread_id, shipment_id, facility_id, "
                "reason_code, urgency, recipient_contact_id, delivery_status, record_json, "
                "idempotency_key, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(idempotency_key) DO NOTHING",
                (
                    record.handoff_id,
                    thread_id,
                    shipment_id,
                    facility_id,
                    reason.value,
                    record.urgency.value,
                    record.recipient_contact_id,
                    record.delivery_status,
                    record.model_dump_json(),
                    key,
                    now.isoformat(),
                ),
            )
        stored = conn.execute(
            "SELECT record_json FROM handoffs WHERE idempotency_key = ?", (key,)
        ).fetchone()
        log.info(
            "escalated %s urgency=%s delivery=%s",
            reason.value,
            record.urgency.value,
            record.delivery_status,
        )
        return HandoffRecord.model_validate_json(stored[0])


def recipient_label(conn: sqlite3.Connection, record: HandoffRecord) -> str:
    """Plain words for the driver: who has the case."""
    if record.recipient_contact_id:
        row = conn.execute(
            "SELECT contact_name, contact_role FROM facility_contacts WHERE contact_id = ?",
            (record.recipient_contact_id,),
        ).fetchone()
        if row:
            role = row["contact_role"].replace("_", " ").lower()
            return f"{row['contact_name']} ({role})"
    return "our operations team"
