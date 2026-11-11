-- Issue: v_slot_availability marks a slot AVAILABLE whenever no live appointment sits on it. It
--   ignores the clock, so slots that ended or started before 10:15 show AVAILABLE, and it frees a
--   slot as soon as its booking is COMPLETED or NO_SHOW (SLOT-JAI-019 is AVAILABLE only because of
--   a NO_SHOW stamped 12:35, after the as-of time).
-- Why it matters: Offering these slots is a wrong promise. "Available" must mean free *and*
--   still in the future *and* on a usable dock (A10, A12).
-- Decisions: 5
-- Seed IDs: SLOT-JAI-001, SLOT-JAI-017, SLOT-JAI-019, SLOT-JAI-029, SLOT-JAI-072, APT1018
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: do not build offers from v_slot_availability; add time and dock-state checks.
-- Basis: interpretation
-- Basis note: "ended" and "already started" are judged at 10:15 (A01).
-- Expect: SLOT-GGN-080, SLOT-GGN-081, SLOT-GGN-089, SLOT-GGN-090, SLOT-GGN-098, SLOT-GGN-099,
--   SLOT-JAI-001, SLOT-JAI-017, SLOT-JAI-019, SLOT-JAI-029, SLOT-JAI-043, SLOT-JAI-044,
--   SLOT-JAI-057, SLOT-JAI-058, SLOT-JAI-059, SLOT-JAI-071, SLOT-JAI-072
WITH asof(ts) AS (SELECT '2026-08-04T10:15:00+05:30')  -- main-cluster end, derived in A01
SELECT v.slot_id,
       v.facility_id,
       v.dock_code,
       v.slot_start_ts,
       v.slot_end_ts,
       CASE WHEN julianday(v.slot_end_ts) <= julianday(asof.ts) THEN 'ended before as-of'
            WHEN julianday(v.slot_start_ts) < julianday(asof.ts) THEN 'already started at as-of'
            ELSE 'freed by NO_SHOW recorded after as-of' END AS why_unusable,
       (SELECT group_concat(a.appointment_id || ':' || a.appointment_status, ', ')
          FROM appointments a WHERE a.slot_id = v.slot_id) AS past_bookings
FROM v_slot_availability v
CROSS JOIN asof
WHERE v.availability_status = 'AVAILABLE'
  AND (   julianday(v.slot_start_ts) < julianday(asof.ts)
       OR EXISTS (SELECT 1 FROM appointments a
                   WHERE a.slot_id = v.slot_id AND a.appointment_status = 'NO_SHOW'
                     AND julianday(a.updated_at) > julianday(asof.ts)))
ORDER BY v.slot_id;
