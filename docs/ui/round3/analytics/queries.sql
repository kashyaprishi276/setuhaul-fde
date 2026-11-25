-- SetuHaul customer analytics: every metric shown on the round 3 analytics mockups.
-- One block per metric, headed `-- name: <screen>.<metric>`. Run order does not matter.
-- Source of truth for the proposed read-only module (analytics.md §7). Read-only: SELECT only.
--
-- Two databases:
--   seed  = data/setuhaul_schema_and_seed.sql loaded fresh (the 4 Aug 2026 snapshot)
--   svc   = seed + src/setuhaul/migrations/001 + 002 (the service's own tables: slot_claims,
--           holds, idempotency, thread_state, handoffs). Before the service runs these hold
--           only the 15 seed back-fill claims; the rest is "live data after service runs".
-- Snapshot clock: 2026-08-04T10:15:00+05:30 (D0). Timestamps carry +05:30: compare with
-- julianday(), never as text (migrations/001 header).
-- Results recorded in query-results.txt (run by run_queries.py).

------------------------------------------------------------------ 1. EXECUTIVE OVERVIEW

-- name: exec.exceptions_reported
-- Driver exceptions reported today, duplicates excluded (EXC009 is a DUPLICATE of EXC001).
SELECT COUNT(*) AS exceptions,
       SUM(exception_status = 'DUPLICATE') AS duplicates_caught
FROM driver_exceptions;

-- name: exec.exception_status
SELECT exception_status, COUNT(*) AS n
FROM driver_exceptions
WHERE exception_status <> 'DUPLICATE'
GROUP BY exception_status ORDER BY n DESC;

-- name: exec.inbound_running_late
-- Live inbound trucks (not completed/cancelled) whose effective ETA is after the original ETA.
SELECT COUNT(*) AS live_inbound,
       SUM(julianday(le.effective_eta_ts) > julianday(s.original_eta_ts)) AS running_late,
       ROUND(AVG(CASE WHEN julianday(le.effective_eta_ts) > julianday(s.original_eta_ts)
                 THEN (julianday(le.effective_eta_ts) - julianday(s.original_eta_ts)) * 1440 END), 0)
         AS avg_slip_min_of_late
FROM shipments s JOIN v_latest_eta le USING (shipment_id)
WHERE s.current_status NOT IN ('COMPLETED','CANCELLED');

-- name: exec.yard_without_usable_booking
-- Trucks inside the gate, not docked, whose booked slot already started before they could dock
-- (same rule as evaluation/metrics.py yard_waiting; 10-min gate-to-dock, 30-min grace).
SELECT c.shipment_id, substr(c.gate_in_ts,12,5) AS gate_in, substr(sl.slot_start_ts,12,5) AS booked,
       CAST(ROUND((julianday('2026-08-04T10:15:00+05:30') - julianday(c.gate_in_ts)) * 1440) AS INT)
         AS waited_so_far_min,
       c.queue_state
FROM facility_checkins c
LEFT JOIN appointments a ON a.shipment_id = c.shipment_id AND a.is_current = 1
     AND a.appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS')
LEFT JOIN appointment_slots sl ON sl.slot_id = a.slot_id
WHERE c.gate_in_ts IS NOT NULL AND c.dock_in_ts IS NULL
ORDER BY c.shipment_id;

-- name: exec.double_bookings  [svc]
-- Slots with two ACTIVE claims. Must be 0 (ux_active_claim_per_slot makes it impossible).
SELECT COUNT(*) AS slots_with_two_active_claims
FROM (SELECT slot_id FROM slot_claims WHERE claim_status = 'ACTIVE'
      GROUP BY slot_id HAVING COUNT(*) > 1);

-- name: exec.handled_by_service  [svc, live data after service runs]
-- Share of service threads that reached a usable outcome without a person
-- (OUTCOME_STATES minus ESCALATED; evaluation/metrics.py conversations()).
SELECT COUNT(*) AS threads,
       SUM(state IN ('CONFIRMED','OPTIONS_SHOWN','CLOSED')) AS resolved_without_person,
       SUM(state = 'ESCALATED') AS escalated
FROM thread_state;

------------------------------------------------------------------ 2. DOCK UTILISATION & CAPACITY

-- name: dock.rest_of_day_utilisation  [svc]
-- Jaipur, 10:15 to 22:00: usable slots (OPEN, no blocking outage, not started) and how many
-- carry an ACTIVE booking claim. Same SQL as evaluation/metrics.py slot_utilisation().
SELECT COUNT(*) AS usable_slots, SUM(booked) AS booked,
       ROUND(1.0 * SUM(booked) / COUNT(*), 4) AS utilisation
