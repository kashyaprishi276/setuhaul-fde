"""GET /api/feasibility: the X-Ray lens (decision D17). Read-only, straight from
feasibility.evaluate_options, with the caller's own web thread ETA when one exists."""

import sqlite3
from dataclasses import replace

import pytest
from starlette.testclient import TestClient

from setuhaul import db, repo
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, Reason, ToolChoice, Verdict
from setuhaul.domain import eta, feasibility
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

REASONS = {r.value for r in Reason}
VERDICTS = {v.value for v in Verdict}
READ_ONLY_TABLES = (
    "holds",
    "slot_claims",
    "idempotency",
    "chat_messages",
    "thread_state",
    "handoffs",
)


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def drv006_llm() -> FakeLLM:
    # DRV006 / SHP1006 (THR001's message): "Traffic after Shahpura. Reaching around 11:20.
    # Any slot after 12?"
    return FakeLLM(
        facts=[
            DriverFacts(
                eta_time="11:20",
                delay_reason="TRAFFIC",
                vague_time=True,
                earliest_wanted="12:00",
                intent="ASK_OPTIONS",
            )
        ],
        choices=[
            ToolChoice(action="identify_shipment"),
            ToolChoice(action="search_options"),
            ToolChoice(action="reply"),
        ],
    )


def make_client(settings, llm=None):
    app = create_app(
        settings, clock=FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


def lens(c, shipment_id):
    r = c.get("/api/feasibility", params={"shipment_id": shipment_id})
    assert r.status_code == 200, r.text
    return r.json()


def table_counts(path):
    conn = sqlite3.connect(path)
    try:
        out = {}
        for t in READ_ONLY_TABLES:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)
            ).fetchone()
            out[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] if exists else None
        return out
    finally:
        conn.close()


def test_shp1006_counts_add_up_and_use_real_enum_values(settings):
    with make_client(settings) as c:
        body = lens(c, "SHP1006")
    assert body["shipment_id"] == "SHP1006" and body["facility_id"] == "FAC-JAI-01"
    assert body["now"].startswith("2026-08-04T10:15")
    assert body["eta_used"]["source"] == "db"  # no web thread in this session yet
    n = body["counts"]
    assert n["checked"] == len(body["slots"]) == 79
    assert n["feasible"] + n["refused"] + n["past"] + n["needs_approval"] == n["checked"]
    assert n["feasible"] == sum(
        1 for s in body["slots"] if s["verdict"] == "FEASIBLE" and not s["past"]
    )
    for s in body["slots"]:
        assert s["verdict"] in VERDICTS
        assert set(s["reasons"]) <= REASONS
        assert s["offered_rank"] is None
    assert set(n["by_reason"]) <= REASONS
    assert sum(n["by_reason"].values()) == sum(
        len(s["reasons"]) for s in body["slots"] if not s["past"]
    )


def test_shp1006_equals_evaluate_options_no_paraphrase(settings):
    with make_client(settings) as c:
        body = lens(c, "SHP1006")
        conn = db.connect(settings.working_db)
        try:
            sc = repo.load_shipment_context(conn, "SHP1006")
            est = eta.estimate_eta(
                sc, None, repo.latest_eta_update(conn, "SHP1006"), SNAPSHOT_TS, settings
            )
            snap = repo.load_facility_snapshot(conn, sc.facility_id, SNAPSHOT_TS)
            expected = feasibility.evaluate_options(sc, est, snap, SNAPSHOT_TS, settings)
        finally:
            conn.close()
    got = [(s["slot_id"], s["verdict"], tuple(s["reasons"])) for s in body["slots"]]
    want = [(o.slot_ids[0], o.verdict.value, tuple(r.value for r in o.reasons)) for o in expected]
    assert got == want
    assert body["eta_used"]["latest"] == est.latest.isoformat()


