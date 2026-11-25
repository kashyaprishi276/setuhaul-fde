"""GET /api/feasibility?eta=HH:MM (WP4, feature #3): the X-Ray lens for a what-if gate time.
Verdicts and reasons are domain/feasibility.py's, re-run with only the ETA replaced. `earliest`
is code's counterfactual ("D2 12:00 fits if the truck reaches the gate by 12:20"), found by
re-running evaluate_options every 5 minutes. No eta: the lens is exactly as before. Read-only."""

import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from setuhaul import db, repo
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import Confidence, EtaEstimate, EtaSource, Reason, Verdict
from setuhaul.domain import feasibility
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

REASONS = {r.value for r in Reason}
READ_ONLY_TABLES = (
    "holds",
    "slot_claims",
    "appointments",
    "idempotency",
    "chat_messages",
    "thread_state",
    "handoffs",
)


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


@pytest.fixture
def client(settings):
    app = create_app(settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda s: None)
    with TestClient(app) as c:
        yield c


def lens(c, shipment_id, eta=None):
    params = {"shipment_id": shipment_id}
    if eta is not None:
        params["eta"] = eta
    r = c.get("/api/feasibility", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def by_slot(body):
    return {s["slot_id"]: s for s in body["slots"]}


def domain_verdict(settings, shipment_id, slot_id, hhmm):
    """evaluate_options straight from the domain, for one gate time on the snapshot day."""
    conn = db.connect(settings.working_db)
    try:
        sc = repo.load_shipment_context(conn, shipment_id)
        snap = repo.load_facility_snapshot(conn, sc.facility_id, SNAPSHOT_TS)
        h, m = map(int, hhmm.split(":"))
        at = SNAPSHOT_TS.replace(hour=h, minute=m)
        est = EtaEstimate(
            shipment_id=shipment_id,
            earliest=at,
            latest=at,
            confidence=Confidence.HIGH,
            source=EtaSource.MESSAGE,
            basis="test",
        )
        opts = feasibility.evaluate_options(sc, est, snap, SNAPSHOT_TS, settings)
    finally:
        conn.close()
    return next(o for o in opts if o.slot_ids[0] == slot_id)


def test_no_eta_output_is_unchanged(client):
    body = lens(client, "SHP1006")
    assert "earliest" not in body and "what_if" not in body
    assert all("latest_gate" not in s for s in body["slots"])
    assert body["eta_used"]["source"] == "db" and body["eta_used"]["time"] == "11:20"


def test_shp1006_at_its_current_eta_equals_todays_lens(client):
    today = lens(client, "SHP1006")
    assert today["eta_used"]["time"] == "11:20"  # ETA006, HIGH
    what_if = lens(client, "SHP1006", eta="11:20")
    strip = [{k: v for k, v in s.items() if k != "latest_gate"} for s in what_if["slots"]]
    assert strip == today["slots"]
    assert what_if["counts"] == today["counts"]
    assert what_if["eta_used"]["source"] == "what_if"
    assert what_if["eta_used"]["time"] == "11:20"
    assert what_if["what_if"]["label"] == "WHAT-IF · NOTHING BOOKED"


def test_later_eta_removes_the_early_slots_with_domain_reasons(client):
    at_1120 = by_slot(lens(client, "SHP1006", eta="11:20"))
    late = lens(client, "SHP1006", eta="12:40")
    at_1240 = by_slot(late)
    # D2 12:00 (SLOT-JAI-019) fits at 11:20; at 12:40 the truck is at the dock 12:50, past
    # 12:00 + 30 min grace (RULE002): refused SLOT_ALREADY_STARTED.
    assert at_1120["SLOT-JAI-019"]["verdict"] == "FEASIBLE"
    assert at_1240["SLOT-JAI-019"]["verdict"] == "INFEASIBLE"
    assert "SLOT_ALREADY_STARTED" in at_1240["SLOT-JAI-019"]["reasons"]
    lost = [
        sid
        for sid, s in at_1120.items()
        if s["verdict"] == "FEASIBLE" and at_1240[sid]["verdict"] != "FEASIBLE"
    ]
    assert "SLOT-JAI-019" in lost
    for sid in lost:
        assert at_1120[sid]["start"] < "2026-08-04T12:40"  # only early slots go
        assert set(at_1240[sid]["reasons"]) <= REASONS
        assert {"SLOT_ALREADY_STARTED", "NEXT_SLOT_UNAVAILABLE"} & set(at_1240[sid]["reasons"])
    # A later arrival never makes a slot fit that did not fit earlier.
    gained = [
        sid
        for sid, s in at_1240.items()
        if s["verdict"] == "FEASIBLE" and at_1120[sid]["verdict"] != "FEASIBLE"
    ]
    assert gained == []
    assert late["counts"]["feasible"] < lens(client, "SHP1006")["counts"]["feasible"]


def test_earliest_for_shp1006_matches_the_domain(client, settings):
    late = lens(client, "SHP1006", eta="12:40")
    e = late["earliest"]
    cf = e["counterfactual"]
    assert (cf["slot_id"], cf["dock_code"], cf["start"], cf["latest_gate"]) == (
        "SLOT-JAI-019",
        "D2",
        "12:00",
        "12:20",
    )
    assert cf["reasons_at_eta"] == ["SLOT_ALREADY_STARTED"]
    assert e["line"].startswith("D2 12:00 fits if the truck reaches the gate by 12:20.")
    # 12:20 = slot start 12:00 + 30 min grace (RULE002) - 10 min gate-to-dock (D5). The domain
    # agrees at the 5-minute boundary: 12:20 fits, 12:25 does not.
    assert domain_verdict(settings, "SHP1006", "SLOT-JAI-019", "12:20").verdict is Verdict.FEASIBLE
    assert domain_verdict(settings, "SHP1006", "SLOT-JAI-019", "12:25").verdict is not (
        Verdict.FEASIBLE
    )
    # The first slot that fits at 12:40, straight from evaluate_options' order.
    ff = e["first_fit"]
    first = next(s for s in late["slots"] if s["verdict"] == "FEASIBLE" and not s["past"])
    assert (ff["slot_id"], ff["report_by"]) == (first["slot_id"], first["report_by"][11:16])
    assert by_slot(late)["SLOT-JAI-019"]["latest_gate"] == "12:20"

    on_time = lens(client, "SHP1006", eta="11:20")["earliest"]
    assert on_time["first_fit"]["slot_id"] == "SLOT-JAI-019"
    assert on_time["first_fit"]["report_by"] == "11:50"  # 12:00 - 10 min gate-to-dock
    assert on_time["first_fit"]["latest_gate"] == "12:20"


def test_timing_cannot_fix_a_compatibility_refusal(client):
    # SHP1016: HEAVY, 31,000 kg. D1 is a 25-t standard dock: no arrival time fixes it.
    body = lens(client, "SHP1016", eta="12:00")
    for s in body["slots"]:
        if s["dock_code"] == "D1":
            assert {"DOCK_TYPE_MISMATCH", "OVERWEIGHT"} <= set(s["reasons"])
            assert s["latest_gate"] is None


def test_bad_eta_is_422(client):
    for bad in ("25:00", "12:5", "noon", "12:60", ""):
        r = client.get("/api/feasibility", params={"shipment_id": "SHP1006", "eta": bad})
        assert r.status_code == 422, bad
    assert client.get("/whatif").status_code == 200


def test_what_if_is_read_only(client, settings):
    def counts():
        conn = sqlite3.connect(settings.working_db)
        try:
            return {
                t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in READ_ONLY_TABLES
            }
        finally:
            conn.close()

    before = counts()
    t = SNAPSHOT_TS
    for i in range(12):
        hhmm = f"{t + timedelta(minutes=35 * i):%H:%M}"
        lens(client, ("SHP1006", "SHP1015", "SHP1016")[i % 3], eta=hhmm)
    assert counts() == before
