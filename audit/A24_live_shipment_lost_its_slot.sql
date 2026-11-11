-- Issue: Shipments still on their way have appointments, but none of them is live. SHP1012 and
--   SHP1016 had theirs cancelled because the ETA moved past the slot and were never rebooked;
--   SHP1018's was marked NO_SHOW (at 12:35, after the as-of time, A01) while it is still ASSIGNED.
-- Why it matters: These drivers are heading to a facility with no dock time. The driver may still
--   believe the old slot stands; the planner sees no booking to act on.
-- Decisions: 6, 9
-- Seed IDs: SHP1012, APT1012A, SHP1016, APT1016A, SHP1018, APT1018
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: cancelling a slot for a shipment that is still coming must start a rebooking or
--   an escalation, never end silently.
-- Basis: fact
-- Expect: SHP1012, SHP1016, SHP1018
SELECT s.shipment_id,
       s.current_status,
       s.latest_eta_ts,
       group_concat(a.appointment_id || ':' || a.appointment_status
                    || COALESCE(' (' || a.cancellation_reason || ')', ''), '; ') AS appointments
FROM shipments s
JOIN appointments a ON a.shipment_id = s.shipment_id
WHERE s.current_status NOT IN ('COMPLETED', 'CANCELLED')
GROUP BY s.shipment_id
HAVING SUM(a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')) = 0
ORDER BY s.shipment_id;
