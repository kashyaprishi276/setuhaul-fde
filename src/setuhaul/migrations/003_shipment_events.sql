-- 003_shipment_events (decision register D25): the audit record of a shipment planned on the
-- portal (POST /api/shipments). One row per shipment created here, written in the same
-- BEGIN IMMEDIATE transaction as the shipments row, so a shipment never exists without its record.
-- idempotency_key is the request's Idempotency-Key header: a retry with the same key finds this
-- row and returns the same shipment (never a second row). request_hash is the SHA-256 of the
-- submitted body, so the same key with a different body is refused (409) instead of guessed.
-- payload_json holds the submitted fields (it embeds times), so the table is a run-time table
-- for demo_time: empty on a fresh copy, never shifted. Reset demo rebuilds the copy from the seed,
-- so created shipments and their records disappear.
CREATE TABLE shipment_events (
    event_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments(shipment_id),
    event_type TEXT NOT NULL CHECK (event_type IN ('CREATED')),
    actor TEXT NOT NULL,
    source TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    request_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX ix_shipment_events_shipment ON shipment_events(shipment_id, created_at);
