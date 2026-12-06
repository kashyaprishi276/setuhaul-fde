"""Round 5 / WP7 (decision register D25): plan a new shipment on the portal.

`validate` is pure: it takes the submitted fields, the rows they point at (driver, vehicle, vehicle
type, facility) and the clock's "now", and returns either a clean `NewShipment` or one message per
field. `create_shipment` is the only writer: one BEGIN IMMEDIATE transaction that replays an
earlier request with the same Idempotency-Key, re-reads the referenced rows, validates, generates
the next SHPnnnn and ORD-YYMMDD-NNN, and inserts the shipments row and its audit record
(shipment_events) together.

`create_shipment` itself never holds or books a dock: no slot_claims, holds or appointments are
touched here. Since D29 the route then books the planned ETA through the guarded capacity path in
`plan_booking.book_new_shipment` (or opens a hand-off). Status is ASSIGNED, the seed's status for
a planned load that already has a driver and a vehicle (SHP1018, SHP1020, SHP1021); the seed has no
PLANNED row, and every load planned here has a driver and a vehicle.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, time, tzinfo
from typing import Any

from setuhaul.db import transaction
from setuhaul.log import bind, get_logger

log = get_logger(__name__)

STATUS = "ASSIGNED"
ACTOR = "Demo desk"
SOURCE = "portal"
DOCK_TYPES = ("ANY", "STANDARD", "REEFER", "HEAVY")
PRIORITIES = ("LOW", "NORMAL", "HIGH", "CRITICAL")
MAX_UNLOAD_MIN = 240
MAX_TEXT = 80
MAX_PALLETS = 100
DEFAULT_UNLOAD_MIN = 45
KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")

FIELDS = (
    "customer_name",
    "origin_name",
    "origin_city",
    "destination_facility_id",
    "product_category",
    "load_weight_kg",
    "pallet_count",
    "required_dock_type",
    "temperature_control_required",
    "priority_code",
    "driver_id",
    "vehicle_id",
    "planned_departure",
    "planned_eta",
    "expected_unload_min",
)
_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class IdempotencyConflict(Exception):
    """The Idempotency-Key was already used for a different request body."""

    def __init__(self, shipment_id: str) -> None:
        super().__init__(shipment_id)
        self.shipment_id = shipment_id


class InvalidShipment(Exception):
    """One message per field (422)."""

    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__(errors)
        self.errors = errors


@dataclass(frozen=True)
class Refs:
    """The rows the submitted ids point at, or None when the id is unknown."""

    driver: Mapping[str, Any] | None = None  # drivers + carriers.active_flag AS carrier_active
    vehicle: Mapping[str, Any] | None = None  # vehicles + vehicle_types (type_capacity_kg, …)
    facility: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class NewShipment:
    customer_name: str
    origin_name: str
    origin_city: str
    destination_facility_id: str
    product_category: str
    load_weight_kg: int
    pallet_count: int | None
    required_dock_type: str
    temperature_control_required: bool
    priority_code: str
    driver_id: str
    carrier_id: str
    vehicle_id: str
    planned_departure: datetime
    planned_eta: datetime
    expected_unload_min: int

    def fields(self) -> dict[str, Any]:
        """The record's fields as JSON-ready values (times ISO with +05:30, like the seed)."""
        out = asdict(self)
        out["planned_departure"] = self.planned_departure.isoformat()
        out["planned_eta"] = self.planned_eta.isoformat()
        return out


# --------------------------------------------------------------------------- pure


def request_hash(raw: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()


def _text(raw: Mapping[str, Any], name: str, errors: dict[str, str], label: str) -> str:
    v = raw.get(name)
    if not isinstance(v, str) or not v.strip():
        errors[name] = f"Enter the {label}."
        return ""
    v = " ".join(v.split())
    if len(v) > MAX_TEXT or _CONTROL.search(v):
        errors[name] = f"The {label} must be plain text of at most {MAX_TEXT} characters."
        return ""
    return v


def _int(raw: Mapping[str, Any], name: str, errors: dict[str, str], label: str) -> int | None:
    v = raw.get(name)
    if isinstance(v, bool):
        v = None
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v.strip())
    if not isinstance(v, int):
        errors[name] = f"Enter the {label} as a whole number."
        return None
    return v


