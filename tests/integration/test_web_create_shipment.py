"""POST /api/shipments (round 5 WP7, D25): plan a new shipment that really adds records.

Code validates every field (422, one message per field), the insert is one BEGIN IMMEDIATE
transaction with its audit record (shipment_events), a retry with the same Idempotency-Key returns
the same shipment. D29: code then books the top-ranked FEASIBLE slot for the planned ETA (PLANNER),
or opens a hand-off case when none fits. The new load shows everywhere that reads shipments, and a
later delay goes through the driver flow, which rebooks only after YES.

Seed IDs: DRV008 Ashok Prajapat (CAR004; SHP1008 and SHP1019 are CANCELLED, so no live load),
VEH008 RJ19GT4108 (CAR004, 32FT_SXL, 14,500 kg), VEH005 PB10RF4105 (CAR003 reefer), VEH015
DL01GT4115 (CAR003, 20FT, 8,800 kg), DRV006 Manoj Sharma (CAR003; live SHP1006 to Jaipur at 11:20
and SHP1021 to Gurugram at 14:00), FAC-JAI-01 (06:00-22:00). The seed ends at SHP1021 /
ORD-260804-021. Now = SNAPSHOT_TS, 4 Aug 2026 10:15."""

import json
import sqlite3
import threading
from dataclasses import replace
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from setuhaul import capacity, db, demo_time, plan_booking, planning
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import DEFAULT_TZ, SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, ToolChoice
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