FROM (
  SELECT sl.slot_id,
         EXISTS (SELECT 1 FROM slot_claims c WHERE c.slot_id = sl.slot_id
                   AND c.claim_status = 'ACTIVE' AND c.claim_kind = 'BOOKING') AS booked,
         EXISTS (SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
                   AND e.event_type IN ('BREAKDOWN','MAINTENANCE','MANUAL_BLOCK')
                   AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
                   AND (e.event_end_ts IS NULL OR julianday(e.event_end_ts) > julianday(sl.slot_start_ts))
                ) AS outage
  FROM appointment_slots sl
  WHERE sl.facility_id = 'FAC-JAI-01' AND sl.slot_status = 'OPEN'
    AND julianday(sl.slot_start_ts) >= julianday('2026-08-04T10:15:00+05:30')
    AND julianday(sl.slot_start_ts) <  julianday('2026-08-04T22:00:00+05:30')
) WHERE outage = 0;

-- name: dock.per_dock_day  [svc]
-- Whole-day slot picture per dock: total, booked (ACTIVE booking claim), blocked/outage, free.
SELECT d.facility_id, d.dock_code, d.dock_type,
       COUNT(*) AS slots,
       SUM(EXISTS (SELECT 1 FROM slot_claims c WHERE c.slot_id = sl.slot_id
                     AND c.claim_status = 'ACTIVE' AND c.claim_kind = 'BOOKING')) AS booked,
       SUM(sl.slot_status <> 'OPEN' OR EXISTS (
             SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
               AND e.event_type IN ('BREAKDOWN','MAINTENANCE','MANUAL_BLOCK')
               AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
               AND (e.event_end_ts IS NULL OR julianday(e.event_end_ts) > julianday(sl.slot_start_ts))
           )) AS blocked
FROM appointment_slots sl JOIN docks d ON d.dock_id = sl.dock_id
GROUP BY d.dock_id ORDER BY d.facility_id DESC, d.dock_code;

-- name: dock.slot_grid  [svc]
-- Jaipur dock x hour grid for the strip chart: B = booked, X = blocked/outage, . = free.
SELECT d.dock_code, substr(sl.slot_start_ts,12,5) AS start,
       CASE
         WHEN sl.slot_status <> 'OPEN' OR EXISTS (
               SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
                 AND e.event_type IN ('BREAKDOWN','MAINTENANCE','MANUAL_BLOCK')
                 AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
                 AND (e.event_end_ts IS NULL OR julianday(e.event_end_ts) > julianday(sl.slot_start_ts)))
           THEN 'X'
         WHEN EXISTS (SELECT 1 FROM slot_claims c WHERE c.slot_id = sl.slot_id
                        AND c.claim_status = 'ACTIVE' AND c.claim_kind = 'BOOKING') THEN 'B'
         ELSE '.' END AS cell
FROM appointment_slots sl JOIN docks d ON d.dock_id = sl.dock_id
WHERE sl.facility_id = 'FAC-JAI-01'
ORDER BY d.dock_code, sl.slot_start_ts;

-- name: dock.outage_hours
-- Dock hours lost to events today, by dock and type (DEVT001-003).
SELECT d.dock_code, e.event_type,
       ROUND((julianday(e.event_end_ts) - julianday(e.event_start_ts)) * 24, 2) AS hours, e.reason
FROM dock_status_events e JOIN docks d USING (dock_id)
ORDER BY hours DESC;

-- name: dock.turn_time
-- Gate-in to gate-out and dock-in to unload-end for completed visits (only SHP1001 so far).
SELECT shipment_id,
       ROUND((julianday(gate_out_ts) - julianday(gate_in_ts)) * 1440) AS gate_to_gate_min,
       ROUND((julianday(dock_in_ts) - julianday(gate_in_ts)) * 1440) AS yard_wait_min,
       ROUND((julianday(unload_end_ts) - julianday(unload_start_ts)) * 1440) AS unload_min
FROM facility_checkins WHERE gate_out_ts IS NOT NULL;

------------------------------------------------------------------ 3. EXCEPTIONS & DELAY REASONS

-- name: exc.by_type
SELECT exception_type, COUNT(*) AS n, ROUND(AVG(reported_delay_min)) AS avg_delay_min
FROM driver_exceptions WHERE exception_status <> 'DUPLICATE'
GROUP BY exception_type ORDER BY n DESC;

-- name: exc.delay_reason_codes
-- Latest driver-declared reason per shipment (v_latest_eta), live delayed trucks only.
SELECT COALESCE(le.delay_reason_code, 'NOT GIVEN') AS reason, COUNT(*) AS trucks
FROM v_latest_eta le JOIN shipments s USING (shipment_id)
WHERE le.eta_source = 'DRIVER_DECLARED'
  AND julianday(le.effective_eta_ts) > julianday(s.original_eta_ts)
GROUP BY reason ORDER BY trucks DESC;

