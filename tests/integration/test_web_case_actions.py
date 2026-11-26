"""Human review /cases (round 6 WP8, D26), checkpoint 2: the actions.

POST /api/cases/{handoff_id}/{take|release|book|message|resolve|reescalate} (setuhaul.casework):
one BEGIN IMMEDIATE transaction each, audited in case_actions, idempotent by Idempotency-Key.
A person picks a slot; code books it through capacity.hold_option → confirm_hold (re-check at
commit, MANUAL_OVERRIDE). Then the timeline, analytics and the driver's chat show it.

Seed IDs: SHP1006 / DRV006 (ETA 11:20, current APT1006 on D4 10:00; D2 12:00 = SLOT-JAI-019 is its
first FEASIBLE slot; at a typed 21:00 gate time SLOT-JAI-014, D1 21:00, is NEEDS_APPROVAL
[STARTS_AFTER_LAST_START]); SHP1013 / DRV013 (ETA 11:00, SLOT-JAI-019 also fits it); SHP1015 /
DRV015 (L6 reefer, nothing fits in the evening). Reviewers: CON003 Anita Joshi, CON001 Neha
Bansal, CON002 Mahesh Verma, CON004 Rohit Arora, DESK. Now = SNAPSHOT_TS 10:15 unless stated."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from starlette.testclient import TestClient

from setuhaul import capacity, casework, db, escalation, repo
from setuhaul.agent import replies
from setuhaul.agent.llm import FakeLLM
from setuhaul.clock import EVENING_TS, SNAPSHOT_TS, FixedClock
from setuhaul.config import Settings
from setuhaul.contracts import DriverFacts, EscalationReason, ToolChoice
from setuhaul.domain.eta import estimate_eta
from setuhaul.domain.feasibility import evaluate_options
from setuhaul.web.app import create_app

pytestmark = pytest.mark.integration

WRITE_TABLES = ("holds", "slot_claims", "appointments", "case_actions", "case_resolutions")


@pytest.fixture
def settings(tmp_path):
    return replace(Settings.from_env({}), working_db=tmp_path / "web.sqlite")


def make_client(settings, clock=None, llm=None):
    app = create_app(
        settings, clock=clock or FixedClock(SNAPSHOT_TS), llm_factory=lambda s: llm or FakeLLM()
    )
    return TestClient(app)


def at(hhmm: str, day: datetime = SNAPSHOT_TS) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def escalate(settings, shipment_id, reason, when):
    conn = db.connect(settings.working_db)
    try:
        ctx = repo.load_shipment_context(conn, shipment_id) if shipment_id else None
        return escalation.escalate(
            conn,
            reason,
            key=f"test:{shipment_id}:{reason.value}:{when:%H%M}",
            clock=FixedClock(when),
            thread_id=None,
            ctx=ctx,
            facts=None,
            options_tried=[],
            needs_approval=[],
        ).handoff_id
    finally:
        conn.close()


def act(c, hid, action, reviewer="CON003", key=None, **body):
    return c.post(
        f"/api/cases/{hid}/{action}",
        json={"reviewer": reviewer, **body},
        headers={"Idempotency-Key": key or f"key-{action}-{reviewer}-{len(body)}-{hid}"},
    )


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def rows(settings, sql, args=()):
    conn = sqlite3.connect(settings.working_db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(x) for x in conn.execute(sql, args)]
    finally:
        conn.close()


def counts(settings):
    return {t: rows(settings, f"SELECT COUNT(*) AS n FROM {t}")[0]["n"] for t in WRITE_TABLES}


def violations(settings):
    conn = db.connect(settings.working_db)
    try:
        return capacity.integrity_violations(conn)
    finally:
        conn.close()


# --------------------------------------------------------------------------- take


def test_take_writes_taken_by_and_its_audit_row(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        body = ok(act(c, hid, "take", key="key-take-0001"))
        again = ok(act(c, hid, "take", key="key-take-0001"))  # a retry: same key, same body
    assert body["replayed"] is False and again["replayed"] is True
    assert again["action_id"] == body["action_id"]
    assert body["case"]["status"] == "TAKEN" and body["case"]["taken_by_name"] == "Anita Joshi"
    (h,) = rows(settings, "SELECT taken_by, taken_at FROM handoffs")
    assert h == {"taken_by": "CON003", "taken_at": "2026-08-04T10:15:00+05:30"}
    (a,) = rows(settings, "SELECT actor, action, idempotency_key FROM case_actions")
    assert a == {"actor": "CON003", "action": "TAKE", "idempotency_key": "key-take-0001"}


def test_second_reviewer_gets_409_already_taken_by(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take", "CON003"))
        r = act(c, hid, "take", "CON001")
    assert r.status_code == 409
    assert r.json()["error"] == "Already taken by Anita Joshi."
    assert counts(settings)["case_actions"] == 1


def test_same_key_with_another_body_is_refused(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take", "CON003", key="key-shared-001"))
        r = act(c, hid, "release", "CON003", key="key-shared-001")
        assert r.status_code == 409 and "Idempotency-Key" in r.json()["error"]
        assert act(c, hid, "take", key="short").status_code == 400  # key too short
        bad = c.post(f"/api/cases/{hid}/take", json={"reviewer": "CON003"})
        assert bad.status_code == 400  # no key at all
        assert act(c, hid, "take", "CON005").status_code == 422  # a vacant position
        assert act(c, "HO-NOPE", "take").status_code == 404
        assert act(c, hid, "approve").status_code == 404  # no such action


def race_take(settings, hid, reviewers):
    """Every reviewer takes `hid` at once: real threads, each with its own connection to the one
    SQLite file (like tests/concurrency). Returns (winners, losers, unexpected errors)."""
    barrier = threading.Barrier(len(reviewers))
    won: list[str] = []
    lost: list[tuple[str, int, str]] = []
    errors: list[BaseException] = []

    def take(rv: str) -> None:
        conn = db.connect(settings.working_db)
        try:
            barrier.wait()
            key = f"key-race-{rv}-{hid}"
            casework.run(conn, "take", hid, rv, {}, key, FixedClock(SNAPSHOT_TS), settings)
            won.append(rv)
        except casework.CaseError as exc:
            lost.append((rv, exc.status, exc.message))
        except BaseException as exc:  # reported by the caller
            errors.append(exc)
        finally:
            conn.close()

    threads = [threading.Thread(target=take, args=(rv,)) for rv in reviewers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return won, lost, errors


def test_concurrent_takes_one_wins_the_rest_get_409(settings):
    reviewers = ["CON001", "CON002", "CON003", "CON004", "DESK"]
    with make_client(settings):
        hids = [
            escalate(settings, s, EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
            for s in ("SHP1006", "SHP1013", "SHP1016")
        ]
    for hid in hids:
        won, lost, errors = race_take(settings, hid, reviewers)
        assert errors == []
        assert len(won) == 1 and len(lost) == len(reviewers) - 1
        assert all(status == 409 and msg.startswith("Already taken by") for _, status, msg in lost)
        (h,) = rows(settings, "SELECT taken_by FROM handoffs WHERE handoff_id = ?", (hid,))
        assert h["taken_by"] == won[0]
        takes = rows(settings, "SELECT actor FROM case_actions WHERE handoff_id = ?", (hid,))
        assert takes == [{"actor": won[0]}]


# --------------------------------------------------------------------------- state rules


def test_state_rules(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        # nothing but take on an untaken case
        for action, body in [
            ("resolve", {"outcome": "DRIVER_WILL_CALL"}),
            ("book", {"slot_id": "SLOT-JAI-019"}),
            ("message", {"text": "hello"}),
            ("release", {}),
            ("reescalate", {"note": "x"}),
        ]:
            r = act(c, hid, action, **body)
            assert r.status_code == 409 and "Take the case first" in r.json()["error"], action
        ok(act(c, hid, "take"))
        # only the reviewer who took it may act
        r = act(c, hid, "resolve", "CON001", outcome="DRIVER_WILL_CALL")
        assert r.status_code == 409 and "taken by Anita Joshi" in r.json()["error"]
        # bad input
        assert act(c, hid, "resolve", outcome="MAYBE").status_code == 422
        assert act(c, hid, "resolve", outcome="OTHER").status_code == 422  # OTHER needs a note
        r = act(c, hid, "resolve", outcome="BOOKED")
        assert r.status_code == 422 and "Nothing was booked" in r.json()["error"]
        assert act(c, hid, "reescalate").status_code == 422  # a note is needed
        r = act(c, hid, "message", text="hello")
        assert r.status_code == 422 and "no chat thread" in r.json()["error"]
        before = counts(settings)
        done = ok(act(c, hid, "resolve", outcome="DRIVER_WILL_CALL", note="He calls the gate."))
        assert done["case"]["status"] == "RESOLVED"
        assert counts(settings)["case_resolutions"] == before["case_resolutions"] + 1
        # a resolved case: nothing more
        for action, body in [
            ("book", {"slot_id": "SLOT-JAI-019"}),
            ("resolve", {"outcome": "OTHER", "note": "again"}),
            ("release", {}),
            ("reescalate", {"note": "x"}),
            ("take", {}),
        ]:
            r = act(c, hid, action, key=f"key-after-{action}", **body)
            assert r.status_code == 409 and "resolved" in r.json()["error"], action
    assert counts(settings)["appointments"] == before["appointments"]


def test_release_and_reescalate(settings):
    with make_client(settings) as c:
        older = escalate(settings, "SHP1013", EscalationReason.DRIVER_REQUEST, at("09:40"))
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take", key="key-rel-take-1"))
        rel = ok(act(c, hid, "release", key="key-rel-0001"))
        assert rel["case"]["status"] == "OPEN" and rel["case"]["taken_by"] is None
        ok(act(c, hid, "take", "CON001", key="key-rel-take-2"))  # someone else may take it now
        esc = ok(act(c, hid, "reescalate", "CON001", note="Needs the shift manager."))
        assert esc["result"] == {"urgency_before": "NORMAL", "urgency": "URGENT"}
        assert esc["case"]["urgency"] == "URGENT" and esc["case"]["status"] == "OPEN"
        order = [x["handoff_id"] for x in c.get("/api/cases").json()["cases"]]
    assert order == [hid, older]  # URGENT first, although it is younger
    actions = [
        r["action"] for r in rows(settings, "SELECT action FROM case_actions ORDER BY rowid")
    ]
    assert actions == ["TAKE", "RELEASE", "TAKE", "REESCALATE"]


# --------------------------------------------------------------------------- book


def test_reviewer_books_a_feasible_slot_through_capacity(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take"))
        view = c.get(f"/api/cases/{hid}").json()
        first = view["slots"]["feasible"][0]
        assert first["slot_id"] == "SLOT-JAI-019"
        body = ok(act(c, hid, "book", key="key-book-0001", slot_id="SLOT-JAI-019"))
        again = ok(act(c, hid, "book", key="key-book-0001", slot_id="SLOT-JAI-019"))
        board = c.get("/api/board").json()
        ship = c.get("/api/shipments", params={"driver_id": "DRV006"}).json()["shipments"]
    res = body["result"]
    assert res["outcome"] == "CONFIRMED" and res["dock_code"] == "D2"
    assert res["replaced_appointment_id"] == "APT1006"
    assert res["report_by"].startswith("2026-08-04T11:50")
    assert again["replayed"] is True and again["result"] == res
    (apt,) = rows(
        settings,
        "SELECT * FROM appointments WHERE appointment_id = ?",
        (res["appointment_id"],),
    )
    assert apt["appointment_status"] == "CONFIRMED" and apt["booking_source"] == "MANUAL_OVERRIDE"
    assert apt["slot_id"] == "SLOT-JAI-019"
    (old,) = rows(settings, "SELECT * FROM appointments WHERE appointment_id = 'APT1006'")
    assert old["appointment_status"] == "CANCELLED"
    assert old["cancellation_reason"] == (
        f"Replaced by coordinator booking {res['appointment_id']} (Anita Joshi)"
    )
    assert violations(settings) == []
    live = rows(
        settings,
        "SELECT 1 FROM appointments WHERE slot_id = 'SLOT-JAI-019' "
        "AND appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS')",
    )
    assert len(live) == 1
    (a,) = rows(settings, "SELECT * FROM case_actions WHERE action = 'BOOK'")
    assert a["actor"] == "CON003"
    # the booking shows on /docks and /shipments
    slot = next(s for s in board["slots"] if s["slot_id"] == "SLOT-JAI-019")
    assert slot["state"] == "BOOKED" and slot["shipment_id"] == "SHP1006"
    s1006 = next(s for s in ship if s["shipment_id"] == "SHP1006")
    assert s1006["appointment"]["appointment_id"] == res["appointment_id"]


def test_booking_on_a_typed_eta_records_it_as_the_agreed_eta(settings):
    """D26: a coordinator who books on a typed ETA has agreed that ETA with the driver (by phone),
    so it becomes the shipment's latest ETA (eta_updates OPERATIONS_OVERRIDE, HIGH) in the same
    transaction. Without it the Driver app keeps warning "your latest ETA is after this slot"."""
    eta_rows = "SELECT * FROM eta_updates WHERE shipment_id = 'SHP1006'"
    with make_client(settings) as c:
        seed_updates = len(rows(settings, eta_rows))
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take"))
        view = c.get(f"/api/cases/{hid}", params={"eta": "13:30"}).json()
        slot_id = view["slots"]["feasible"][0]["slot_id"]
        body = ok(act(c, hid, "book", key="key-eta-0001", slot_id=slot_id, eta="13:30"))
        again = ok(act(c, hid, "book", key="key-eta-0001", slot_id=slot_id, eta="13:30"))
        ship = c.get("/api/shipments", params={"driver_id": "DRV006"}).json()["shipments"]
        tl = c.get("/api/timeline", params={"shipment_id": "SHP1006"}).json()
    assert again["replayed"] is True
    (ev,) = [e for e in tl["events"] if e["kind"] == "case_eta"]
    assert ev["tag"] == "Database" and "13:30" in ev["text"] and "Anita Joshi" in ev["text"]
    updates = rows(settings, eta_rows + " ORDER BY created_at")
    assert len(updates) == seed_updates + 1  # the replay wrote nothing new
    new = updates[-1]
    assert new["source_type"] == "OPERATIONS_OVERRIDE" and new["confidence_code"] == "HIGH"
    assert new["declared_eta_ts"] == "2026-08-04T13:30:00+05:30"
    assert new["reported_by_driver_id"] is None
    assert "Anita Joshi" in new["note"] and hid in new["note"]
    (s,) = rows(settings, "SELECT latest_eta_ts FROM shipments WHERE shipment_id = 'SHP1006'")
    assert s["latest_eta_ts"] == "2026-08-04T13:30:00+05:30"
    s1006 = next(x for x in ship if x["shipment_id"] == "SHP1006")
    assert s1006["latest_eta"] == "2026-08-04T13:30:00+05:30"
    start = body["result"]["slot_start"]
    assert s1006["latest_eta"] <= start  # the Driver app's "ETA after slot" warning stays off
    (a,) = rows(settings, "SELECT payload_json FROM case_actions WHERE action = 'BOOK'")
    assert json.loads(a["payload_json"])["eta_update_id"] == new["eta_update_id"]
    assert violations(settings) == []


def test_booking_without_a_typed_eta_leaves_the_eta_alone(settings):
    with make_client(settings) as c:
        before = rows(settings, "SELECT COUNT(*) AS n FROM eta_updates")[0]["n"]
        hid = escalate(settings, "SHP1006", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take"))
        ok(act(c, hid, "book", key="key-noeta-0001", slot_id="SLOT-JAI-019"))
    assert rows(settings, "SELECT COUNT(*) AS n FROM eta_updates")[0]["n"] == before
    (s,) = rows(settings, "SELECT latest_eta_ts FROM shipments WHERE shipment_id = 'SHP1006'")
    assert s["latest_eta_ts"] == "2026-08-04T11:20:00+05:30"
    (a,) = rows(settings, "SELECT payload_json FROM case_actions WHERE action = 'BOOK'")
    assert json.loads(a["payload_json"])["eta_update_id"] is None


def test_a_slot_a_driver_booked_a_moment_ago_is_taken_by_other_and_nothing_is_written(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1013", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take"))
        assert c.get(f"/api/cases/{hid}").json()["slots"]["feasible"][0]["slot_id"] == (
            "SLOT-JAI-019"
        )
        # Meanwhile DRV006 books D2 12:00 in the driver flow (same capacity code).
        conn = db.connect(settings.working_db)
        try:
            clk = FixedClock(SNAPSHOT_TS)
            ctx = repo.load_shipment_context(conn, "SHP1006")
            est = estimate_eta(
                ctx, None, repo.latest_eta_update(conn, "SHP1006"), SNAPSHOT_TS, settings
            )
            snap = repo.load_facility_snapshot(conn, ctx.facility_id, SNAPSHOT_TS)
            opt = next(
                o
                for o in evaluate_options(ctx, est, snap, SNAPSHOT_TS, settings)
                if o.slot_ids[0] == "SLOT-JAI-019"
            )
            h = capacity.hold_option(
                conn, opt, key="drv-k1", thread_id=None, clock=clk, settings=settings
            )
            capacity.confirm_hold(conn, h.hold_id, key="drv-k1", clock=clk, settings=settings)
        finally:
            conn.close()
        before = counts(settings)
        r = act(c, hid, "book", slot_id="SLOT-JAI-019")
        after = counts(settings)
        refreshed = c.get(f"/api/cases/{hid}").json()["slots"]
    assert r.status_code == 409
    assert r.json()["outcome"] == "TAKEN_BY_OTHER" and "taken a moment ago" in r.json()["error"]
    assert after == before  # no hold, claim, appointment or audit row
    assert "SLOT-JAI-019" not in [s["slot_id"] for s in refreshed["feasible"]]
    assert violations(settings) == []


def test_needs_approval_needs_the_flag_and_a_reason_then_books_and_audits(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1006", EscalationReason.NEEDS_APPROVAL, at("10:00"))
        ok(act(c, hid, "take"))
        before = counts(settings)
        r = act(c, hid, "book", key="key-na-0001", slot_id="SLOT-JAI-014", eta="21:00")
        assert r.status_code == 422 and r.json()["reasons"] == ["STARTS_AFTER_LAST_START"]
        r = act(
            c,
            hid,
            "book",
            key="key-na-0002",
            slot_id="SLOT-JAI-014",
            eta="21:00",
            approved_reasons=["STARTS_AFTER_LAST_START"],
        )
        assert r.status_code == 422  # the approval reason (note) is missing
        r = act(
            c,
            hid,
            "book",
            key="key-na-0003",
            slot_id="SLOT-JAI-014",
            eta="21:00",
            approved_reasons=["SLOT_TAKEN"],
            approval_note="no",
        )
        assert r.status_code == 422  # only approval reasons can be approved
        assert counts(settings) == before
        body = ok(
            act(
                c,
                hid,
                "book",
                key="key-na-0004",
                slot_id="SLOT-JAI-014",
                eta="21:00",
                approved_reasons=["STARTS_AFTER_LAST_START"],
                approval_note="Night crew on D1 until 22:30.",
            )
        )
    res = body["result"]
    assert res["outcome"] == "CONFIRMED" and res["verdict"] == "NEEDS_APPROVAL"
    assert res["reasons"] == ["STARTS_AFTER_LAST_START"]
    (a,) = rows(settings, "SELECT payload_json FROM case_actions WHERE action = 'BOOK'")
    p = json.loads(a["payload_json"])
    assert p["approved_reasons"] == ["STARTS_AFTER_LAST_START"]
    assert p["approval_note"] == "Night crew on D1 until 22:30."
    assert p["eta"] == "21:00" and p["eta_used"]["source"] == "what_if"
    (h,) = rows(settings, "SELECT approved_reasons FROM holds WHERE hold_id = ?", (res["hold_id"],))
    assert h["approved_reasons"] == "STARTS_AFTER_LAST_START"
    assert violations(settings) == []


def test_an_infeasible_slot_is_never_booked(settings):
    with make_client(settings) as c:
        hid = escalate(settings, "SHP1016", EscalationReason.NO_FEASIBLE_SLOT, at("10:00"))
        ok(act(c, hid, "take"))
        before = counts(settings)
        r = act(  # SHP1016 is HEAVY: D1 is the wrong dock type, approval or not
            c,
            hid,
            "book",
            slot_id="SLOT-JAI-014",
            eta="21:00",
            approved_reasons=["STARTS_AFTER_LAST_START", "FINISHES_AFTER_CLOSE"],
            approval_note="try",
        )
    assert r.status_code == 409 and r.json()["outcome"] == "NO_LONGER_FEASIBLE"
    assert counts(settings) == before


# --------------------------------------------------------------------------- live flows


def say(c, driver, text, mid):
    r = c.post("/api/chat", json={"driver_id": driver, "text": text, "client_msg_id": mid})
    assert r.status_code == 200, r.text
    return r.json()


def drv006_llm() -> FakeLLM:
    # DRV006 / SHP1006: ETA 11:20 → options shown; then "talk to a person" → DRIVER_REQUEST.
    return FakeLLM(
        facts=[
            DriverFacts(eta_time="11:20", delay_reason="TRAFFIC", intent="ASK_OPTIONS"),
            DriverFacts(intent="TALK_TO_PERSON"),
        ],
        choices=[ToolChoice(action="identify_shipment"), ToolChoice(action="search_options")],
    )


def test_live_flow_drv006_person_books_and_the_driver_sees_it(settings):
    with make_client(settings, llm=drv006_llm()) as c:
        say(c, "DRV006", "Stuck in traffic, reaching 11:20. Which slots?", "m-wp8-0001")
        r = say(c, "DRV006", "I want to talk to a person.", "m-wp8-0002")
        assert r["state"] == "ESCALATED"
        thread_id = r["thread_id"]
        (case,) = c.get("/api/cases").json()["cases"]
        assert case["reason_code"] == "DRIVER_REQUEST" and case["shipment_id"] == "SHP1006"
        hid = case["handoff_id"]
        ok(act(c, hid, "take"))
        ok(act(c, hid, "message", text="Anita here. Booking you a slot now."))
        booked = ok(act(c, hid, "book", slot_id="SLOT-JAI-019"))["result"]
        ok(act(c, hid, "resolve", outcome="BOOKED", note="D2 12:00 booked."))
        thread = c.get(f"/api/thread/{thread_id}").json()
        polled = c.get("/api/driver/messages", params={"driver_id": "DRV006"}).json()
        later = c.get(
            "/api/driver/messages",
            params={"driver_id": "DRV006", "after": polled["messages"][0]["id"]},
        ).json()
        tl = c.get("/api/timeline", params={"shipment_id": "SHP1006"}).json()
        ov = c.get("/api/analytics/overview").json()

    # the driver's thread: CONFIRMED on the new appointment, both coordinator messages
    assert thread["state"] == "CONFIRMED" and thread["appointment_id"] == booked["appointment_id"]
    texts = [m["text"] for m in thread["coordinator_messages"]]
    assert texts[0] == "Anita here. Booking you a slot now."
    conf = texts[1]
    assert conf == booked["message_text"]
    assert conf == casework.confirmation_text("Anita Joshi", "D2", "12:00", "11:50")
    assert replies.check(conf, must_include=("D2", "12:00", "11:50")) == []  # D5, D8
    assert replies.non_digit_times(conf) == []
    assert [m["label"] for m in polled["messages"]] == ["Coordinator (Anita Joshi)"] * 2
    assert [m["text"] for m in later["messages"]] == [conf]
    # the timeline: every action, tagged Person, with code's re-check and the booking rows
    person = [e for e in tl["events"] if e["source"] == "review" and e["tag"] == "Person"]
    assert [e["kind"] for e in person] == ["case_take", "case_message", "case_book", "case_resolve"]
    assert "Anita Joshi (CON003) took case" in person[0]["text"]
    kinds = [e["kind"] for e in tl["events"] if e["source"] == "review"]
    assert "case_recheck" in kinds and "case_confirmation" in kinds and "appointment" in kinds
    apt = [e for e in tl["events"] if e["kind"] == "appointment" and e["source"] == "review"]
    assert any("MANUAL_OVERRIDE" in e["text"] for e in apt)
    assert any("APT1006 CANCELLED" in e["text"] for e in apt)
    assert not any(e["kind"] == "handoff_taken" for e in tl["events"])
    # analytics: the human-review numbers moved
    m = ov["metrics"]
    assert m["review_resolved"]["value"] == 1 and m["review_open"]["value"] == 0
    assert m["review_pickup_min"]["value"] == 0  # taken on the same fixed clock tick
    assert ov["series"]["review_outcomes"] == [{"outcome": "BOOKED", "n": 1}]
    assert violations(settings) == []


def test_live_flow_drv015_l6_case_resolved_no_slot_today(settings):
    # DRV015 escalates PERISHABLE_URGENT in the evening; the case arrives in the queue; Anita
    # takes it 6 minutes later, messages the driver, resolves NO_SLOT_TODAY 12 minutes after that.
    clk = FixedClock(EVENING_TS)
    llm = FakeLLM(
        facts=[DriverFacts(eta_time="06:30", delay_reason="TRAFFIC", intent="REPORT_DELAY")],
        choices=[ToolChoice(action="identify_shipment"), ToolChoice(action="search_options")],
    )
    with make_client(settings, clk, llm) as c:
        r = say(
            c, "DRV015", "Evening traffic. ETA 6:30. Can the reefer unload tonight?", "m-l6-wp8-01"
        )
        assert r["state"] == "ESCALATED"
        (case,) = c.get("/api/cases").json()["cases"]
        assert case["reason_code"] == "PERISHABLE_URGENT" and case["urgency"] == "URGENT"
        hid = case["handoff_id"]
        view = c.get(f"/api/cases/{hid}").json()
        assert view["slots"]["feasible"] == [] and view["slots"]["needs_approval"] == []
        clk.advance(timedelta(minutes=6))
        ok(act(c, hid, "take"))
        ok(act(c, hid, "message", text="No reefer dock tonight. Keep the unit running; D5 06:00."))
        clk.advance(timedelta(minutes=12))
        ok(act(c, hid, "resolve", outcome="NO_SLOT_TODAY", note="Unload first thing tomorrow."))
        driver = c.get("/api/driver/messages", params={"driver_id": "DRV015"}).json()
        queue = c.get("/api/cases", params={"tab": "resolved", "reviewer": "CON003"}).json()
        tl = c.get("/api/timeline", params={"shipment_id": "SHP1015"}).json()
        ov = c.get("/api/analytics/overview").json()
    assert [m["text"] for m in driver["messages"]] == [
        "No reefer dock tonight. Keep the unit running; D5 06:00."
    ]
    (done,) = queue["cases"]
    assert done["resolution"]["outcome"] == "NO_SLOT_TODAY"
    assert done["resolution"]["minutes_to_resolve"] == 18
    assert queue["kpis"]["median_pickup_min"] == 6 and queue["kpis"]["resolved_today"] == 1
    person = [e["kind"] for e in tl["events"] if e["source"] == "review"]
    assert person == ["case_take", "case_message", "case_resolve"]
    m = ov["metrics"]
    assert m["review_pickup_min"]["value"] == 6 and m["review_resolve_min"]["value"] == 18
    assert ov["series"]["review_outcomes"] == [{"outcome": "NO_SLOT_TODAY", "n": 1}]
    assert (
        rows(settings, "SELECT 1 FROM appointments WHERE booking_source = 'MANUAL_OVERRIDE'") == []
    )
    assert violations(settings) == []


def test_other_sessions_see_the_actions_not_the_words(settings):
    with make_client(settings, llm=drv006_llm()) as c:
        say(c, "DRV006", "Stuck in traffic, reaching 11:20. Which slots?", "m-wp8-0101")
        say(c, "DRV006", "I want to talk to a person.", "m-wp8-0102")
        (case,) = c.get("/api/cases").json()["cases"]
        ok(act(c, case["handoff_id"], "take"))
        ok(act(c, case["handoff_id"], "message", text="Private words."))
        c.cookies.clear()
        c.cookies.set("sh_sid", "e" * 32)
        tl = c.get("/api/timeline", params={"shipment_id": "SHP1006"}).json()
        polled = c.get("/api/driver/messages", params={"driver_id": "DRV006"}).json()
    msg = next(e for e in tl["events"] if e["kind"] == "case_message")
    assert msg["hidden"] is True and "Private words" not in msg["text"]
    assert polled["messages"] == []  # another session's thread is not this browser's


# --------------------------------------------------------------------------- page markup


def test_pages_wire_the_actions_and_the_driver_poll(settings):
    with make_client(settings) as c:
        html = c.get("/cases").text
        js = c.get("/static/js/cases.js").text
        driver_js = c.get("/static/js/driver.js").text
        phone_js = c.get("/static/js/phone.js").text
    for el in ('id="approve"', 'id="ap-ok"', 'id="ap-note"', 'id="toast"'):
        assert el in html, el
    # every action is a POST with an Idempotency-Key kept until the server answers
    assert "'Idempotency-Key': keyFor(sig)" in js and "keys.delete(sig)" in js
    for action in ("'take'", "'release'", "'book'", "'message'", "'resolve'", "'reescalate'"):
        assert action in js, action
    assert "approved_reasons" in js and "approval_note" in js
    # the Driver app only reads coordinator messages; it still writes only through the chat
    assert "/api/driver/messages?driver_id=" in driver_js and "method: 'POST'" not in driver_js
    assert "coordinator(msgs)" in phone_js
