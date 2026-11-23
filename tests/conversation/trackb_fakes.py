"""Track B test support: a minimal stand-in for Track A's repo/domain/capacity, built straight from
seed rows. Reduced to fixtures once Track A's real modules land."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from setuhaul.contracts import (
    AppointmentView,
    Confidence,
    ConfirmOutcome,
    ConfirmResult,
    EtaEstimate,
    EtaSource,
    HoldOutcome,
    HoldResult,
    ShipmentContext,
    SlotOption,
    Verdict,
)

LIVE = ("PENDING_CONFIRMATION", "CONFIRMED", "IN_PROGRESS")


def _dt(raw: str | None) -> datetime | None:
    return datetime.fromisoformat(raw) if raw else None


def shipment_context(conn: sqlite3.Connection, shipment_id: str) -> ShipmentContext | None:
    s = conn.execute(
        "SELECT s.*, f.facility_name FROM shipments s "
        "JOIN facilities f ON f.facility_id = s.destination_facility_id WHERE shipment_id = ?",
        (shipment_id,),
    ).fetchone()
    if s is None:
        return None
    a = conn.execute(
        "SELECT a.appointment_id, a.slot_id, sl.dock_id, d.dock_code, sl.slot_start_ts, "
        "sl.slot_end_ts, a.appointment_status FROM appointments a "
        "JOIN appointment_slots sl ON sl.slot_id = a.slot_id "
        "JOIN docks d ON d.dock_id = sl.dock_id "
        "WHERE a.shipment_id = ? AND a.is_current = 1 "
        "AND a.appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS')",
        (shipment_id,),
    ).fetchone()
    gate = conn.execute(
        "SELECT gate_in_ts FROM facility_checkins WHERE shipment_id = ?", (shipment_id,)
    ).fetchone()
    appt = (
        AppointmentView(
            appointment_id=a[0],
            slot_id=a[1],
            dock_id=a[2],
            dock_code=a[3],
            slot_start=_dt(a[4]),
            slot_end=_dt(a[5]),
            status=a[6],
        )
        if a
        else None
    )
    return ShipmentContext(
        shipment_id=s["shipment_id"],
        driver_id=s["driver_id"],
        vehicle_id=s["vehicle_id"],
        facility_id=s["destination_facility_id"],
        facility_name=s["facility_name"],
        required_dock_type=s["required_dock_type"],
        temperature_control_required=bool(s["temperature_control_required"]),
        load_weight_kg=s["load_weight_kg"],
        expected_unload_min=s["expected_unload_min"],
        priority_code=s["priority_code"],
        product_category=s["product_category"],
        current_status=s["current_status"],
        original_eta=_dt(s["original_eta_ts"]),
        latest_eta=_dt(s["latest_eta_ts"]),
        gate_in_ts=_dt(gate[0]) if gate else None,
        current_appointment=appt,
    )


def live_shipments(conn: sqlite3.Connection, driver_id: str) -> list[ShipmentContext]:
    ids = [
        r[0]
        for r in conn.execute(
            "SELECT shipment_id FROM shipments WHERE driver_id = ? "
            "AND current_status NOT IN ('COMPLETED','CANCELLED') ORDER BY original_eta_ts",
            (driver_id,),
        )
    ]
    return [c for c in (shipment_context(conn, i) for i in ids) if c]


def option(
    shipment_id: str,
    dock_code: str,
    start: datetime,
    *,
    slot_id: str | None = None,
    verdict: Verdict = Verdict.FEASIBLE,
    gate_min: int = 10,
    unload_min: int = 60,
    rank: int | None = None,
    reasons: tuple = (),
) -> SlotOption:
    slot_id = slot_id or f"SLOT-{dock_code}-{start:%H%M}"
    return SlotOption(
        option_id=f"{shipment_id}:{slot_id}",
        shipment_id=shipment_id,
        facility_id="FAC-JAI-01",
        dock_id=f"DOCK-JAI-{dock_code}",
        dock_code=dock_code,
        slot_ids=(slot_id,),
        slot_start=start,
        report_by=start - timedelta(minutes=gate_min),
        unload_start=start,
        unload_end=start + timedelta(minutes=unload_min),
        verdict=verdict,
        reasons=reasons,
        rank=rank,
    )


def eta_estimate(shipment_id: str, at: datetime) -> EtaEstimate:
    return EtaEstimate(
        shipment_id=shipment_id,
        earliest=at,
        latest=at,
        confidence=Confidence.HIGH,
        source=EtaSource.MESSAGE,
        basis="test",
    )


def held(opt: SlotOption, hold_id: str = "HOLD-1", expires: datetime | None = None) -> HoldResult:
    return HoldResult(outcome=HoldOutcome.HELD, hold_id=hold_id, option=opt, expires_at=expires)


def confirmed(opt: SlotOption, appointment_id: str = "APT-NEW") -> ConfirmResult:
    return ConfirmResult(
        outcome=ConfirmOutcome.CONFIRMED, appointment_id=appointment_id, option=opt
    )