CAPACITY_TABLES = ("slot_claims", "holds", "appointments")


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def make_client(settings, llm=None, clock=None):
    app = create_app(
        settings, clock=clock or FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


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
    return base


def post(c, body, key="key-create-0001"):
    return c.post("/api/shipments", json=body, headers={"Idempotency-Key": key})


def created(c, body=None, key="key-create-0001"):
    r = post(c, body or form(), key)
    assert r.status_code == 201, r.text
    return r.json()


def rows(path, sql, args=()):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def count(path, table):
    return rows(path, f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]


def say(c, driver, text, mid, shipment=None):
    body = {"driver_id": driver, "text": text, "client_msg_id": mid}
    if shipment:
        body["shipment_id"] = shipment
    r = c.post("/api/chat", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- create


def test_create_inserts_one_row_with_generated_ids_and_snapshot_timestamps(settings):
    with make_client(settings) as c:
        before = {t: count(settings.working_db, t) for t in CAPACITY_TABLES}
        body = created(c)
        after = {t: count(settings.working_db, t) for t in CAPACITY_TABLES}
    assert body["shipment_id"] == "SHP1022" and body["order_reference"] == "ORD-260804-022"
    assert body["status"] == "ASSIGNED" and body["replayed"] is False
    assert body["timeline_url"] == "/timeline?shipment_id=SHP1022"
    assert body["driver_url"] == "/driver?driver=DRV008&shipment=SHP1022"
    (row,) = rows(settings.working_db, "SELECT * FROM shipments WHERE shipment_id = 'SHP1022'")
    assert row["carrier_id"] == "CAR004" and row["vehicle_id"] == "VEH008"
    assert row["current_status"] == "ASSIGNED"
    assert row["planned_departure_ts"] == "2026-08-04T11:00:00+05:30"
    assert row["original_eta_ts"] == row["latest_eta_ts"] == "2026-08-04T14:30:00+05:30"
    assert row["created_at"] == row["updated_at"] == "2026-08-04T10:15:00+05:30"
    assert row["actual_departure_ts"] is None
    assert (row["load_weight_kg"], row["pallet_count"], row["expected_unload_min"]) == (
        9000,
        14,
        45,
    )
    # D29: creating books exactly one slot (one confirmed hold, one claim, one appointment)
    assert {k: after[k] - before[k] for k in after} == {
        "slot_claims": 1,
        "holds": 1,
        "appointments": 1,
    }


def test_create_writes_the_audit_record_in_the_same_transaction(settings):
    with make_client(settings) as c:
        created(c)
    (ev,) = rows(settings.working_db, "SELECT * FROM shipment_events")
    assert ev["event_id"] == "SEV-SHP1022-CREATED" and ev["shipment_id"] == "SHP1022"
    assert (ev["event_type"], ev["actor"], ev["source"]) == ("CREATED", "Demo desk", "portal")
    assert ev["idempotency_key"] == "key-create-0001"
    assert ev["created_at"] == "2026-08-04T10:15:00+05:30"
    payload = json.loads(ev["payload_json"])
    assert payload["fields"]["driver_id"] == "DRV008"
    assert payload["fields"]["planned_eta"] == "2026-08-04T14:30:00+05:30"
    assert payload["order_reference"] == "ORD-260804-022"


def test_retry_with_the_same_key_returns_the_same_shipment_and_one_row(settings):
    with make_client(settings) as c:
        first = created(c)
        again = post(c, form())
        assert again.status_code == 200
        assert again.json()["shipment_id"] == first["shipment_id"]
        assert again.json()["replayed"] is True
        # a new key is a new shipment
        other = created(c, key="key-create-0002")
    assert other["shipment_id"] == "SHP1023" and other["order_reference"] == "ORD-260804-023"
    assert count(settings.working_db, "shipments") == 23
    assert count(settings.working_db, "shipment_events") == 2


def test_same_key_with_different_fields_is_409_not_a_guess(settings):
    with make_client(settings) as c:
        created(c)
        r = post(c, form(load_weight_kg=9500))
    assert r.status_code == 409 and r.json()["shipment_id"] == "SHP1022"
    assert count(settings.working_db, "shipments") == 22


@pytest.mark.parametrize(
    "headers", [{}, {"Idempotency-Key": "short"}, {"Idempotency-Key": "a b c d e f g h"}]
)
def test_missing_or_bad_idempotency_key_is_400(settings, headers):
    with make_client(settings) as c:
        r = c.post("/api/shipments", json=form(), headers=headers)
    assert r.status_code == 400
    assert count(settings.working_db, "shipments") == 21


def test_body_must_be_a_json_object(settings):
    with make_client(settings) as c:
        r = c.post("/api/shipments", json=[1, 2], headers={"Idempotency-Key": "key-create-0001"})
    assert r.status_code == 400


def test_two_concurrent_creates_with_different_keys_get_distinct_ids(settings):
    with make_client(settings):  # builds the working copy
        pass
    path = settings.working_db
    out: dict[str, str] = {}
    errors: list[BaseException] = []
    start = threading.Barrier(8)

    def worker(i: int) -> None:
        conn = db.connect(path)
        try:
            start.wait()
            made = planning.create_shipment(
                conn, form(), f"key-race-{i:04d}", SNAPSHOT_TS, DEFAULT_TZ
            )
            out[made.shipment_id] = made.order_reference
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)
        finally:
            conn.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert sorted(out) == [f"SHP{n}" for n in range(1022, 1030)]
    assert sorted(out.values()) == [f"ORD-260804-{n:03d}" for n in range(22, 30)]
    assert count(path, "shipments") == 29 and count(path, "shipment_events") == 8


def test_two_concurrent_retries_with_one_key_make_one_row(settings):
    with make_client(settings):
        pass
    path = settings.working_db
    got: list[str] = []
    start = threading.Barrier(6)

    def worker() -> None:
        conn = db.connect(path)
        try:
            start.wait()
            got.append(
                planning.create_shipment(
                    conn, form(), "key-same-0001", SNAPSHOT_TS, DEFAULT_TZ
                ).shipment_id
            )
        finally:
            conn.close()

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got == ["SHP1022"] * 6
    assert count(path, "shipments") == 22


# --------------------------------------------------------------------------- validation (422)


@pytest.mark.parametrize(
    ("over", "field", "words"),
    [
        ({"vehicle_id": "VEH005"}, "vehicle_id", "CAR003"),  # another carrier's reefer
        ({"vehicle_id": "VEH999"}, "vehicle_id", "Pick a vehicle"),
        ({"driver_id": "DRV999"}, "driver_id", "Pick a driver"),
        ({"load_weight_kg": 15000}, "load_weight_kg", "14500"),  # over VEH008's capacity
        ({"load_weight_kg": 0}, "load_weight_kg", "more than 0"),
        ({"planned_eta": "22:30"}, "planned_eta", "22:00"),  # after Jaipur closes
        ({"planned_eta": "09:30"}, "planned_eta", "10:15"),  # in the past
        ({"planned_departure": "15:00"}, "planned_departure", "before the ETA"),
        (
            {"required_dock_type": "REEFER", "temperature_control_required": False},
            "temperature_control_required",
            "REEFER",
        ),
        ({"temperature_control_required": True}, "temperature_control_required", "REEFER"),
        ({"destination_facility_id": "FAC-XXX-01"}, "destination_facility_id", "facility"),
        ({"expected_unload_min": 300}, "expected_unload_min", "240"),
        ({"customer_name": ""}, "customer_name", "customer"),
    ],
)
def test_each_rule_is_a_422_naming_its_field(settings, over, field, words):
    with make_client(settings) as c:
        r = post(c, form(**over))
    assert r.status_code == 422, r.text
    errors = r.json()["errors"]
    assert field in errors and words in errors[field], errors
    assert count(settings.working_db, "shipments") == 21
    assert count(settings.working_db, "shipment_events") == 0


def test_reefer_load_on_a_dry_truck_names_the_vehicle(settings):
    with make_client(settings) as c:
        r = post(c, form(required_dock_type="REEFER", temperature_control_required=True))
    assert r.status_code == 422 and "refrigerated" in r.json()["errors"]["vehicle_id"]


def test_a_corrected_form_can_reuse_its_key_after_a_422(settings):
    with make_client(settings) as c:
        assert post(c, form(load_weight_kg=99999)).status_code == 422
        assert post(c, form()).status_code == 201


# --------------------------------------------------------------------------- shows everywhere


def test_new_shipment_is_in_the_table_the_driver_picker_and_the_trip_card(settings):
    with make_client(settings) as c:
        ships0 = c.get("/api/shipments").json()["shipments"]
        drivers0 = {d["driver_id"] for d in c.get("/api/drivers").json()}
        created(c)
        ships1 = {s["shipment_id"]: s for s in c.get("/api/shipments").json()["shipments"]}
        drivers1 = {d["driver_id"]: d for d in c.get("/api/drivers").json()}
        mine = c.get("/api/shipments", params={"driver_id": "DRV008"}).json()["shipments"]
    assert "DRV008" not in drivers0 and len(ships1) == len(ships0) + 1
    s = ships1["SHP1022"]
    assert s["status"] == "ASSIGNED" and s["order_reference"] == "ORD-260804-022"
    assert s["driver"]["name"] == "Ashok Prajapat" and s["vehicle"]["registration"] == "RJ19GT4108"
    assert s["facility"]["facility_id"] == "FAC-JAI-01"
    assert s["appointment"]["slot_id"] == "SLOT-JAI-008" and s["hold"] is None  # D29
    assert s["journey"]["stage"] == "ASSIGNED"  # same as the seed's ASSIGNED SHP1018
    assert [x["shipment_id"] for x in drivers1["DRV008"]["shipments"]] == ["SHP1022"]
    assert [x["shipment_id"] for x in mine] == ["SHP1022"]


def test_feasibility_gives_feasible_afternoon_slots_for_the_new_standard_load(settings):
    with make_client(settings) as c:
        created(c)
        r = c.get("/api/feasibility", params={"shipment_id": "SHP1022"})
        whatif = c.get("/api/feasibility", params={"shipment_id": "SHP1022", "eta": "16:00"})
    assert r.status_code == 200, r.text
    lens = r.json()
    assert lens["counts"]["feasible"] > 0
    feasible = [v for v in lens["slots"] if v["verdict"] == "FEASIBLE"]
    assert all(v["start"] >= "2026-08-04T14:30" for v in feasible)
    assert whatif.status_code == 200 and whatif.json()["counts"]["feasible"] > 0


def test_analytics_counts_move_with_the_new_load(settings):
    with make_client(settings) as c:
        before = c.get("/api/analytics/overview").json()
        created(c)
        after = c.get("/api/analytics/overview").json()
    late0, late1 = before["metrics"]["running_late"], after["metrics"]["running_late"]
    assert late1["denominator"] == late0["denominator"] + 1  # one more live inbound truck
    assert late1["value"] == late0["value"]  # on plan: ETA = original ETA
    assert after["metrics"]["double_bookings_live"]["value"] == 0


def test_form_options_list_drivers_vehicles_and_facilities(settings):
    with make_client(settings) as c:
        body = c.get("/api/shipments/form").json()
    drivers = {d["driver_id"]: d for d in body["drivers"]}
    assert drivers["DRV008"]["live_loads"] == 0 and drivers["DRV006"]["live_loads"] == 2
    assert drivers["DRV008"]["carrier_id"] == "CAR004"
    veh = {v["vehicle_id"]: v for v in body["vehicles"]}
    assert veh["VEH008"]["capacity_kg"] == 14500 and veh["VEH005"]["refrigerated"] is True
    assert [f["facility_id"] for f in body["facilities"]] == ["FAC-GGN-01", "FAC-JAI-01"]
    assert "Textiles" in body["product_categories"]
    assert body["status_on_create"] == "ASSIGNED" and body["defaults"]["expected_unload_min"] == 45


# --------------------------------------------------------------------------- timeline


def test_timeline_first_event_is_shipment_created_by_a_person_then_the_row(settings):
    with make_client(settings) as c:
        created(c)
        body = c.get("/api/timeline", params={"shipment_id": "SHP1022"}).json()
    ev = body["events"]
    assert [(e["tag"], e["kind"]) for e in ev[:2]] == [
        ("Person", "shipment_created"),
        ("Database", "shipment_row"),
    ]
    assert ev[0]["text"].startswith("Shipment created by Demo desk on the portal")
    assert "DRV008" in ev[0]["text"] and "ETA 14:30" in ev[0]["text"]
    assert ev[0]["rows"] == ["shipment_events SEV-SHP1022-CREATED"]
    assert "code books the dock next (D29)" in ev[1]["text"]
    assert body["counts"]["Person"] == 1 and body["counts"]["Code"] == 1
    assert body["seed_only"] is False and body["created_on_portal"] is True
    assert "Planned on the portal by Demo desk at 10:15" in body["note"]
    assert body["driver_url"] == "/driver?driver=DRV008&shipment=SHP1022"
    assert "shipment_events" in body["sources"]


def test_seed_timeline_is_unchanged_and_finished_loads_have_no_driver_link(settings):
    with make_client(settings) as c:
        seed = c.get("/api/timeline", params={"shipment_id": "SHP1006"}).json()
        done = c.get("/api/timeline", params={"shipment_id": "SHP1001"}).json()
    assert seed["created_on_portal"] is False and seed["seed_only"] is True
    assert seed["driver_url"] == "/driver?driver=DRV006&shipment=SHP1006"
    assert done["driver_url"] is None


# --------------------------------------------------------------------------- live flow


def drv008_booking_llm() -> FakeLLM:
    return FakeLLM(
        facts=[
            DriverFacts(eta_time="15:00", delay_reason="TRAFFIC", intent="ASK_OPTIONS"),
            DriverFacts(intent="CHOOSE_OPTION", chosen_option=1),
            DriverFacts(intent="CONFIRM"),
        ],
        choices=[
            ToolChoice(action="identify_shipment"),
            ToolChoice(action="search_options"),
            ToolChoice(action="hold_option", arguments={"option": 1}),
            ToolChoice(action="confirm_hold"),
        ],
    )


def test_full_live_flow_create_chat_hold_yes_booking_on_the_timeline(settings):
    """D29: created → booked by code (PLANNER); the driver reports a delay → options, the booking
    untouched; option 1 → hold, still untouched; YES → the new booking replaces the planned one in
    the same transaction."""
    clk = FixedClock(SNAPSHOT_TS)
    with make_client(settings, drv008_booking_llm(), clk) as c:
        made = created(c)
        sid, planned = made["shipment_id"], made["booking"]["appointment_id"]
        clk.advance(timedelta(seconds=40))
        shown = say(c, "DRV008", "Traffic near Dudu. Reaching Jaipur by 15:00.", "m-wp7-0001")
        assert shown["state"] == "OPTIONS_SHOWN"
        steps = shown["trace"]["steps"]
        assert steps[0]["tool"] == "identify_shipment"
        assert steps[0]["result"]["status"] == "RESOLVED"  # its only live load: no question
        assert [a["appointment_status"] for a in appointments_of(settings.working_db, sid)] == [
            "CONFIRMED"
        ]
        clk.advance(timedelta(seconds=20))
        held = say(c, "DRV008", "1", "m-wp7-0002")
        assert held["state"] == "HELD"
        slot = held["trace"]["outcome"]["slot_id"]
        assert appointments_of(settings.working_db, sid)[0]["appointment_id"] == planned
        clk.advance(timedelta(seconds=15))
        booked = say(c, "DRV008", "YES", "m-wp7-0003")
        assert booked["state"] == "CONFIRMED"
        tl = c.get("/api/timeline", params={"shipment_id": sid}).json()
        board = c.get("/api/board", params={"facility_id": "FAC-JAI-01"}).json()
        ship = c.get("/api/shipments", params={"driver_id": "DRV008"}).json()["shipments"][0]
    kinds = [e["kind"] for e in tl["events"]]
    assert kinds[:3] == ["shipment_created", "shipment_row", "plan_booking"]
    talk = kinds.index("driver_message")
    assert kinds.index("appointment") < talk  # the planned booking, before the driver spoke
    assert max(i for i, k in enumerate(kinds) if k == "appointment") > talk  # the rebooking
    texts = [e["text"] for e in tl["events"] if e["kind"] == "appointment"]
    assert any(planned in x and "CANCELLED" in x for x in texts)
    assert any("CONFIRMED" in x and "(DRIVER_CHAT)" in x for x in texts)
    assert tl["note"] is None and tl["seed_only"] is False
    assert any(
        s["slot_id"] == slot and s["state"] == "BOOKED" and s["shipment_id"] == sid
        for s in board["slots"]
    )
    assert ship["appointment"]["slot_id"] == slot and ship["appointment"]["status"] == "CONFIRMED"
    apts = appointments_of(settings.working_db, sid)
    assert [(a["appointment_status"], a["booking_source"]) for a in apts] == [
        ("CANCELLED", "PLANNER"),
        ("CONFIRMED", "DRIVER_CHAT"),
    ]
    no_violations(settings.working_db)


def two_loads_llm() -> FakeLLM:
    # 20:00 matches no live ETA within 60 min, and the words name no city or product: D15 cannot
    # tell the loads apart from the message alone.
    return FakeLLM(
        facts=[DriverFacts(eta_time="20:00", intent="REPORT_DELAY")],
        choices=[ToolChoice(action="identify_shipment"), ToolChoice(action="search_options")],
    )


def drv006_third_load(c):
    return created(
        c,
        form(driver_id="DRV006", vehicle_id="VEH015", load_weight_kg=7000, planned_eta="18:00"),
        key="key-drv006-0001",
    )


# --------------------------------------------------------------------------- D29: booked on create

REEFER = {
    "driver_id": "DRV011",  # Ramesh Choudhary, CAR003
    "vehicle_id": "VEH005",  # PB10RF4105, CAR003 REEFER_32, 17,500 kg
    "required_dock_type": "REEFER",
    "temperature_control_required": True,
    "product_category": "Dairy products",
    "load_weight_kg": 15000,
    "expected_unload_min": 60,
}


def appointments_of(path, sid):
    return rows(
        path,
        "SELECT appointment_id, slot_id, appointment_status, booking_source FROM appointments "
        "WHERE shipment_id = ? ORDER BY booked_at, rowid",
        (sid,),
    )


def no_violations(path):
    conn = db.connect(path)
    try:
        assert capacity.integrity_violations(conn) == []
    finally:
        conn.close()


def test_create_books_the_first_feasible_slot_for_the_planned_eta(settings):
    with make_client(settings) as c:
        made = created(c)  # STANDARD, ETA 14:30, 45 min unload
        board = c.get("/api/board", params={"facility_id": "FAC-JAI-01"}).json()
        ship = c.get("/api/shipments", params={"driver_id": "DRV008"}).json()["shipments"][0]
    b = made["booking"]
    assert (b["status"], b["slot_id"], b["dock_code"]) == ("BOOKED", "SLOT-JAI-008", "D1")
    assert b["slot_start"].startswith("2026-08-04T15:00") and b["report_by"][11:16] == "14:50"
    assert b["handoff_id"] is None
    [apt] = appointments_of(settings.working_db, "SHP1022")
    assert apt == {
        "appointment_id": b["appointment_id"],
        "slot_id": "SLOT-JAI-008",
        "appointment_status": "CONFIRMED",
        "booking_source": "PLANNER",
    }
    assert any(
        s["slot_id"] == "SLOT-JAI-008" and s["state"] == "BOOKED" and s["shipment_id"] == "SHP1022"
        for s in board["slots"]
    )
    assert ship["appointment"]["slot_id"] == "SLOT-JAI-008" and ship["hold"] is None
    assert rows(settings.working_db, "SELECT hold_status FROM holds") == [
        {"hold_status": "CONFIRMED"}
    ]
    no_violations(settings.working_db)


def test_a_retry_returns_the_same_booking_and_books_once(settings):
    with make_client(settings) as c:
        first = created(c)
        again = post(c, form())
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert again.json()["booking"] == first["booking"]
    assert len(appointments_of(settings.working_db, "SHP1022")) == 1
    assert count(settings.working_db, "holds") == 1


def test_reefer_load_is_booked_on_the_reefer_dock(settings):
    with make_client(settings) as c:
        b = created(c, form(**REEFER, planned_eta="15:30"))["booking"]
    assert (b["status"], b["slot_id"], b["dock_code"]) == ("BOOKED", "SLOT-JAI-065", "D5")
    no_violations(settings.working_db)


def test_reefer_load_with_no_slot_is_created_and_handed_to_a_person(settings):
    # 18:30: D5, Jaipur's only reefer dock, is down 18:00-22:00 (DEVT002), as for SHP1015 (L6).
    with make_client(settings) as c:
        made = created(c, form(**REEFER, planned_eta="18:30"))
        q = c.get("/api/cases").json()
    b = made["booking"]
    assert b["status"] == "HANDED_OFF" and b["reason"] == "PERISHABLE_URGENT"
    assert b["appointment_id"] is None and "decide within 30 minutes" in b["recommended_action"]
    assert made["shipment"]["appointment"] is None
    assert appointments_of(settings.working_db, "SHP1022") == []
    mine = [x for x in q["cases"] if x["shipment_id"] == "SHP1022"]
    assert len(mine) == 1 and mine[0]["handoff_id"] == b["handoff_id"]
    assert mine[0]["urgency"] == "URGENT" and mine[0]["thread_id"] is None
    assert count(settings.working_db, "holds") == 0
    no_violations(settings.working_db)


def test_concurrent_creates_for_the_same_eta_book_different_slots(settings):
    with make_client(settings):  # builds the working copy
        pass
    path = settings.working_db
    out: dict[str, plan_booking.PlanBooking] = {}
    errors: list[BaseException] = []
    start = threading.Barrier(6)

    def worker(i: int) -> None:
        conn = db.connect(path)
        try:
            start.wait()
            key = f"key-plan-race-{i:04d}"
            made = planning.create_shipment(conn, form(), key, SNAPSHOT_TS, DEFAULT_TZ)
            out[made.shipment_id] = plan_booking.book_new_shipment(
                conn, made.shipment_id, key=key, clock=FixedClock(SNAPSHOT_TS), settings=settings
            )
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)
        finally:
            conn.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(out) == 6 and all(b.status == "BOOKED" for b in out.values())
    slots = [b.slot_id for b in out.values()]
    assert len(set(slots)) == 6  # one truck per slot, never two
    no_violations(path)


