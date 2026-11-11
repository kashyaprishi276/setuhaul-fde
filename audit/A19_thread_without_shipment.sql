-- Issue: THR010 (DRV004, "I will be late by 45 minutes") is linked to no shipment, and so is its
--   exception EXC010. The driver's own records contradict the message: DRV004 has already gated in
--   for SHP1004 (09:25, before the 09:31 message), so "late" can only mean SHP1020 (planned to
--   leave Kota at 13:30), or the message is stale.
-- Why it matters: Nothing can be checked or booked until the shipment is known. The backend holds
--   facts (who is in the yard) that narrow the question; the driver should not be asked for them.
-- Decisions: 1, 2
-- Seed IDs: THR010, MSG016, EXC010, DRV004, SHP1004, SHP1020, CHK1004
-- Severity: blocks booking
-- Impact: handle in code
-- Impact reason: resolve the shipment from backend facts first, then ask only what remains open.
-- Basis: fact
-- Expect: THR010
SELECT t.thread_id,
       t.driver_id,
       t.thread_status,
       (SELECT group_concat(m.chat_message_id || ' "' || m.message_text || '"', '; ')
          FROM chat_messages m WHERE m.thread_id = t.thread_id AND m.sender_type = 'DRIVER')
           AS driver_said,
       (SELECT group_concat(x.exception_id || ':' || x.exception_status, '; ')
          FROM driver_exceptions x WHERE x.thread_id = t.thread_id) AS exceptions,
       (SELECT group_concat(s.shipment_id || ' ' || s.current_status
                            || COALESCE(' gate-in ' || substr(fc.gate_in_ts, 12, 5), ''), '; ')
          FROM shipments s LEFT JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id
         WHERE s.driver_id = t.driver_id
           AND s.current_status NOT IN ('COMPLETED', 'CANCELLED')) AS driver_live_shipments
FROM chat_threads t
WHERE t.shipment_id IS NULL
ORDER BY t.thread_id;
