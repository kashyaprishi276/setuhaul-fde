-- Issue: Four drivers each have two shipments that are not COMPLETED or CANCELLED on the same day.
-- Why it matters: A message from the driver's phone does not say which shipment it is about.
--   DRV004 (THR010) is the brief's example: "late by 45 minutes" could be SHP1004 or SHP1020.
-- Decisions: 2
-- Seed IDs: DRV003, SHP1003, SHP1018, DRV004, SHP1004, SHP1020, DRV006, SHP1006, SHP1021, DRV007,
--   SHP1007, SHP1016
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: when a driver has more than one live shipment, ask which one before acting.
-- Basis: fact
-- Expect: DRV003, DRV004, DRV006, DRV007
SELECT s.driver_id,
       COUNT(*) AS live_shipments,
       group_concat(s.shipment_id || ' (' || s.current_status || ', ' || s.destination_facility_id
                    || ', ETA ' || substr(s.latest_eta_ts, 12, 5) || ')', '; ') AS shipments
FROM shipments s
WHERE s.current_status NOT IN ('COMPLETED', 'CANCELLED')
GROUP BY s.driver_id
HAVING COUNT(*) > 1
ORDER BY s.driver_id;