def test_form_lists_each_drivers_reefer_capacity(settings):
    with make_client(settings) as c:
        drivers = {d["driver_id"]: d for d in c.get("/api/shipments/form").json()["drivers"]}
    assert drivers["DRV011"]["reefer_capacity_kg"] == 17500  # CAR003: VEH005
    assert drivers["DRV010"]["reefer_capacity_kg"] == 18000  # CAR002: VEH010
    assert drivers["DRV008"]["reefer_capacity_kg"] == 0  # CAR004 has no refrigerated truck
    assert drivers["DRV001"]["reefer_capacity_kg"] == 0  # CAR001 neither


def test_shipments_js_lists_only_reefer_drivers_for_a_reefer_load(settings):
    with make_client(settings) as c:
        js = c.get("/static/js/shipments.js").text
    assert "d.reefer_capacity_kg >= kg" in js
    assert "$('f-dock').onchange" in js or "$('f-dock').addEventListener('change'" in js


def test_timeline_shows_codes_booking_right_after_the_create(settings):
    with make_client(settings) as c:
        made = created(c)
        body = c.get("/api/timeline", params={"shipment_id": "SHP1022"}).json()
    ev = body["events"]
    assert [e["kind"] for e in ev[:2]] == ["shipment_created", "shipment_row"]
    assert ev[2]["tag"] == "Code" and ev[2]["kind"] == "plan_booking"
    assert "D1 15:00" in ev[2]["text"] and "14:30" in ev[2]["text"]
    booked = [e for e in ev if e["kind"] == "appointment"]
    assert booked and f"{made['booking']['appointment_id']} CONFIRMED" in booked[-1]["text"]
    assert "(PLANNER)" in booked[-1]["text"] and not any("Seed:" in e["text"] for e in ev)