def _hhmm(value: Any) -> time | None:
    if not isinstance(value, str):
        return None
    m = _HHMM.match(value.strip())
    return time(int(m.group(1)), int(m.group(2))) if m else None


def _clock_time(text: str) -> time | None:
    """facilities.open_time / close_time ("06:00")."""
    return _hhmm(text)


def validate(
    raw: Mapping[str, Any], refs: Refs, now: datetime, tz: tzinfo
) -> tuple[NewShipment | None, dict[str, str]]:
    """Every rule code enforces before a shipment is written (the browser only helps).

    Times are HH:MM on the clock's local date in `tz` (the facility time zone, Asia/Kolkata).
    Returns (shipment, {}) or (None, {field: message})."""
    errors: dict[str, str] = {}
    for name in raw:
        if name not in FIELDS:
            errors[name] = "Unknown field."

    customer = _text(raw, "customer_name", errors, "customer name")
    origin_name = _text(raw, "origin_name", errors, "origin name")
    origin_city = _text(raw, "origin_city", errors, "origin city")
    product = _text(raw, "product_category", errors, "product category")

    fac = refs.facility
    if fac is None or not fac.get("active_flag", 1):
        errors["destination_facility_id"] = "Pick a SetuHaul facility from the list."

    dock_type = raw.get("required_dock_type", "ANY")
    if dock_type not in DOCK_TYPES:
        errors["required_dock_type"] = "Dock type must be ANY, STANDARD, REEFER or HEAVY."
    temp = raw.get("temperature_control_required", False)
    if not isinstance(temp, bool):
        errors["temperature_control_required"] = "Temperature control must be true or false."
    elif dock_type == "REEFER" and not temp:
        errors["temperature_control_required"] = "A REEFER load needs temperature control on."
    elif temp and dock_type in DOCK_TYPES and dock_type != "REEFER":
        errors["temperature_control_required"] = (
            "Temperature control needs the REEFER dock type (the seed pairs them)."
        )

    priority_code = raw.get("priority_code", "NORMAL")
    if priority_code not in PRIORITIES:
        errors["priority_code"] = "Priority must be LOW, NORMAL, HIGH or CRITICAL."

    drv = refs.driver
    if drv is None:
        errors["driver_id"] = "Pick a driver from the list."
    elif drv["driver_status"] != "ACTIVE":
        errors["driver_id"] = f"{drv['driver_id']} is {drv['driver_status']}, not ACTIVE."
    elif not drv.get("carrier_active", 1):
        errors["driver_id"] = f"{drv['driver_id']}'s carrier {drv['carrier_id']} is not active."

    veh = refs.vehicle
    if veh is None:
        errors["vehicle_id"] = "Pick a vehicle from the list."
    elif not veh["active_flag"]:
        errors["vehicle_id"] = f"{veh['vehicle_id']} is not an active vehicle."
    elif drv is not None and veh["carrier_id"] != drv["carrier_id"]:
        errors["vehicle_id"] = (
            f"{veh['vehicle_id']} belongs to {veh['carrier_id']}, not to the driver's carrier "
            f"{drv['carrier_id']}."
        )
    elif dock_type == "REEFER" and not (veh["refrigeration_capable"] and veh["type_refrigerated"]):
        errors["vehicle_id"] = (
            f"A REEFER load needs a refrigerated vehicle; {veh['vehicle_id']} "
            f"({veh['vehicle_type_code']}) is not."
        )

    weight = _int(raw, "load_weight_kg", errors, "load weight in kg")
    if weight is not None:
        if weight <= 0:
            errors["load_weight_kg"] = "The load weight must be more than 0 kg."
        elif veh is not None:
            cap = min(veh["capacity_kg"], veh["type_capacity_kg"])
            if weight > cap:
                errors["load_weight_kg"] = (
                    f"{weight} kg is over {veh['vehicle_id']}'s capacity of {cap} kg."
                )

    pallets: int | None = None
    if raw.get("pallet_count") not in (None, ""):
        pallets = _int(raw, "pallet_count", errors, "pallet count")
        if pallets is not None and not 0 <= pallets <= MAX_PALLETS:
            errors["pallet_count"] = f"Pallets must be between 0 and {MAX_PALLETS}."

    unload = _int(raw, "expected_unload_min", errors, "expected unload minutes")
    if unload is not None and not 0 < unload <= MAX_UNLOAD_MIN:
        errors["expected_unload_min"] = f"Unload must be 1 to {MAX_UNLOAD_MIN} minutes."

    local_now = now.astimezone(tz)
    today = local_now.date()
    dep_t, eta_t = _hhmm(raw.get("planned_departure")), _hhmm(raw.get("planned_eta"))
    if dep_t is None:
        errors["planned_departure"] = "Enter the planned departure as HH:MM today."
    if eta_t is None:
        errors["planned_eta"] = "Enter the planned ETA as HH:MM today."
    dep = datetime.combine(today, dep_t, tz) if dep_t else None
    eta = datetime.combine(today, eta_t, tz) if eta_t else None
    if eta is not None:
        opens = _clock_time(fac["open_time"]) if fac else None
        closes = _clock_time(fac["close_time"]) if fac else None
        if eta <= local_now:
            errors["planned_eta"] = f"The ETA must be later than now ({local_now:%H:%M})."
        elif opens and closes and not opens <= eta_t <= closes:
            errors["planned_eta"] = (
                f"The ETA must be within the facility's hours, {fac['open_time']} to "
                f"{fac['close_time']}."
            )
    if dep is not None and eta is not None and dep >= eta and "planned_departure" not in errors:
        errors["planned_departure"] = "The departure must be before the ETA."

    if errors:
        return None, errors
    assert drv is not None and veh is not None and fac is not None
    assert dep is not None and eta is not None and weight is not None and unload is not None
    return (
        NewShipment(
            customer_name=customer,
            origin_name=origin_name,
            origin_city=origin_city,
            destination_facility_id=fac["facility_id"],
            product_category=product,
            load_weight_kg=weight,
            pallet_count=pallets,
            required_dock_type=str(dock_type),
            temperature_control_required=bool(temp),
            priority_code=str(priority_code),
            driver_id=drv["driver_id"],
            carrier_id=drv["carrier_id"],
            vehicle_id=veh["vehicle_id"],
            planned_departure=dep,
            planned_eta=eta,
            expected_unload_min=unload,
        ),
        {},
    )


