-- Issue: Status fields that contradict the rest of the data:
--   EXC008 is WAITING_CONFIRMATION, but SHP1004 has no pending appointment to confirm;
--   THR008 is WAITING_FOR_WAREHOUSE, but no message to the warehouse exists for SHP1004;
--   THR001 is OPEN although its last message is the agent asking the driver a question (THR002
--   and THR003 in the same position are WAITING_FOR_DRIVER);
--   CHK1003 is still WAITING_EARLY after its 09:00 slot has started and ended.
-- Why it matters: SHP1004's driver is in the yard waiting on a request nobody sent. Status fields
--   are what a human coordinator reads first; when they lie, nobody acts.
-- Decisions: 6
-- Seed IDs: EXC008, THR008, SHP1004, THR001, MSG002, CHK1003, SHP1003, APT1003
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: derive waiting states from the underlying records instead of trusting the field.
-- Basis: interpretation
-- Basis note: status meanings are inferred from their names and sibling rows; CHK1003 is judged
--   at 10:15 (A01).
-- Expect: CHK1003, EXC008, THR001, THR008
WITH asof(ts) AS (SELECT '2026-08-04T10:15:00+05:30'),  -- main-cluster end, derived in A01
last_message AS (
    SELECT thread_id, sender_type, parsed_intent, chat_message_id,
           ROW_NUMBER() OVER (PARTITION BY thread_id
                              ORDER BY julianday(message_ts) DESC, chat_message_id DESC) AS rn
    FROM chat_messages
)
SELECT x.exception_id AS record,
       'exception WAITING_CONFIRMATION with no pending appointment' AS contradiction,
       x.shipment_id AS detail
FROM driver_exceptions x
WHERE x.exception_status = 'WAITING_CONFIRMATION'
  AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.shipment_id = x.shipment_id
                     AND a.appointment_status = 'PENDING_CONFIRMATION')
UNION ALL
SELECT t.thread_id,
       'thread WAITING_FOR_WAREHOUSE with no message to the warehouse',
       t.shipment_id
FROM chat_threads t
WHERE t.thread_status = 'WAITING_FOR_WAREHOUSE'
  AND NOT EXISTS (SELECT 1 FROM operational_messages om WHERE om.shipment_id = t.shipment_id)
UNION ALL
SELECT t.thread_id,
       'thread OPEN while the agent waits on the driver',
       lm.chat_message_id || ' ' || lm.parsed_intent
FROM chat_threads t
JOIN last_message lm ON lm.thread_id = t.thread_id AND lm.rn = 1
WHERE t.thread_status = 'OPEN' AND lm.sender_type = 'AGENT' AND lm.parsed_intent LIKE 'ASK_%'
UNION ALL
SELECT fc.checkin_id,
       'queue state WAITING_EARLY after the booked slot started',
       a.appointment_id || ' ' || substr(sl.slot_start_ts, 12, 5) || '-'
           || substr(sl.slot_end_ts, 12, 5)
FROM facility_checkins fc
CROSS JOIN asof
JOIN appointments a ON a.shipment_id = fc.shipment_id
     AND a.appointment_status IN ('CONFIRMED', 'PENDING_CONFIRMATION')
JOIN appointment_slots sl ON sl.slot_id = a.slot_id
WHERE fc.queue_state = 'WAITING_EARLY'
  AND julianday(sl.slot_start_ts) <= julianday(asof.ts)
ORDER BY record;