def test_timeline_shows_the_hand_off_when_no_slot_fits(settings):
    with make_client(settings) as c:
        made = created(c, form(**REEFER, planned_eta="18:30"))
        body = c.get("/api/timeline", params={"shipment_id": "SHP1022"}).json()
    ev = body["events"]
    assert ev[2]["tag"] == "Code" and ev[2]["kind"] == "plan_booking"
    assert "no slot" in ev[2]["text"].lower() and "PERISHABLE_URGENT" in ev[2]["text"]
    assert any(made["booking"]["handoff_id"] in " ".join(e["rows"]) for e in ev[3:])


def test_driver_with_several_loads_is_asked_without_a_selection(settings):
    with make_client(settings, two_loads_llm()) as c:
        drv006_third_load(c)
        out = say(c, "DRV006", "Running late, will reach by 20:00", "m-wp7-0101")
    assert out["trace"]["steps"][0]["result"]["status"] == "AMBIGUOUS"


def test_driver_app_selection_resolves_the_load_for_a_driver_with_several(settings):
    with make_client(settings, two_loads_llm()) as c:
        made = drv006_third_load(c)
        out = say(
            c, "DRV006", "Running late, will reach by 20:00", "m-wp7-0102", made["shipment_id"]
        )
        state = rows(settings.working_db, "SELECT shipment_id FROM thread_state")
    assert out["trace"]["steps"][0]["result"]["status"] == "RESOLVED"
    assert state == [{"shipment_id": made["shipment_id"]}]