def next_shipment_id(ids: list[str]) -> str:
    nums = [int(i[3:]) for i in ids if re.fullmatch(r"SHP\d+", i)]
    return f"SHP{max(nums, default=1000) + 1:04d}"


def next_order_reference(refs: list[str], day: datetime) -> str:
    prefix = f"ORD-{day:%y%m%d}-"
    nums = [
        int(r[len(prefix) :]) for r in refs if r.startswith(prefix) and r[len(prefix) :].isdigit()
    ]
    return f"{prefix}{max(nums, default=0) + 1:03d}"


# --------------------------------------------------------------------------- I/O


def _one(conn: sqlite3.Connection, sql: str, arg: Any) -> dict[str, Any] | None:
    if not isinstance(arg, str):
        return None
    row = conn.execute(sql, (arg,)).fetchone()
    return dict(row) if row is not None else None


def lookup_refs(conn: sqlite3.Connection, raw: Mapping[str, Any]) -> Refs:
    return Refs(
        driver=_one(
            conn,
            "SELECT d.driver_id, d.carrier_id, d.driver_name, d.driver_status, "
            "c.active_flag AS carrier_active FROM drivers d "
            "JOIN carriers c ON c.carrier_id = d.carrier_id WHERE d.driver_id = ?",
            raw.get("driver_id"),
        ),
        vehicle=_one(
            conn,
            "SELECT v.vehicle_id, v.carrier_id, v.vehicle_type_code, v.registration_number, "
            "v.capacity_kg, v.refrigeration_capable, v.active_flag, "
            "t.default_capacity_kg AS type_capacity_kg, t.refrigerated_flag AS type_refrigerated "
            "FROM vehicles v JOIN vehicle_types t ON t.vehicle_type_code = v.vehicle_type_code "
            "WHERE v.vehicle_id = ?",
            raw.get("vehicle_id"),
        ),
        facility=_one(
            conn,
            "SELECT facility_id, facility_name, city, open_time, close_time, active_flag "
            "FROM facilities WHERE facility_id = ?",
            raw.get("destination_facility_id"),
        ),
    )


