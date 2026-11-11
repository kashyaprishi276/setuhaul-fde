-- Issue: The only escalation in the data never reached a person. OM004 (THR005, reefer case) went
--   to night.shift@setuhaul.example, which is not in facility_contacts, and FAILED. The only night
--   contact on record (CON005, Gurugram) is a vacant position with no email. THR005 still shows
--   ESCALATED, as if someone had it.
-- Why it matters: An escalation that fails silently leaves the driver with no answer and no human
--   owner, the worst outcome for a no-feasible-slot case.
-- Decisions: 10, 12
-- Seed IDs: OM004, THR005, EXC005, SHP1015, CON005, FAC-JAI-01
-- Severity: unsafe failure
-- Impact: flag to client
-- Impact reason: the client must name a reachable after-hours owner per facility; code can only
--   detect the failure and retry or fall back.
-- Basis: fact
-- Expect: CON005, OM004
SELECT om.operational_message_id AS record,
       'message FAILED or sent to an unknown address' AS problem,
       om.recipient_address AS detail,
       om.delivery_status AS status
FROM operational_messages om
LEFT JOIN facility_contacts c ON c.email = om.recipient_address OR c.phone = om.recipient_address
LEFT JOIN drivers d ON d.phone = om.recipient_address
WHERE om.delivery_status = 'FAILED' OR (c.contact_id IS NULL AND d.driver_id IS NULL)
UNION ALL
SELECT c.contact_id,
       'active contact with no email or no named person',
       c.facility_id || ' ' || c.contact_role || ' ' || c.contact_name,
       'active_flag=' || c.active_flag
FROM facility_contacts c
WHERE c.active_flag = 1 AND (c.email IS NULL OR c.contact_name LIKE 'Vacant%')
ORDER BY record;
