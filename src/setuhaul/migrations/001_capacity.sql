-- 001_capacity: the service's own tables, applied to the working copy only (never the seed).
-- State model: docs/state-model.md. Timestamps are ISO-8601 with the +05:30 offset, like the
-- seed; compare them with julianday(), never as text.

-- One row per slot that a hold or booking covers (STATUS.md I5). The partial unique index is the
-- integrity guarantee: at most one ACTIVE claim per slot, whoever writes it.
CREATE TABLE slot_claims (
    claim_id TEXT PRIMARY KEY,
    slot_id TEXT NOT NULL REFERENCES appointment_slots(slot_id),
    shipment_id TEXT NOT NULL REFERENCES shipments(shipment_id),
    claim_kind TEXT NOT NULL CHECK (claim_kind IN ('HOLD','BOOKING')),
    claim_status TEXT NOT NULL
        CHECK (claim_status IN ('ACTIVE','RELEASED','EXPIRED','CANCELLED','ENDED')),
    hold_id TEXT REFERENCES holds(hold_id),
    appointment_id TEXT REFERENCES appointments(appointment_id),
    seq INTEGER NOT NULL DEFAULT 0 CHECK (seq >= 0),  -- 0 = first slot, 1+ = overrun slots
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (claim_kind <> 'HOLD' OR hold_id IS NOT NULL),
    CHECK (claim_kind <> 'BOOKING' OR appointment_id IS NOT NULL)
);
CREATE UNIQUE INDEX ux_active_claim_per_slot ON slot_claims(slot_id) WHERE claim_status = 'ACTIVE';
CREATE INDEX ix_claims_hold ON slot_claims(hold_id);
CREATE INDEX ix_claims_appointment ON slot_claims(appointment_id);

-- A hold reserves one option (one or more consecutive slots on one dock) for a short TTL while
-- the driver decides. Showing an option is NOT a hold; a hold is NOT a booking.
CREATE TABLE holds (
    hold_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments(shipment_id),
    thread_id TEXT REFERENCES chat_threads(thread_id),
    dock_id TEXT NOT NULL REFERENCES docks(dock_id),
    first_slot_id TEXT NOT NULL REFERENCES appointment_slots(slot_id),
    unload_start_ts TEXT NOT NULL,
    unload_end_ts TEXT NOT NULL,
    hold_status TEXT NOT NULL
        CHECK (hold_status IN ('ACTIVE','CONFIRMED','RELEASED','EXPIRED')),
    expires_at TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
-- A shipment holds at most one option at a time.
CREATE UNIQUE INDEX ux_active_hold_per_shipment ON holds(shipment_id) WHERE hold_status = 'ACTIVE';

-- Idempotency for inbound messages and tool calls. A replayed key returns the stored result.
-- fingerprint catches A20: the same driver text resent under a new message id.
CREATE TABLE idempotency (
    idem_key TEXT PRIMARY KEY,
    scope TEXT NOT NULL CHECK (scope IN ('INBOUND_MESSAGE','TOOL_CALL')),
    fingerprint TEXT,
    result_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX ix_idempotency_fingerprint ON idempotency(scope, fingerprint, created_at);

-- Conversation state per thread (code-owned state machine, docs/state-model.md §3).
CREATE TABLE thread_state (
    thread_id TEXT PRIMARY KEY REFERENCES chat_threads(thread_id),
    state TEXT NOT NULL
        CHECK (state IN ('NEW','IDENTIFIED','OPTIONS_SHOWN','HELD','CONFIRMED','ESCALATED','CLOSED')),
    shipment_id TEXT REFERENCES shipments(shipment_id),
    hold_id TEXT REFERENCES holds(hold_id),
    facts_json TEXT NOT NULL DEFAULT '{}',
    options_json TEXT NOT NULL DEFAULT '[]',
    language TEXT NOT NULL DEFAULT 'en',
    clarification_count INTEGER NOT NULL DEFAULT 0,
    turn_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

-- Escalation hand-off records (decision 10). delivery_status is never assumed: a recipient
-- must exist and be reachable (A22, A30), otherwise the case goes to the ops queue, flagged.
CREATE TABLE handoffs (
    handoff_id TEXT PRIMARY KEY,
    thread_id TEXT REFERENCES chat_threads(thread_id),
    shipment_id TEXT REFERENCES shipments(shipment_id),
    facility_id TEXT REFERENCES facilities(facility_id),
    reason_code TEXT NOT NULL,
    urgency TEXT NOT NULL CHECK (urgency IN ('NORMAL','URGENT')),
    recipient_contact_id TEXT REFERENCES facility_contacts(contact_id),
    delivery_status TEXT NOT NULL CHECK (delivery_status IN ('DELIVERED','OPS_QUEUE')),
    record_json TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    taken_by TEXT,
    taken_at TEXT
);

-- Backfill: every live seed appointment claims its booked slot, so one index guards seed
-- bookings and ours alike. Only the booked slot: seed bookings whose unload overruns the slot
-- (A13, e.g. SHP1014 on D1 12:00 while SHP1017 holds D1 13:00) are a data issue for the planner,
-- reported by feasibility, not silently claimed here.
INSERT INTO slot_claims (claim_id, slot_id, shipment_id, claim_kind, claim_status,
                         appointment_id, seq, created_at, updated_at)
SELECT 'CLM-SEED-' || a.appointment_id, a.slot_id, a.shipment_id, 'BOOKING', 'ACTIVE',
       a.appointment_id, 0, a.booked_at, a.updated_at
FROM appointments a
WHERE a.appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS');