@dataclass(frozen=True)
class Created:
    shipment_id: str
    order_reference: str
    event_id: str
    created_at: str
    replayed: bool


def _replay(conn: sqlite3.Connection, key: str, digest: str) -> Created | None:
    row = conn.execute(
        "SELECT e.event_id, e.shipment_id, e.request_hash, e.created_at, s.order_reference "
        "FROM shipment_events e JOIN shipments s ON s.shipment_id = e.shipment_id "
        "WHERE e.idempotency_key = ?",
        (key,),
    ).fetchone()
    if row is None:
        return None
    if row["request_hash"] != digest:
        raise IdempotencyConflict(row["shipment_id"])
    return Created(
        row["shipment_id"], row["order_reference"], row["event_id"], row["created_at"], True
    )


def create_shipment(
    conn: sqlite3.Connection, raw: Mapping[str, Any], key: str, now: datetime, tz: tzinfo
) -> Created:
    """Validate and insert one shipment and its audit record, atomically and idempotently.

    Raises InvalidShipment (one message per field), IdempotencyConflict (key reused with another
    body) or ValueError (bad key). Never touches slot_claims, holds or appointments."""
    if not KEY_PATTERN.match(key or ""):
        raise ValueError("Idempotency-Key must be 8-128 characters of A-Z a-z 0-9 . _ : -")
    digest = request_hash(raw)
    with bind(request_id=key):
        replay = _replay(conn, key, digest)  # fast path, outside the write lock
        if replay is not None:
            log.info("create shipment replayed shipment=%s", replay.shipment_id)
            return replay
        with transaction(conn):
            replay = _replay(conn, key, digest)  # re-check under the lock (two tabs, one key)
            if replay is not None:
                return replay
            shipment, errors = validate(raw, lookup_refs(conn, raw), now, tz)
            if shipment is None:
                raise InvalidShipment(errors)
            local_now = now.astimezone(tz).replace(microsecond=0)
            stamp = local_now.isoformat()
            sid = next_shipment_id(
                [r[0] for r in conn.execute("SELECT shipment_id FROM shipments")]
            )
            ref = next_order_reference(
                [r[0] for r in conn.execute("SELECT order_reference FROM shipments")], local_now
            )
            eta = shipment.planned_eta.isoformat()
            conn.execute(
                "INSERT INTO shipments (shipment_id, order_reference, carrier_id, driver_id, "
                "vehicle_id, origin_name, origin_city, destination_facility_id, customer_name, "
                "product_category, load_weight_kg, pallet_count, required_dock_type, "
                "temperature_control_required, priority_code, planned_departure_ts, "
                "actual_departure_ts, original_eta_ts, latest_eta_ts, expected_unload_min, "
                "current_status, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,?,?,?,?)",
                (
                    sid,
                    ref,
                    shipment.carrier_id,
                    shipment.driver_id,
                    shipment.vehicle_id,
                    shipment.origin_name,
                    shipment.origin_city,
                    shipment.destination_facility_id,
                    shipment.customer_name,
                    shipment.product_category,
                    shipment.load_weight_kg,
                    shipment.pallet_count,
                    shipment.required_dock_type,
                    int(shipment.temperature_control_required),
                    shipment.priority_code,
                    shipment.planned_departure.isoformat(),
                    eta,
                    eta,
                    shipment.expected_unload_min,
                    STATUS,
                    stamp,
                    stamp,
                ),
            )
            event_id = f"SEV-{sid}-CREATED"
            payload = {
                "actor": ACTOR,
                "source": SOURCE,
                "status": STATUS,
                "order_reference": ref,
                "fields": shipment.fields(),
            }
            conn.execute(
                "INSERT INTO shipment_events (event_id, shipment_id, event_type, actor, source, "
                "payload_json, idempotency_key, request_hash, created_at) "
                "VALUES (?, ?, 'CREATED', ?, ?, ?, ?, ?, ?)",
                (event_id, sid, ACTOR, SOURCE, json.dumps(payload), key, digest, stamp),
            )
        with bind(shipment_id=sid):
            log.info("shipment created order=%s driver=%s", ref, shipment.driver_id)
        return Created(sid, ref, event_id, stamp, False)
