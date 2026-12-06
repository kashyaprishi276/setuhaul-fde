"""Round 4 WP6: the Shipments page (`/shipments`) and its read-only list, `GET /api/shipments`.
Round 5 WP7 (D25): `POST /api/shipments` plans a new shipment (setuhaul.planning: validated by
code, one atomic idempotent insert plus its audit record, never a hold or a booking) and
`GET /api/shipments/form` gives the form its pick lists (read-only).

The same list feeds the Driver app (`?driver_id=`): trip card, dock appointment strip and the
read-only journey stepper. Every field is a stored row (shipments, drivers, vehicles, facilities,
facility_checkins, the current live appointment via repo, and an ACTIVE hold that has not passed
its expires_at). Nothing here decides capacity; only POST /api/shipments writes (planning.py).
Registered by one line in web/app.py create_app; the passcode gate there covers every path.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from importlib import resources
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from setuhaul import db, plan_booking, planning, repo
from setuhaul.clock import Clock
from setuhaul.config import Settings
from setuhaul.log import bind, get_logger

log = get_logger("web.shipments")

FINISHED = ("COMPLETED", "CANCELLED")
# The read-only stepper: In transit → At gate → In yard → Unloading → Done.
STEPS = (
    ("IN_TRANSIT", "In transit"),
    ("AT_GATE", "At gate"),
    ("IN_YARD", "In yard"),
    ("UNLOADING", "Unloading"),
    ("DONE", "Done"),
)
# Shipment status → the furthest step it implies when no check-in row says more.
_STATUS_STAGE = {
    "IN_TRANSIT": "IN_TRANSIT",
    "AT_GATE": "AT_GATE",
    "WAITING": "IN_YARD",
    "IN_DOCK": "UNLOADING",
    "COMPLETED": "DONE",
}
_ORDER = [k for k, _ in STEPS]

_SQL = """
SELECT s.shipment_id, s.order_reference, s.current_status, s.priority_code, s.product_category,
       s.load_weight_kg, s.pallet_count, s.required_dock_type, s.temperature_control_required,
       s.expected_unload_min, s.origin_name, s.origin_city, s.customer_name,
       s.original_eta_ts, s.latest_eta_ts,
       f.facility_id, f.facility_name, f.city AS facility_city, f.open_time, f.close_time,
       d.driver_id, d.driver_name, d.phone, d.home_base_city,
       v.vehicle_id, v.registration_number, v.vehicle_type_code, v.refrigeration_capable,
       c.gate_in_ts, c.yard_queue_enter_ts, c.dock_in_ts, c.unload_start_ts, c.unload_end_ts,
       c.gate_out_ts, c.queue_state, c.queue_position, c.arrival_state,
       c.checkin_id
FROM shipments s
JOIN facilities f ON f.facility_id = s.destination_facility_id
JOIN drivers d ON d.driver_id = s.driver_id
JOIN vehicles v ON v.vehicle_id = s.vehicle_id
LEFT JOIN facility_checkins c ON c.shipment_id = s.shipment_id
"""

_HOLD_SQL = """
SELECT h.hold_id, h.first_slot_id, h.unload_start_ts, h.unload_end_ts, h.expires_at, k.dock_code,
       sl.slot_start_ts
