"""D25 pure rules for a shipment planned on the portal (setuhaul.planning.validate).

Rows mirror the seed: DRV008 Ashok Prajapat (CAR004, no live load: SHP1008 and SHP1019 are
CANCELLED), VEH008 RJ19GT4108 (CAR004, 32FT_SXL, 14,500 kg of a 15,000 kg type), VEH005
PB10RF4105 (CAR003, REEFER_32, refrigerated), FAC-JAI-01 (06:00-22:00). Now = SNAPSHOT_TS 10:15."""

from datetime import datetime

import pytest

from setuhaul import planning
from setuhaul.clock import DEFAULT_TZ, SNAPSHOT_TS

pytestmark = pytest.mark.unit

DRV008 = {
    "driver_id": "DRV008",
    "carrier_id": "CAR004",
    "driver_name": "Ashok Prajapat",
    "driver_status": "ACTIVE",
    "carrier_active": 1,
}
VEH008 = {
    "vehicle_id": "VEH008",
    "carrier_id": "CAR004",
    "vehicle_type_code": "32FT_SXL",
    "registration_number": "RJ19GT4108",
    "capacity_kg": 14500,
    "refrigeration_capable": 0,
    "active_flag": 1,
    "type_capacity_kg": 15000,
    "type_refrigerated": 0,
}
VEH005 = {
    "vehicle_id": "VEH005",
    "carrier_id": "CAR003",
    "vehicle_type_code": "REEFER_32",
    "registration_number": "PB10RF4105",
    "capacity_kg": 17500,
    "refrigeration_capable": 1,
    "active_flag": 1,
    "type_capacity_kg": 18000,
    "type_refrigerated": 1,
}
DRV015 = {**DRV008, "driver_id": "DRV015", "carrier_id": "CAR003"}
JAIPUR = {
    "facility_id": "FAC-JAI-01",
    "facility_name": "SetuHaul Jaipur Distribution Centre",
    "city": "Jaipur",
    "open_time": "06:00",
    "close_time": "22:00",
    "active_flag": 1,
}
REFS = planning.Refs(driver=DRV008, vehicle=VEH008, facility=JAIPUR)


def form(**over):
    base = {
        "customer_name": "RajRetail Distribution",
        "origin_name": "Ajmer Textile Mill",
        "origin_city": "Ajmer",
        "destination_facility_id": "FAC-JAI-01",
        "product_category": "Textiles",
        "load_weight_kg": 9000,
        "pallet_count": 14,
        "required_dock_type": "STANDARD",
        "temperature_control_required": False,
        "priority_code": "NORMAL",
        "driver_id": "DRV008",
        "vehicle_id": "VEH008",
        "planned_departure": "11:00",
        "planned_eta": "14:30",
        "expected_unload_min": 45,
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not ...}


def errors_of(raw, refs=REFS, now=SNAPSHOT_TS):
    ship, errors = planning.validate(raw, refs, now, DEFAULT_TZ)
    assert (ship is None) == bool(errors)
    return errors


def test_valid_form_gives_a_clean_shipment_on_todays_date():
    ship, errors = planning.validate(form(), REFS, SNAPSHOT_TS, DEFAULT_TZ)
    assert errors == {}
    assert ship.carrier_id == "CAR004"  # from the driver, never from the form
    assert ship.planned_eta == datetime(2026, 8, 4, 14, 30, tzinfo=DEFAULT_TZ)
    assert ship.fields()["planned_eta"] == "2026-08-04T14:30:00+05:30"
    assert ship.fields()["planned_departure"] == "2026-08-04T11:00:00+05:30"


def test_text_is_trimmed_and_numbers_may_arrive_as_strings():
    ship, errors = planning.validate(
        form(customer_name="  XYZ   Traders ", load_weight_kg="9000", pallet_count=""),
        REFS,
        SNAPSHOT_TS,
        DEFAULT_TZ,
    )
    assert errors == {}
    assert ship.customer_name == "XYZ Traders" and ship.load_weight_kg == 9000
    assert ship.pallet_count is None  # optional


