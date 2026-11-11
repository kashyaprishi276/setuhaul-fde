-- Issue: At the main-cluster time (10:15, derived in A01) three shipments have a plan that has
--   already lapsed with nothing newer recorded. SHP1007 is IN_TRANSIT with ETA 09:50 and no
--   check-in. SHP1018 (planned 08:00) and SHP1021 (planned 10:00) are ASSIGNED and not departed.
-- Why it matters: SHP1007 still holds CONFIRMED APT1007 (10:00). SHP1018's slot only shows as
--   NO_SHOW because of an update stamped 12:35, after the as-of time (A01). Treating a lapsed ETA
--   as current keeps a slot reserved for a truck that will not be there.
-- Decisions: 3
-- Seed IDs: SHP1007, APT1007, SHP1018, APT1018, SHP1021
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: an ETA in the past with no gate-in must be treated as unknown, not as on time.
-- Basis: interpretation
-- Basis note: "stale" is judged at 10:15, the end of the main event cluster (A01).
-- Expect: SHP1007, SHP1018, SHP1021
WITH asof(ts) AS (SELECT '2026-08-04T10:15:00+05:30')  -- main-cluster end, derived in A01
SELECT s.shipment_id,
       s.current_status,
       CASE WHEN s.current_status = 'ASSIGNED' THEN 'planned departure passed, not departed'
            ELSE 'ETA passed, not checked in' END AS problem,
       s.planned_departure_ts,
       s.actual_departure_ts,
       v.effective_eta_ts,
       v.eta_source,
       a.appointment_id,
       a.appointment_status
FROM shipments s
CROSS JOIN asof
JOIN v_latest_eta v ON v.shipment_id = s.shipment_id
LEFT JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id
LEFT JOIN appointments a
       ON a.shipment_id = s.shipment_id AND a.appointment_status <> 'CANCELLED'
WHERE fc.checkin_id IS NULL
  AND (   (s.current_status = 'IN_TRANSIT'
           AND julianday(v.effective_eta_ts) < julianday(asof.ts))
       OR (s.current_status = 'ASSIGNED' AND s.actual_departure_ts IS NULL
           AND julianday(s.planned_departure_ts) < julianday(asof.ts)))
ORDER BY s.shipment_id;