FROM holds h JOIN docks k ON k.dock_id = h.dock_id
JOIN appointment_slots sl ON sl.slot_id = h.first_slot_id
WHERE h.shipment_id = ? AND h.hold_status = 'ACTIVE'
ORDER BY h.created_at DESC LIMIT 1
"""


def journey(status: str, checkin: dict[str, str | None]) -> dict[str, Any]:
    """The stepper's stage, from the check-in timestamps first and the shipment status second.

    Display only: it reads what the gate and dock already recorded. `checkin` keys: gate_in,
    yard_in, dock_in, unload_start, unload_end, gate_out (missing keys count as not recorded)."""
    at = {
        "AT_GATE": checkin.get("gate_in"),
        "IN_YARD": checkin.get("yard_in"),
        "UNLOADING": checkin.get("dock_in") or checkin.get("unload_start"),
        "DONE": checkin.get("unload_end") or checkin.get("gate_out"),
    }
    if status == "CANCELLED":
        stage = "CANCELLED"
    else:
        reached = [k for k in _ORDER if at.get(k)]
        candidates = [_STATUS_STAGE[status]] if status in _STATUS_STAGE else []
        candidates += reached
        stage = max(candidates, key=_ORDER.index) if candidates else "ASSIGNED"
    steps = [{"key": k, "label": label, "at": at.get(k)} for k, label in STEPS]
    return {"stage": stage, "steps": steps}


def _hold(conn: sqlite3.Connection, shipment_id: str, now: datetime) -> dict[str, Any] | None:
    row = conn.execute(_HOLD_SQL, (shipment_id,)).fetchone()
    # A hold past expires_at is gone for display even before lazy expiry runs (as on the board).
    if row is None or datetime.fromisoformat(row["expires_at"]) <= now:
        return None
    claimed = [
        c[0]
        for c in conn.execute(
            "SELECT slot_id FROM slot_claims WHERE hold_id = ? AND claim_status = 'ACTIVE' "
            "ORDER BY seq",
            (row["hold_id"],),
        )
    ]
    return {
        "hold_id": row["hold_id"],
        "slot_id": row["first_slot_id"],
        "claimed_slot_ids": claimed,
        "dock_code": row["dock_code"],
        "start": row["slot_start_ts"],
        "unload_start": row["unload_start_ts"],
        "unload_end": row["unload_end_ts"],
        "expires_at": row["expires_at"],
    }


def _appointment(conn: sqlite3.Connection, shipment_id: str) -> dict[str, Any] | None:
    sc = repo.load_shipment_context(conn, shipment_id)
    a = sc.current_appointment if sc else None
    if a is None:
        return None
    return {
        "appointment_id": a.appointment_id,
        "slot_id": a.slot_id,
        "dock_code": a.dock_code,
        "start": a.slot_start.isoformat(),
        "end": a.slot_end.isoformat(),
        "status": a.status,
    }


def _delay_min(planned: str, latest: str | None) -> int | None:
    if latest is None:
        return None
    delta = datetime.fromisoformat(latest) - datetime.fromisoformat(planned)
    return round(delta.total_seconds() / 60)


def _row(conn: sqlite3.Connection, r: sqlite3.Row, now: datetime) -> dict[str, Any]:
    checkin = {
        "gate_in": r["gate_in_ts"],
        "yard_in": r["yard_queue_enter_ts"],
        "dock_in": r["dock_in_ts"],
        "unload_start": r["unload_start_ts"],
        "unload_end": r["unload_end_ts"],
        "gate_out": r["gate_out_ts"],
        "queue_state": r["queue_state"],
        "queue_position": r["queue_position"],
        "arrival_state": r["arrival_state"],
    }
    return {
        "shipment_id": r["shipment_id"],
        "order_reference": r["order_reference"],
        "status": r["current_status"],
        "priority": r["priority_code"],
        "customer_name": r["customer_name"],
        "origin": {"name": r["origin_name"], "city": r["origin_city"]},
        "cargo": {
            "product_category": r["product_category"],
            "load_weight_kg": r["load_weight_kg"],
            "pallet_count": r["pallet_count"],
            "required_dock_type": r["required_dock_type"],
            "temperature_control_required": bool(r["temperature_control_required"]),
        },
        "expected_unload_min": r["expected_unload_min"],
        "planned_eta": r["original_eta_ts"],
        "latest_eta": r["latest_eta_ts"],
        "delay_min": _delay_min(r["original_eta_ts"], r["latest_eta_ts"]),
        "facility": {
            "facility_id": r["facility_id"],
            "name": r["facility_name"],
            "city": r["facility_city"],
            "open_time": r["open_time"],
            "close_time": r["close_time"],
        },
        "driver": {
            "driver_id": r["driver_id"],
            "name": r["driver_name"],
            "phone": r["phone"],
            "home_base_city": r["home_base_city"],
        },
        "vehicle": {
            "vehicle_id": r["vehicle_id"],
            "registration": r["registration_number"],
            "type": r["vehicle_type_code"],
            "refrigerated": bool(r["refrigeration_capable"]),
        },
        "appointment": _appointment(conn, r["shipment_id"]),
        "hold": _hold(conn, r["shipment_id"], now),
        "checkin": checkin if r["checkin_id"] else None,
        "journey": journey(r["current_status"], checkin),
    }


def list_shipments(
    conn: sqlite3.Connection,
    now: datetime,
    scope: Literal["active", "all"] = "active",
    driver_id: str | None = None,
) -> list[dict[str, Any]]:
    where, args = [], []
    if scope == "active":
        where.append(f"s.current_status NOT IN ({','.join('?' * len(FINISHED))})")
        args += FINISHED
    if driver_id is not None:
        where.append("s.driver_id = ?")
        args.append(driver_id)
    sql = _SQL + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY julianday(COALESCE(s.latest_eta_ts, s.original_eta_ts)), s.shipment_id"
    return [_row(conn, r, now) for r in conn.execute(sql, args)]


def get_shipment(
    conn: sqlite3.Connection, shipment_id: str, now: datetime
) -> dict[str, Any] | None:
    r = conn.execute(_SQL + " WHERE s.shipment_id = ?", (shipment_id,)).fetchone()
    return _row(conn, r, now) if r is not None else None


def form_options(conn: sqlite3.Connection, now: datetime) -> dict[str, Any]:
    """Pick lists for the Plan new shipment form, from stored rows. The browser filters vehicles by
    the driver's carrier and the load weight as a help only; POST /api/shipments re-checks all."""
    live = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT driver_id, COUNT(*) FROM shipments "
            "WHERE current_status NOT IN ('COMPLETED','CANCELLED') GROUP BY driver_id"
        )
    }
    reefer = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT v.carrier_id, MAX(MIN(v.capacity_kg, t.default_capacity_kg)) FROM vehicles v "
            "JOIN vehicle_types t ON t.vehicle_type_code = v.vehicle_type_code "
            "WHERE v.active_flag = 1 AND v.refrigeration_capable = 1 AND t.refrigerated_flag = 1 "
            "GROUP BY v.carrier_id"
        )
    }
    drivers = [
        {
            "driver_id": r["driver_id"],
            "name": r["driver_name"],
            "carrier_id": r["carrier_id"],
            "carrier_name": r["carrier_name"],
            "home_base_city": r["home_base_city"],
            "live_loads": live.get(r["driver_id"], 0),
            # D29: the heaviest chilled load the driver's carrier can carry (0: none can), so the
            # form lists only drivers who can take a REEFER load. POST re-checks the vehicle.
            "reefer_capacity_kg": reefer.get(r["carrier_id"], 0),
        }
        for r in conn.execute(
            "SELECT d.driver_id, d.driver_name, d.carrier_id, c.carrier_name, d.home_base_city "
            "FROM drivers d JOIN carriers c ON c.carrier_id = d.carrier_id "
            "WHERE d.driver_status = 'ACTIVE' AND c.active_flag = 1 ORDER BY d.driver_id"
        )
    ]
    vehicles = [
        {
            "vehicle_id": r["vehicle_id"],
            "carrier_id": r["carrier_id"],
            "registration": r["registration_number"],
            "type": r["vehicle_type_code"],
            "description": r["description"],
            "capacity_kg": min(r["capacity_kg"], r["default_capacity_kg"]),
            "refrigerated": bool(r["refrigeration_capable"] and r["refrigerated_flag"]),
            "typical_dock_type": r["typical_dock_type"],
        }
        for r in conn.execute(
            "SELECT v.*, t.description, t.default_capacity_kg, t.refrigerated_flag, "
            "t.typical_dock_type FROM vehicles v "
            "JOIN vehicle_types t ON t.vehicle_type_code = v.vehicle_type_code "
            "WHERE v.active_flag = 1 ORDER BY v.vehicle_id"
        )
    ]
    facilities = [
        dict(r)
        for r in conn.execute(
            "SELECT facility_id, facility_name, city, open_time, close_time FROM facilities "
            "WHERE active_flag = 1 ORDER BY facility_id"
        )
    ]
    origins = [
        {"name": r[0], "city": r[1]}
        for r in conn.execute(
            "SELECT DISTINCT origin_name, origin_city FROM shipments ORDER BY origin_name"
        )
    ]
    categories = [
        r[0] for r in conn.execute("SELECT DISTINCT product_category FROM shipments ORDER BY 1")
    ]
    customers = [
        r[0] for r in conn.execute("SELECT DISTINCT customer_name FROM shipments ORDER BY 1")
    ]
    return {
        "now": now.isoformat(),
        "drivers": drivers,
        "vehicles": vehicles,
        "facilities": facilities,
        "origins": origins,
        "product_categories": categories,
        "customers": customers,
        "dock_types": list(planning.DOCK_TYPES),
        "priorities": list(planning.PRIORITIES),
        "defaults": {
            "expected_unload_min": planning.DEFAULT_UNLOAD_MIN,
            "priority_code": "NORMAL",
            "required_dock_type": "STANDARD",
            "max_unload_min": planning.MAX_UNLOAD_MIN,
        },
        "status_on_create": planning.STATUS,
    }


