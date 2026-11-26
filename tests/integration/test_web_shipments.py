"""GET /api/shipments (round 4 WP6): the read-only list behind the Shipments table and the Driver
app's trip card, appointment strip and journey stepper. Every field is a stored row; nothing here
decides capacity, and the endpoint never writes.

Seed IDs: SHP1006/DRV006 (Manoj Sharma, DL01GT4115, APT1006 on D4 10:00, ETA 10:20 → 11:20),
SHP1013/DRV013 (APT1013A pending on D2 11:00; holds SLOT-JAI-019 in the L4 race), SHP1001
(COMPLETED, checked out), SHP1002 (IN_DOCK), SHP1003 (WAITING in the yard), SHP1018 (ASSIGNED),
SHP1008/SHP1019 (CANCELLED), SHP1021 (DRV006's second load, to Gurugram)."""

import sqlite3
from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ToolChoice
from setuhaul.web.app import create_app
from setuhaul.web.shipments_routes import journey

pytestmark = pytest.mark.integration


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def make_client(settings, llm=None):
    app = create_app(
        settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


def rows(c, **params):
    r = c.get("/api/shipments", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def by_id(body):
    return {s["shipment_id"]: s for s in body["shipments"]}


def test_active_rows_carry_driver_vehicle_facility_and_eta(settings):
    with make_client(settings) as c:
        body = rows(c)
    assert body["scope"] == "active"
    assert body["now"].startswith("2026-08-04T10:15")
    ships = by_id(body)
    s = ships["SHP1006"]
    assert s["status"] == "IN_TRANSIT" and s["order_reference"] == "ORD-260804-006"
    assert s["driver"] == {
        "driver_id": "DRV006",
        "name": "Manoj Sharma",
        "phone": "+91-9000010006",
        "home_base_city": "Ghaziabad",
    }
    assert s["vehicle"]["registration"] == "DL01GT4115" and s["vehicle"]["type"] == "20FT"
    assert s["vehicle"]["refrigerated"] is False
    assert s["cargo"] == {
        "product_category": "Medical devices",
        "load_weight_kg": 7800,
        "pallet_count": 12,
        "required_dock_type": "STANDARD",
        "temperature_control_required": False,
    }
    assert s["facility"]["facility_id"] == "FAC-JAI-01"
    assert s["facility"]["name"] == "SetuHaul Jaipur Distribution Centre"
    assert (s["facility"]["open_time"], s["facility"]["close_time"]) == ("06:00", "22:00")
    assert s["planned_eta"].startswith("2026-08-04T10:20")
    assert s["latest_eta"].startswith("2026-08-04T11:20")
    assert s["delay_min"] == 60
    assert s["expected_unload_min"] == 45 and s["priority"] == "HIGH"


def test_active_hides_completed_and_cancelled_all_shows_them(settings):
    with make_client(settings) as c:
        active = by_id(rows(c))
        everything = by_id(rows(c, scope="all"))
    for gone in ("SHP1001", "SHP1008", "SHP1019"):
        assert gone not in active and gone in everything
    assert len(everything) == 21
    assert len(active) == 18
    assert everything["SHP1008"]["appointment"] is None  # APT1008 is cancelled and not current


def test_appointment_is_the_current_live_one(settings):
    with make_client(settings) as c:
        ships = by_id(rows(c))
    a = ships["SHP1006"]["appointment"]
    assert a["appointment_id"] == "APT1006" and a["slot_id"] == "SLOT-JAI-045"
    assert a["dock_code"] == "D4" and a["status"] == "CONFIRMED"
    assert a["start"].startswith("2026-08-04T10:00") and a["end"].startswith("2026-08-04T11:00")
    pending = ships["SHP1013"]["appointment"]
    assert (pending["appointment_id"], pending["status"]) == ("APT1013A", "PENDING_CONFIRMATION")
    assert ships["SHP1018"]["appointment"] is None  # APT1018 was a NO_SHOW
    assert all(s["hold"] is None for s in ships.values())  # nothing held in the seed


def test_journey_stage_follows_checkins_and_status(settings):
    with make_client(settings) as c:
        ships = by_id(rows(c, scope="all"))
    stage = {k: v["journey"]["stage"] for k, v in ships.items()}
    assert stage["SHP1001"] == "DONE"
    assert stage["SHP1002"] == "UNLOADING"
    assert stage["SHP1003"] == "IN_YARD"
    assert stage["SHP1006"] == "IN_TRANSIT"
    assert stage["SHP1018"] == "ASSIGNED"
    assert stage["SHP1008"] == "CANCELLED"
    steps = ships["SHP1003"]["journey"]["steps"]
    assert [s["key"] for s in steps] == ["IN_TRANSIT", "AT_GATE", "IN_YARD", "UNLOADING", "DONE"]
    assert steps[1]["at"].startswith("2026-08-04T08:20")  # CHK1003 gate_in_ts
    assert steps[2]["at"].startswith("2026-08-04T08:21")  # yard_queue_enter_ts
    assert steps[3]["at"] is None
    chk = ships["SHP1003"]["checkin"]
    assert chk["queue_state"] == "WAITING_EARLY" and chk["queue_position"] == 1


def test_driver_filter_returns_that_drivers_live_loads(settings):
    with make_client(settings) as c:
        body = rows(c, driver_id="DRV006")
        assert c.get("/api/shipments", params={"driver_id": "DRV999"}).json()["shipments"] == []
    assert [s["shipment_id"] for s in body["shipments"]] == ["SHP1006", "SHP1021"]
    assert body["shipments"][1]["facility"]["facility_id"] == "FAC-GGN-01"


def test_bad_scope_and_bad_driver_are_rejected(settings):
    with make_client(settings) as c:
        assert c.get("/api/shipments", params={"scope": "everything"}).status_code == 422
        assert c.get("/api/shipments", params={"driver_id": "x; drop"}).status_code == 422


def test_hold_from_the_chat_shows_with_its_expiry(settings):
    # DRV013 / SHP1013 (THR003): "Late by one hour, reaching 11:00." then "1" holds D2 12:00.
    llm = FakeLLM(
        facts=[
            DriverFacts(eta_time="11:00", delay_minutes=60, intent="REPORT_DELAY"),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
        ],
        choices=[
            ToolChoice(action="identify_shipment"),
            ToolChoice(action="search_options"),
            ToolChoice(action="hold_option", arguments={"option": 1}),
        ],
    )
    with make_client(settings, llm) as c:
        for text, mid in (("Late by one hour, reaching 11:00.", "m-shp-0001"), ("1", "m-shp-0002")):
            body = {"driver_id": "DRV013", "text": text, "client_msg_id": mid}
            assert c.post("/api/chat", json=body).status_code == 200
        ship = by_id(rows(c, driver_id="DRV013"))["SHP1013"]
        held = [s for s in c.get("/api/board").json()["slots"] if s["state"] == "HELD"]
    # D2 11:00 (SLOT-JAI-018) is SHP1013's own booking; the 60-min unload from 11:10 also needs
    # D2 12:00 (SLOT-JAI-019), which the hold claims.
    hold = ship["hold"]
    assert (hold["dock_code"], hold["slot_id"]) == ("D2", "SLOT-JAI-018")
    assert hold["start"].startswith("2026-08-04T11:00")
    assert hold["claimed_slot_ids"] == ["SLOT-JAI-019"] == [s["slot_id"] for s in held]
    assert ship["hold"]["expires_at"] == held[0]["hold_expires_at"]
    assert ship["appointment"]["appointment_id"] == "APT1013A"  # a hold is not a booking


def test_endpoint_never_writes(settings):
    with make_client(settings) as c:
        rows(c)
        conn = sqlite3.connect(settings.working_db)
        before = list(conn.iterdump())
        rows(c, scope="all")
        rows(c, driver_id="DRV006")
        after = list(conn.iterdump())
        conn.close()
    assert before == after


def test_shipments_api_and_page_are_behind_the_passcode(settings):
    gated = replace(settings, demo_passcode="dock-demo")
    with make_client(gated) as c:
        assert c.get("/api/shipments").status_code == 401
        assert c.get("/shipments", follow_redirects=False).headers["location"] == "/login"


@pytest.mark.parametrize(
    ("status", "checkin", "stage"),
    [
        ("PLANNED", {}, "ASSIGNED"),
        ("ASSIGNED", {}, "ASSIGNED"),
        ("IN_TRANSIT", {}, "IN_TRANSIT"),
        ("AT_GATE", {}, "AT_GATE"),
        ("IN_TRANSIT", {"gate_in": "2026-08-04T09:00:00+05:30"}, "AT_GATE"),
        ("WAITING", {}, "IN_YARD"),
        ("IN_DOCK", {}, "UNLOADING"),
        ("WAITING", {"dock_in": "2026-08-04T09:30:00+05:30"}, "UNLOADING"),
        ("IN_DOCK", {"unload_end": "2026-08-04T10:00:00+05:30"}, "DONE"),
        ("COMPLETED", {}, "DONE"),
        ("CANCELLED", {"gate_in": "2026-08-04T09:00:00+05:30"}, "CANCELLED"),
    ],
)
def test_journey_mapping(status, checkin, stage):
    assert journey(status, checkin)["stage"] == stage