-- name: exc.slip_per_truck
-- Minutes between original ETA and effective ETA, live trucks that slipped.
SELECT s.shipment_id, s.priority_code, s.required_dock_type,
       CAST(ROUND((julianday(le.effective_eta_ts) - julianday(s.original_eta_ts)) * 1440) AS INT) AS slip_min
FROM shipments s JOIN v_latest_eta le USING (shipment_id)
WHERE s.current_status NOT IN ('COMPLETED','CANCELLED')
  AND julianday(le.effective_eta_ts) > julianday(s.original_eta_ts)
ORDER BY slip_min DESC;

-- name: exc.severity
SELECT severity_code, COUNT(*) AS n FROM driver_exceptions
WHERE exception_status <> 'DUPLICATE' GROUP BY severity_code
ORDER BY CASE severity_code WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 3 ELSE 4 END;

-- name: exc.eta_confidence
SELECT eta_confidence, COUNT(*) AS trucks FROM v_latest_eta
WHERE eta_source = 'DRIVER_DECLARED' GROUP BY eta_confidence;

------------------------------------------------------------------ 4. CONVERSATION PERFORMANCE

-- name: conv.seed_threads_by_status
-- Pre-service picture: how the 12 seed threads stood before our service ran.
SELECT thread_status, COUNT(*) AS n FROM chat_threads GROUP BY thread_status ORDER BY n DESC;

-- name: conv.seed_needs_human_review
SELECT SUM(requires_human_review) AS flagged, SUM(is_duplicate) AS duplicates,
       SUM(sender_type = 'DRIVER') AS driver_msgs
FROM chat_messages;

-- name: conv.turns_and_clarifications  [svc, live data after service runs]
SELECT COUNT(*) AS threads,
       ROUND(AVG(turn_count), 1) AS avg_turns,
       MAX(clarification_count) AS max_clarifications
FROM thread_state;

-- name: conv.language_mix  [svc, live data after service runs]
SELECT language, COUNT(*) AS threads FROM thread_state GROUP BY language;

-- name: conv.input_mode  [svc, live data after service runs]
-- Voice vs text: the per-turn trace stored in idempotency.result_json (D18 input_mode).
SELECT json_extract(result_json, '$.trace.input_mode') AS input_mode, COUNT(*) AS turns
FROM idempotency WHERE scope = 'INBOUND_MESSAGE' GROUP BY input_mode;

-- name: conv.reply_check  [svc, live data after service runs]
SELECT json_extract(result_json, '$.trace.reply_check.result') AS reply_check, COUNT(*) AS turns
FROM idempotency WHERE scope = 'INBOUND_MESSAGE' GROUP BY reply_check;

------------------------------------------------------------------ 5. ESCALATIONS & HAND-OFFS

-- name: esc.by_reason  [svc, live data after service runs]
SELECT reason_code, urgency, delivery_status, COUNT(*) AS n
FROM handoffs GROUP BY reason_code, urgency, delivery_status ORDER BY n DESC;

-- name: esc.time_to_pickup  [svc, live data after service runs]
SELECT handoff_id, reason_code,
       ROUND((julianday(taken_at) - julianday(created_at)) * 1440) AS minutes_to_pickup
FROM handoffs WHERE taken_at IS NOT NULL;

-- name: esc.seed_ops_messages
-- Pre-service hand-offs by email/SMS: one in five FAILED (OM004, the SHP1015 reefer case).
SELECT channel, delivery_status, COUNT(*) AS n FROM operational_messages
GROUP BY channel, delivery_status ORDER BY channel, delivery_status;

-- name: esc.contact_reachability
-- Who a hand-off can reach: active contacts with an email and/or phone (A22, A30).
SELECT facility_id, contact_role, active_flag,
       (email IS NOT NULL AND email <> '') AS has_email,
       (phone IS NOT NULL AND phone <> '') AS has_phone
FROM facility_contacts ORDER BY facility_id, contact_id;

------------------------------------------------------------------ 6. INTEGRITY & AUDIT