def register_shipments(app: FastAPI, settings: Settings, clock: Clock) -> None:
    @app.get("/shipments")
    def shipments_page() -> HTMLResponse:
        page = resources.files("setuhaul.web").joinpath("static", "shipments.html")
        return HTMLResponse(page.read_text(encoding="utf-8"))

    @app.get("/api/shipments")
    def shipments_api(
        scope: Literal["active", "all"] = "active",
        driver_id: str | None = Query(default=None, pattern=r"^DRV\d{3}$"),
    ) -> dict[str, Any]:
        """Today's shipments with driver, vehicle, appointment, hold and journey. Read-only."""
        now = clock.now()
        conn = db.connect(settings.working_db)
        try:
            conn.execute("PRAGMA query_only = ON")  # this route never writes
            ships = list_shipments(conn, now, scope, driver_id)
        finally:
            conn.close()
        return {"now": now.isoformat(), "scope": scope, "shipments": ships}

    @app.get("/api/shipments/form")
    def shipments_form() -> dict[str, Any]:
        """Pick lists for the Plan new shipment form. Read-only."""
        now = clock.now()
        conn = db.connect(settings.working_db)
        try:
            conn.execute("PRAGMA query_only = ON")
            return form_options(conn, now)
        finally:
            conn.close()

    @app.post("/api/shipments")
    async def create_shipment(
        request: Request, idempotency_key: str | None = Header(default=None)
    ) -> JSONResponse:
        """Plan a new shipment (D25). 201 created, 200 replayed (same Idempotency-Key and body),
        409 key reused with another body, 422 {errors: {field: message}}, 400 bad key or body.
        D29: then code books the top-ranked FEASIBLE slot for the planned ETA through the guarded
        hold → confirm path, or opens a hand-off case; `booking` says which. A replay replays it."""
        if not idempotency_key or not planning.KEY_PATTERN.match(idempotency_key):
            return JSONResponse(
                {"error": "Send an Idempotency-Key header (8-128 characters, one per form)."},
                status_code=400,
            )
        try:
            raw = await request.json()
        except ValueError:
            raw = None
        if not isinstance(raw, dict):
            return JSONResponse({"error": "The body must be a JSON object."}, status_code=400)
        now = clock.now()
        conn = db.connect(settings.working_db)
        try:
            with bind(request_id=idempotency_key):
                try:
                    made = planning.create_shipment(
                        conn, raw, idempotency_key, now, ZoneInfo(settings.timezone)
                    )
                except planning.InvalidShipment as exc:
                    log.info("create shipment refused fields=%s", sorted(exc.errors))
                    return JSONResponse(
                        {"error": "Some fields need a fix.", "errors": exc.errors},
                        status_code=422,
                    )
                except planning.IdempotencyConflict as exc:
                    return JSONResponse(
                        {
                            "error": "This Idempotency-Key already created "
                            f"{exc.shipment_id} with different fields.",
                            "shipment_id": exc.shipment_id,
                        },
                        status_code=409,
                    )
                booking = plan_booking.book_new_shipment(
                    conn,
                    made.shipment_id,
                    key=idempotency_key,
                    clock=clock,
                    settings=settings,
                )
                ship = get_shipment(conn, made.shipment_id, clock.now())
        finally:
            conn.close()
        assert ship is not None
        driver = ship["driver"]["driver_id"]
        return JSONResponse(
            {
                "shipment_id": made.shipment_id,
                "order_reference": made.order_reference,
                "status": planning.STATUS,
                "created_at": made.created_at,
                "event_id": made.event_id,
                "replayed": made.replayed,
                "timeline_url": f"/timeline?shipment_id={made.shipment_id}",
                "driver_url": f"/driver?driver={driver}&shipment={made.shipment_id}",
                "shipment": ship,
                "booking": booking.out(),
            },
            status_code=200 if made.replayed else 201,
        )
