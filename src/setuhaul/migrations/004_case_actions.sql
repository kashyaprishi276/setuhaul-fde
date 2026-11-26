-- 004_case_actions (decision register D26): human review of hand-offs on the /cases page.
-- 001's handoffs row stays the case itself: taken_by / taken_at say who has it now (a guarded
-- UPDATE ... WHERE taken_by IS NULL, so two reviewers can never both take it) and urgency may be
-- raised to URGENT by a re-escalation. This migration adds the audit trail and the outcome.
--
-- case_actions: one row per accepted reviewer action (take, release, book, message, resolve,
-- re-escalate), written in the same BEGIN IMMEDIATE transaction as the change it records.
-- idempotency_key is the request's Idempotency-Key header: a retry with the same key and the same
-- body (request_hash, SHA-256) returns result_json again and writes nothing; the same key with a
-- different body is refused. actor is the reviewer id (a facility_contacts contact_id, or DESK
-- for the demo desk). payload_json / result_json embed times, so this is a run-time table for
-- demo_time: empty on a fresh copy, never shifted. Reset demo rebuilds the copy and clears it.
CREATE TABLE case_actions (
    action_id TEXT PRIMARY KEY,
    handoff_id TEXT NOT NULL REFERENCES handoffs(handoff_id),
    actor TEXT NOT NULL,
    action TEXT NOT NULL
        CHECK (action IN ('TAKE','RELEASE','BOOK','MESSAGE','RESOLVE','REESCALATE')),
    payload_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    idempotency_key TEXT NOT NULL UNIQUE,
    request_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX ix_case_actions_handoff ON case_actions(handoff_id, created_at);

-- case_resolutions: at most one per hand-off (the primary key is the guard: a case is resolved
-- once). A resolved case can no longer be booked, messaged as the case, released or re-escalated.
CREATE TABLE case_resolutions (
    handoff_id TEXT PRIMARY KEY REFERENCES handoffs(handoff_id),
    outcome TEXT NOT NULL
        CHECK (outcome IN ('BOOKED','DRIVER_WILL_CALL','NO_SLOT_TODAY','CANCELLED_LOAD','OTHER')),
    note TEXT NOT NULL DEFAULT '',
    resolved_by TEXT NOT NULL,
    resolved_at TEXT NOT NULL,
    action_id TEXT NOT NULL UNIQUE REFERENCES case_actions(action_id)
);

-- holds.approved_reasons: the approval reasons a person on /cases approved when this hold was
-- taken (comma-separated contracts.Reason values, e.g. STARTS_AFTER_LAST_START). NULL for every
-- hold the driver flow takes, which keeps the FEASIBLE-only rule. capacity.confirm_hold needs the
-- same approval again and re-checks it against fresh rows at commit.
ALTER TABLE holds ADD COLUMN approved_reasons TEXT;