@pytest.mark.parametrize(
    ("over", "refs", "field"),
    [
        ({"customer_name": " "}, REFS, "customer_name"),
        ({"origin_name": None}, REFS, "origin_name"),
        ({"origin_city": "x" * 81}, REFS, "origin_city"),
        ({"product_category": ""}, REFS, "product_category"),
        ({}, planning.Refs(driver=DRV008, vehicle=VEH008), "destination_facility_id"),
        ({}, planning.Refs(driver=None, vehicle=VEH008, facility=JAIPUR), "driver_id"),
        (
            {},
            planning.Refs(driver={**DRV008, "driver_status": "OFF_DUTY"}, vehicle=VEH008,
                          facility=JAIPUR),
            "driver_id",
        ),
        ({}, planning.Refs(driver=DRV008, vehicle=None, facility=JAIPUR), "vehicle_id"),
        # VEH005 belongs to CAR003, DRV008 drives for CAR004
        ({}, planning.Refs(driver=DRV008, vehicle=VEH005, facility=JAIPUR), "vehicle_id"),
        (
            {},
            planning.Refs(driver=DRV008, vehicle={**VEH008, "active_flag": 0}, facility=JAIPUR),
            "vehicle_id",
        ),
        ({"load_weight_kg": 0}, REFS, "load_weight_kg"),
        ({"load_weight_kg": 14501}, REFS, "load_weight_kg"),  # over VEH008's 14,500 kg
        ({"load_weight_kg": 12.5}, REFS, "load_weight_kg"),
        ({"load_weight_kg": True}, REFS, "load_weight_kg"),
        ({"pallet_count": -1}, REFS, "pallet_count"),
        ({"required_dock_type": "COLD"}, REFS, "required_dock_type"),
        ({"priority_code": "URGENT"}, REFS, "priority_code"),
        ({"temperature_control_required": "yes"}, REFS, "temperature_control_required"),
        ({"expected_unload_min": 0}, REFS, "expected_unload_min"),
        ({"expected_unload_min": 241}, REFS, "expected_unload_min"),
        ({"planned_eta": "2:30 pm"}, REFS, "planned_eta"),
        ({"planned_eta": "10:00"}, REFS, "planned_eta"),  # before now (10:15)
        ({"planned_eta": "22:30"}, REFS, "planned_eta"),  # after Jaipur closes (22:00)
        ({"planned_departure": "15:00"}, REFS, "planned_departure"),  # after the ETA
        ({"planned_departure": "14:30"}, REFS, "planned_departure"),  # equal to the ETA
        ({"planned_departure": ...}, REFS, "planned_departure"),
        ({"surprise": 1}, REFS, "surprise"),
    ],
)  # fmt: skip
def test_each_rule_names_its_field(over, refs, field):
    errors = errors_of(form(**over), refs)
    assert field in errors, errors
    assert errors[field]


def test_reefer_needs_temperature_control_and_back():
    reefer_refs = planning.Refs(driver=DRV015, vehicle=VEH005, facility=JAIPUR)
    assert "temperature_control_required" in errors_of(
        form(required_dock_type="REEFER", temperature_control_required=False, vehicle_id="VEH005"),
        reefer_refs,
    )
    assert "temperature_control_required" in errors_of(
        form(required_dock_type="STANDARD", temperature_control_required=True)
    )
    ok = errors_of(
        form(required_dock_type="REEFER", temperature_control_required=True, vehicle_id="VEH005"),
        reefer_refs,
    )
    assert ok == {}


def test_reefer_load_needs_a_refrigerated_vehicle():
    errors = errors_of(form(required_dock_type="REEFER", temperature_control_required=True))
    assert "refrigerated" in errors["vehicle_id"]


def test_eta_at_close_is_allowed_and_one_minute_after_is_not():
    assert errors_of(form(planned_eta="22:00")) == {}
    assert "planned_eta" in errors_of(form(planned_eta="22:01"))


def test_every_error_is_reported_at_once():
    errors = errors_of(form(customer_name="", load_weight_kg=99999, planned_eta="09:00"))
    assert {"customer_name", "load_weight_kg", "planned_eta"} <= set(errors)


def test_next_ids_follow_the_seed():
    ids = [f"SHP{n}" for n in range(1001, 1022)]
    assert planning.next_shipment_id(ids) == "SHP1022"
    assert planning.next_shipment_id([]) == "SHP1001"
    refs = [f"ORD-260804-{n:03d}" for n in range(1, 22)]
    assert planning.next_order_reference(refs, SNAPSHOT_TS) == "ORD-260804-022"
    later = datetime(2026, 11, 26, 9, 0, tzinfo=DEFAULT_TZ)
    assert planning.next_order_reference(refs, later) == "ORD-261126-001"


def test_request_hash_ignores_key_order():
    assert planning.request_hash({"a": 1, "b": 2}) == planning.request_hash({"b": 2, "a": 1})
    assert planning.request_hash({"a": 1}) != planning.request_hash({"a": 2})