def test_a_selection_that_is_not_the_drivers_load_is_ignored(settings):
    with make_client(settings, two_loads_llm()) as c:
        drv006_third_load(c)
        out = say(c, "DRV006", "Running late, will reach by 20:00", "m-wp7-0103", "SHP1013")
    assert out["trace"]["steps"][0]["result"]["status"] == "AMBIGUOUS"


# --------------------------------------------------------------------------- reset


def test_reset_demo_removes_created_shipments_and_the_guard_still_passes(settings):
    with make_client(settings) as c:
        created(c)
        assert count(settings.working_db, "shipments") == 22
        assert c.post("/api/reset").status_code == 200
        assert count(settings.working_db, "shipments") == 21
        assert count(settings.working_db, "shipment_events") == 0
        assert c.get("/api/timeline", params={"shipment_id": "SHP1022"}).status_code == 404
    conn = db.connect(settings.working_db)
    try:
        assert demo_time.unclassified_date_columns(conn) == []
        assert demo_time.missing_registered_columns(conn) == []
    finally:
        conn.close()


def test_reset_shifts_a_fresh_copy_even_after_shipments_were_created(tmp_path):
    # system mode on a later day: Reset rebuilds from the seed, so shipment_events is empty again
    # and the whole-day shift (which refuses run-time rows) still runs.
    from datetime import datetime

    s = replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")
    clk = FixedClock(datetime(2026, 11, 26, 10, 0, tzinfo=DEFAULT_TZ))
    with make_client(s, clock=clk) as c:
        r = post(c, form(planned_departure="10:30", planned_eta="13:00"))
        assert r.status_code == 201, r.text
        assert r.json()["order_reference"] == "ORD-261126-001"
        assert r.json()["shipment"]["planned_eta"] == "2026-11-26T13:00:00+05:30"
        assert c.post("/api/reset").json()["data_date"] == "2026-11-26"
    assert count(s.working_db, "shipments") == 21


