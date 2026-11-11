-- Issue: Two PENDING_CONFIRMATION appointments hold slots with no expiry and no answer. APT1013A's
--   confirmation request (OM002) is still QUEUED, so the warehouse was never asked; APT1014A's
--   (OM001) is SENT but neither delivered nor replied to. No operational message in the data has
--   ever been REPLIED to, and appointments have no expiry or hold-until column.
-- Why it matters: A pending request blocks the slot for everyone else for as long as it sits
--   there (the slot index counts PENDING as live). Without a TTL, an unanswered request holds
--   capacity forever and the driver is told nothing.
-- Decisions: 5, 6
-- Seed IDs: APT1013A, OM002, SLOT-JAI-018, APT1014A, OM001, SLOT-JAI-004
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: holds need an explicit TTL and a release path; a request is not a booking.
-- Basis: fact
-- Expect: APT1013A, APT1014A
WITH asof(ts) AS (SELECT '2026-08-04T10:15:00+05:30')  -- main-cluster end, derived in A01
SELECT a.appointment_id,
       a.shipment_id,
       a.slot_id,
       a.booking_source,
       a.booked_at,
       CAST(round((julianday(asof.ts) - julianday(a.booked_at)) * 1440) AS INTEGER)
           AS pending_min_at_asof,
       (SELECT group_concat(om.operational_message_id || ':' || om.delivery_status, '; ')
          FROM operational_messages om WHERE om.appointment_id = a.appointment_id) AS requests,
       (SELECT COUNT(*) FROM operational_messages om
         WHERE om.delivery_status = 'REPLIED' OR om.reply_to_message_id IS NOT NULL) AS replies_in_data
FROM appointments a
CROSS JOIN asof
WHERE a.appointment_status = 'PENDING_CONFIRMATION'
ORDER BY a.appointment_id;
