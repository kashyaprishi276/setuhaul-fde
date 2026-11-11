-- Issue: SLOT-JAI-003 was held by two CONFIRMED appointments at once. APT1007 was confirmed
--   1 Aug 11:05 and is still CONFIRMED; APT1012A was confirmed 1 Aug 11:55 and cancelled only on
--   4 Aug 09:40. For almost three days the slot had two confirmed bookings, which the partial
--   unique index ux_active_appointment_per_slot forbids.
-- Why it matters: Either the index was added after these rows were written, or statuses were
--   rewritten without history. Either way the data cannot prove that the slot was never
--   double-booked, which is the promise this service has to keep (decision 13).
-- Decisions: 13
-- Seed IDs: SLOT-JAI-003, APT1007, APT1012A, SHP1007, SHP1012
-- Severity: wrong promise
-- Impact: flag to client
-- Impact reason: the client's scheduler produced or allowed this; only they can say how.
-- Basis: interpretation
-- Basis note: an appointment is taken as live from confirmed_at (else booked_at) until
--   cancelled_at; there is no status history to confirm what happened in between.
-- Expect: APT1007+APT1012A
WITH live AS (
    SELECT appointment_id, slot_id, appointment_status,
           COALESCE(confirmed_at, booked_at) AS live_from,
           cancelled_at AS live_until
    FROM appointments
    WHERE appointment_status NOT IN ('REJECTED')
)
SELECT a.appointment_id || '+' || b.appointment_id AS appointment_pair,
       a.slot_id,
       a.appointment_status || ' from ' || a.live_from
           || COALESCE(' until ' || a.live_until, ' (still live)') AS first,
       b.appointment_status || ' from ' || b.live_from
           || COALESCE(' until ' || b.live_until, ' (still live)') AS second,
       CASE WHEN julianday(a.live_from) > julianday(b.live_from) THEN a.live_from
            ELSE b.live_from END AS overlap_from,
       COALESCE(CASE WHEN a.live_until IS NULL THEN b.live_until
                     WHEN b.live_until IS NULL THEN a.live_until
                     WHEN julianday(a.live_until) < julianday(b.live_until) THEN a.live_until
                     ELSE b.live_until END, 'open') AS overlap_until
FROM live a
JOIN live b
  ON a.slot_id = b.slot_id
 AND a.appointment_id < b.appointment_id
 AND julianday(a.live_from) < julianday(COALESCE(b.live_until, '9999-12-31'))
 AND julianday(b.live_from) < julianday(COALESCE(a.live_until, '9999-12-31'))
ORDER BY appointment_pair;