-- name: audit.invariants  [svc]
-- The six allocation invariants (evaluation/metrics.py allocation_integrity). All must be 0.
SELECT
 (SELECT COUNT(*) FROM (SELECT slot_id FROM slot_claims WHERE claim_status='ACTIVE' GROUP BY slot_id HAVING COUNT(*)>1)) AS two_claims_one_slot,
 (SELECT COUNT(*) FROM (SELECT slot_id FROM appointments WHERE appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS') GROUP BY slot_id HAVING COUNT(*)>1)) AS two_live_appts_one_slot,
 (SELECT COUNT(*) FROM (SELECT shipment_id FROM appointments WHERE is_current=1 AND appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS') GROUP BY shipment_id HAVING COUNT(*)>1)) AS two_current_appts_one_shipment,
 (SELECT COUNT(*) FROM slot_claims c LEFT JOIN appointments a USING (appointment_id) WHERE c.claim_status='ACTIVE' AND c.claim_kind='BOOKING' AND (a.appointment_id IS NULL OR a.appointment_status NOT IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS'))) AS orphan_booking_claims,
 (SELECT COUNT(*) FROM appointments a WHERE a.appointment_status IN ('PENDING_CONFIRMATION','CONFIRMED','IN_PROGRESS') AND NOT EXISTS (SELECT 1 FROM slot_claims c WHERE c.appointment_id=a.appointment_id AND c.claim_status='ACTIVE' AND c.slot_id=a.slot_id)) AS unclaimed_live_appts,
 (SELECT COUNT(*) FROM (SELECT shipment_id FROM holds WHERE hold_status='ACTIVE' GROUP BY shipment_id HAVING COUNT(*)>1)) AS two_active_holds;

-- name: audit.claims  [svc]
SELECT claim_kind, claim_status, COUNT(*) AS n, SUM(seq > 0) AS overrun_claims
FROM slot_claims GROUP BY claim_kind, claim_status;

-- name: audit.idempotent_replays  [svc, live data after service runs]
-- Inbound messages whose fingerprint was seen before (A20 resend under a new id).
SELECT scope, COUNT(*) AS keys, COUNT(DISTINCT fingerprint) AS distinct_fingerprints
FROM idempotency GROUP BY scope;

-- name: audit.hold_outcomes  [svc, live data after service runs]
SELECT hold_status, COUNT(*) AS n FROM holds GROUP BY hold_status;

-- name: audit.seed_rule_breaks
-- Pre-service chat bookings that break a rule (the "previous assistant" in the brief).
-- APT1014A: SHP1014 is 75 min on a 60-min D1 11:00 slot whose next slot (D1 12:00, APT1017) is
-- taken; metrics.json also flags it OVERWEIGHT. APT1013A breaks only after D2 changes in L5.
SELECT a.appointment_id, a.shipment_id, d.dock_code, substr(sl.slot_start_ts,12,5) AS start,
       s.expected_unload_min,
       CAST(ROUND((julianday(sl.slot_end_ts) - julianday(sl.slot_start_ts)) * 1440) AS INT) AS slot_min,
       a.appointment_status
FROM appointments a JOIN appointment_slots sl USING (slot_id) JOIN docks d ON d.dock_id = sl.dock_id
JOIN shipments s ON s.shipment_id = a.shipment_id
WHERE a.booking_source = 'DRIVER_CHAT';

------------------------------------------------------------------ 7. CARRIER & DRIVER RELIABILITY

-- name: carrier.scorecard
-- Per carrier: shipments today, live late (effective ETA after original + facility grace),
-- average slip of late ones, exceptions raised, cancellations, no-shows.
SELECT c.carrier_name,
       COUNT(*) AS shipments,
       SUM(s.current_status NOT IN ('COMPLETED','CANCELLED')
           AND ROUND((julianday(le.effective_eta_ts) - julianday(s.original_eta_ts)) * 1440) > f.checkin_grace_min) AS late_beyond_grace,
       -- ROUND matters: julianday arithmetic makes SHP1017's 30-min slip 30.0000x, wrongly "late".
       CAST(ROUND(AVG(CASE WHEN julianday(le.effective_eta_ts) > julianday(s.original_eta_ts)
            THEN (julianday(le.effective_eta_ts) - julianday(s.original_eta_ts)) * 1440 END)) AS INT) AS avg_slip_min,
       (SELECT COUNT(*) FROM driver_exceptions x JOIN shipments s2 USING (shipment_id)
         WHERE s2.carrier_id = c.carrier_id AND x.exception_status <> 'DUPLICATE') AS exceptions,
       SUM(s.current_status = 'CANCELLED') AS cancelled,
       (SELECT COUNT(*) FROM appointments a JOIN shipments s3 USING (shipment_id)
         WHERE s3.carrier_id = c.carrier_id AND a.appointment_status = 'NO_SHOW') AS no_shows
FROM shipments s JOIN carriers c USING (carrier_id)
JOIN v_latest_eta le USING (shipment_id)
JOIN facilities f ON f.facility_id = s.destination_facility_id
GROUP BY c.carrier_id ORDER BY late_beyond_grace DESC, c.carrier_name;

-- name: carrier.arrival_state
SELECT arrival_state, COUNT(*) AS n FROM facility_checkins GROUP BY arrival_state;

-- name: carrier.eta_honesty
-- Drivers whose declared ETA confidence is LOW (vague text: "late by one hour").
SELECT s.shipment_id, s.driver_id, c.carrier_name, le.eta_confidence, le.delay_reason_code
FROM v_latest_eta le JOIN shipments s USING (shipment_id) JOIN carriers c USING (carrier_id)
WHERE le.eta_confidence = 'LOW';