def test_shp1015_reefer_load_refused_on_every_non_reefer_dock(settings):
    with make_client(settings) as c:
        body = lens(c, "SHP1015")  # DRV015, dairy, temperature controlled
    for s in body["slots"]:
        if s["dock_code"] != "D5":
            assert s["verdict"] == "INFEASIBLE"
            assert "REEFER_REQUIRED" in s["reasons"]
        else:
            assert "REEFER_REQUIRED" not in s["reasons"]


def test_shp1016_heavy_31t_only_d6_is_compatible(settings):
    with make_client(settings) as c:
        body = lens(c, "SHP1016")  # DRV007, HEAVY, 31,000 kg; D6 takes 35 t
    for s in body["slots"]:
        if s["dock_code"] == "D6":
            assert not {"DOCK_TYPE_MISMATCH", "OVERWEIGHT"} & set(s["reasons"])
        else:
            assert s["verdict"] == "INFEASIBLE"
            assert "DOCK_TYPE_MISMATCH" in s["reasons"]
            assert "OVERWEIGHT" in s["reasons"]  # every other Jaipur dock is 20-25 t


def test_devt001_d3_leveller_outage_refuses_d3_in_window(settings):
    with make_client(settings) as c:
        body = lens(c, "SHP1006")
    d3 = {s["start"][11:16]: s for s in body["slots"] if s["dock_code"] == "D3"}
    for hhmm in ("11:00", "12:00"):  # DEVT001: 09:15-13:00
        assert d3[hhmm]["verdict"] == "INFEASIBLE"
        assert "DOCK_UNAVAILABLE" in d3[hhmm]["reasons"]
    assert "DOCK_UNAVAILABLE" not in d3["14:00"]["reasons"]


def test_unknown_shipment_is_404(settings):
    with make_client(settings) as c:
        assert c.get("/api/feasibility", params={"shipment_id": "SHP9999"}).status_code == 404
        assert c.get("/api/feasibility").status_code == 422


def test_read_only_ten_calls_change_no_rows(settings):
    with make_client(settings, drv006_llm()) as c:
        c.post(
            "/api/chat",
            json={"driver_id": "DRV006", "text": "Reaching 11:20", "client_msg_id": "m-ro-0001"},
        )
        before = table_counts(settings.working_db)
        for sh in ("SHP1006", "SHP1013", "SHP1015", "SHP1016", "SHP1006") * 2:
            lens(c, sh)
        after = table_counts(settings.working_db)
    assert before == after
    assert before["thread_state"] is not None and before["chat_messages"] > 0


def test_offered_rank_matches_the_threads_options_in_this_session_only(settings):
    with make_client(settings, drv006_llm()) as c:
        r = c.post(
            "/api/chat",
            json={
                "driver_id": "DRV006",
                "text": "Traffic after Shahpura. Reaching around 11:20. Any slot after 12?",
                "client_msg_id": "m-xray-0001",
            },
        ).json()
        assert r["state"] == "OPTIONS_SHOWN"
        th = c.get(f"/api/thread/{r['thread_id']}").json()
        shown = [o["slot_ids"][0] for o in th["options_json"]]
        assert 1 <= len(shown) <= 3
        body = lens(c, "SHP1006")
        ranked = sorted(
            (s for s in body["slots"] if s["offered_rank"]), key=lambda s: s["offered_rank"]
        )
        assert [s["slot_id"] for s in ranked] == shown
        assert [s["offered_rank"] for s in ranked] == list(range(1, len(shown) + 1))
        assert all(s["verdict"] == "FEASIBLE" for s in ranked)  # code only offers FEASIBLE
        assert body["eta_used"]["source"] == "thread"
        assert body["filters"]["earliest_wanted"].startswith("2026-08-04T12:00")
        assert body["thread"] == {"thread_id": r["thread_id"], "state": "OPTIONS_SHOWN"}

        # Another mentor's session (no cookie): never sees DRV006's thread.
        other = TestClient(c.app)
        theirs = lens(other, "SHP1006")
        assert all(s["offered_rank"] is None for s in theirs["slots"])
        assert theirs["eta_used"]["source"] == "db" and theirs["thread"] is None
