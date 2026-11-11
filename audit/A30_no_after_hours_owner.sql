-- Issue: Jaipur has no after-hours owner on file. None of its active contacts has a night,
--   after-hours or on-call role: only a warehouse coordinator (CON001), a gate supervisor (CON002)
--   and a shift manager (CON003), and nothing records which hours the shift manager covers. Jaipur
--   stays open until 22:00, and its one evening no-slot case (SHP1015, THR005) was escalated to an
--   address that is not a contact at all (A22). Gurugram does have a night role (CON005), but it is
--   vacant; A22 covers that, so this query lists only facilities with no such role.
-- Why it matters: A no-feasible-slot case after the day shift needs a named, reachable person.
--   Without one, the escalation path ends nowhere even when the message is delivered.
-- Decisions: 10, 12
-- Seed IDs: FAC-JAI-01, CON001, CON002, CON003, SHP1015
-- Severity: unsafe failure
-- Impact: flag to client
-- Impact reason: the client must name an after-hours owner for Jaipur; until then code can only
--   route evening no-slot cases to a fallback contact and keep the record open.
-- Basis: fact
-- Expect: FAC-JAI-01
WITH roles AS (
    SELECT facility_id, contact_role
    FROM facility_contacts
    WHERE active_flag = 1
    ORDER BY facility_id, contact_role
)
SELECT f.facility_id AS record,
       'no active contact with a night, after-hours or on-call role' AS problem,
       f.facility_name || ', open ' || f.open_time || '-' || f.close_time
           || '; contacts: ' || COALESCE(group_concat(r.contact_role, ', '), 'none') AS detail,
       'after-hours roles=0' AS status
FROM facilities f
LEFT JOIN roles r ON r.facility_id = f.facility_id
GROUP BY f.facility_id
HAVING SUM(CASE
               WHEN r.contact_role LIKE '%NIGHT%'
                 OR r.contact_role LIKE '%AFTER%HOURS%'
                 OR r.contact_role LIKE '%ON%CALL%' THEN 1
               ELSE 0
           END) = 0
ORDER BY record;
