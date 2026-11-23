"""Brief measures computed from the DB. Baseline = the untouched seed at 10:15 (D0)."""

import json

import pytest

from setuhaul.clock import SNAPSHOT_TS
from setuhaul.config import Settings
from setuhaul.db import transaction
from setuhaul.evaluation import metrics

pytestmark = pytest.mark.integration


def test_seed_has_no_allocation_conflicts_today(working_db):
    # A26's double booking is history (one of the two was cancelled); today's state is clean.
    assert set(metrics.allocation_integrity(working_db).values()) == {0}


def test_integrity_catches_a_claim_without_appointment(working_db):
    with transaction(working_db):
        working_db.execute(
            "UPDATE appointments SET appointment_status = 'CANCELLED' "
            "WHERE appointment_id = 'APT1009'"
        )
    broken = metrics.allocation_integrity(working_db)["booking_claims_without_live_appointment"]
    assert broken == 2  # D4 11:00 and its 12:00 overrun claim


def test_baseline_yard_trucks_have_no_usable_booking(working_db):
    # A27: SHP1003, SHP1004 and SHP1005 are inside the gate at 10:15, all booked at 09:00.
    w = metrics.yard_waiting(working_db, SNAPSHOT_TS, gate_to_dock_min=10)
    assert [t["shipment_id"] for t in w["per_truck"]] == ["SHP1003", "SHP1004", "SHP1005"]
    assert w["without_usable_booking"] == 3
    assert [t["waited_so_far_min"] for t in w["per_truck"]] == [115, 50, 70]


def test_baseline_utilisation(working_db):
    until = SNAPSHOT_TS.replace(hour=22, minute=0)
    u = metrics.slot_utilisation(working_db, "FAC-JAI-01", SNAPSHOT_TS, until)
    assert (u["usable_slots"], u["booked"]) == (56, 9)  # incl. SHP1009's overrun (002)


def test_escalation_quality_flags_bad_records(working_db):
    rows = [
        # SHP1015 is a reefer load (L6): must be URGENT. Vacant GGN night post is unreachable.
        ("H1", "SHP1015", "FAC-JAI-01", "NORMAL", "OPS_QUEUE", None, {"summary": "x"}),
        (
            "H2",
            "SHP1015",
            "FAC-JAI-01",
            "URGENT",
            "OPS_QUEUE",
            None,
            {"summary": "s", "facts": {"eta": "18:30"}, "recommended_action": "a", "reason": "r"},
        ),
        (
            "H3",
            "SHP1006",
            "FAC-GGN-01",
            "NORMAL",
            "DELIVERED",
            "CON005",
            {"summary": "s", "facts": {"a": 1}, "recommended_action": "a", "reason": "r"},
        ),
    ]
    with transaction(working_db):
        for hid, shp, fac, urg, status, contact, rec in rows:
            working_db.execute(
                "INSERT INTO handoffs (handoff_id, shipment_id, facility_id, reason_code, urgency, "
                "recipient_contact_id, delivery_status, record_json, idempotency_key, created_at) "
                "VALUES (?, ?, ?, 'NO_FEASIBLE_SLOT', ?, ?, ?, ?, ?, '2026-08-04T16:30:00+05:30')",
                (hid, shp, fac, urg, contact, status, json.dumps(rec), f"k-{hid}"),
            )
    q = metrics.escalation_quality(working_db)
    assert q["handoffs"] == 3 and q["handled_correctly"] == 1
    problems = {(p["handoff_id"], p["problem"]) for p in q["problems"]}
    assert ("H1", "perishable not URGENT") in problems
    assert ("H3", "unreachable recipient") in problems


def test_conversation_measures(working_db):
    with transaction(working_db):
        for tid, state, clar, n_driver in (
            ("T-A", "CONFIRMED", 0, 3),
            ("T-B", "ESCALATED", 2, 4),
            ("T-C", "IDENTIFIED", 1, 1),
        ):
            working_db.execute(
                "INSERT INTO chat_threads (thread_id, driver_id, opened_at, thread_status, "
                "thread_intent) VALUES (?, 'DRV006', '2026-08-04T10:15:00+05:30', 'OPEN', "
                "'REPORT_DELAY')",
                (tid,),
            )
            working_db.execute(
                "INSERT INTO thread_state (thread_id, state, clarification_count, updated_at) "
                "VALUES (?, ?, ?, 'x')",
                (tid, state, clar),
            )
            for i in range(n_driver):
                for sender, minute in (("DRIVER", 15 + 2 * i), ("AGENT", 16 + 2 * i)):
                    working_db.execute(
                        "INSERT INTO chat_messages (chat_message_id, thread_id, sender_type, "
                        "message_text, message_ts) VALUES (?, ?, ?, 'x', ?)",
                        (
                            f"{tid}-{sender}-{i}",
                            tid,
                            sender,
                            f"2026-08-04T10:{minute:02d}:00+05:30",
                        ),
                    )
    c = metrics.conversations(working_db)
    assert c["threads"] == 3 and c["usable_outcomes"] == 2
    assert c["median_driver_turns_to_outcome"] == 3.5
    assert c["resolved_without_takeover"] == 1 and c["escalated"] == 1
    assert c["max_clarifications"] == 2
    assert {t["thread_id"]: t["minutes_to_last_reply"] for t in c["per_thread"]}["T-A"] == 5


def test_report_has_every_measure(working_db):
    r = metrics.report(working_db, SNAPSHOT_TS, Settings.from_env({}))
    assert set(r) == {
        "as_of",
        "allocation_integrity",
        "escalations",
        "conversations",
        "yard_waiting",
        "slot_utilisation",
        "booking_rule_breaks",
        "previous_assistant_rule_breaks",
        "priority_violations",
    }
    assert r["booking_rule_breaks"]["chat_bookings"] == 0  # the service hasn't booked yet


def test_previous_assistant_proposals_break_rules(working_db):
    # The seed's two DRIVER_CHAT proposals (APT1013, APT1014A). A15: APT1014A puts the 21 t
    # SHP1014 on D1, rated below that, and its 75-min unload overruns into SHP1017's 12:00 (A13).
    r = metrics.booking_rule_breaks(working_db, Settings.from_env({}), seed=True)
    assert r["chat_bookings"] == 2 and r["rule_breaks"] == 1
    (only,) = r["details"]
    assert only["appointment_id"] == "APT1014A"
    assert {"OVERWEIGHT", "NEXT_SLOT_UNAVAILABLE"} <= set(only["reasons"])