# --------------------------------------------------------------------------- pages


def static(c, path):
    r = c.get(path)
    assert r.status_code == 200, path
    return r.text


def test_shipments_page_has_the_button_and_the_modal_form(settings):
    with make_client(settings) as c:
        html = static(c, "/shipments")
    assert 'id="plan-open"' in html and "Plan new shipment" in html
    assert 'id="plan"' in html and 'role="dialog"' in html and 'aria-modal="true"' in html
    for fid in ("f-fac", "f-origin", "f-cust", "f-prod", "f-kg", "f-pal", "f-dock", "f-temp",
                "f-prio", "f-drv", "f-veh", "f-dep", "f-eta", "f-unl"):  # fmt: skip
        assert f'id="{fid}"' in html, fid
    assert 'type="time"' in html and "Create shipment" in html
    assert "Reset demo removes shipments created here." in html
    # every server field has an error line under it
    for field in planning.FIELDS:
        if field not in ("origin_name", "origin_city"):
            assert f'data-f="{field}"' in html, field
    assert 'data-f="origin_name origin_city"' in html


def test_shipments_js_posts_with_an_idempotency_key_and_goes_to_the_timeline(settings):
    with make_client(settings) as c:
        js = static(c, "/static/js/shipments.js")
    assert "'/api/shipments/form'" in js
    assert "'/api/shipments', { method: 'POST'" in js
    assert "'Idempotency-Key': planKey" in js and "planKey = newKey()" in js
    assert "r.status === 422" in js and "showErrors(out.errors" in js
    assert "location.href = out.timeline_url" in js
    assert "Shipment ${out.shipment_id} created" in js


def test_timeline_page_offers_the_driver_app_for_this_load(settings):
    with make_client(settings) as c:
        html = static(c, "/timeline")
        js = static(c, "/static/js/timeline.js")
    assert 'id="drvlink"' in html and "Open the driver app for this load" in html
    assert "body.driver_url" in js and "link.href = body.driver_url" in js


def test_driver_app_preselects_the_load_and_sends_it_with_each_message(settings):
    with make_client(settings) as c:
        drv = static(c, "/static/js/driver.js")
        phone = static(c, "/static/js/phone.js")
    assert "q.get('shipment')" in drv
    assert "shipment: () => (chosen && shipId ? shipId : null)" in drv
    assert "msg.shipment_id = sel" in phone
