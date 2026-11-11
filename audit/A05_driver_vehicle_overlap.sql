-- Issue: The same driver or vehicle is committed to two shipments at once. Evidence: SHP1017
--   departed Neemrana at 08:15 while DRV001/VEH001 was still at the Jaipur DC for SHP1001
--   (gate-out 08:50). DRV007 drives SHP1007 and SHP1016 in two different trucks, both IN_TRANSIT.
--   SHP1018 and SHP1021 are planned to depart while their truck is still on the previous trip.
-- Why it matters: "Which shipment is this driver talking about?" cannot be answered by "the one
--   in transit". At least one of each pair's ETAs or plans is wrong, so a slot offered on it is a
--   wrong promise.
-- Decisions: 2, 4
-- Seed IDs: DRV001, VEH001, SHP1001, SHP1017, DRV003, VEH003, SHP1003, SHP1018, DRV006, VEH015,
--   SHP1006, SHP1021, DRV007, SHP1007, SHP1016
-- Severity: wrong promise
-- Impact: flag to client
-- Impact reason: the source systems disagree about where a truck physically is; only the
--   carrier or planner can say which record is wrong.
-- Basis: interpretation
-- Basis note: a shipment occupies its driver and truck from departure (actual, else planned)
--   until gate-out, or until effective ETA + expected unload if it has not gated out.
-- Expect: SHP1001+SHP1017, SHP1003+SHP1018, SHP1006+SHP1021, SHP1007+SHP1016
WITH busy AS (
    SELECT s.shipment_id, s.driver_id, s.vehicle_id, s.current_status,
           COALESCE(s.actual_departure_ts, s.planned_departure_ts) AS busy_from,
           CASE WHEN s.actual_departure_ts IS NULL THEN 'planned' ELSE 'actual' END AS from_kind,
           COALESCE(fc.gate_out_ts,
                    strftime('%Y-%m-%dT%H:%M:%S+05:30',
                             julianday(le.effective_eta_ts) + 5.5 / 24
                             + s.expected_unload_min / 1440.0)) AS busy_until,
           CASE WHEN fc.gate_out_ts IS NULL THEN 'eta+unload' ELSE 'gate_out' END AS until_kind
    FROM shipments s
    JOIN v_latest_eta le ON le.shipment_id = s.shipment_id
    LEFT JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id
    WHERE s.current_status <> 'CANCELLED'
)
SELECT a.shipment_id || '+' || b.shipment_id AS shipment_pair,
       CASE WHEN a.driver_id = b.driver_id AND a.vehicle_id = b.vehicle_id THEN 'driver+vehicle'
            WHEN a.driver_id = b.driver_id THEN 'driver'
            ELSE 'vehicle' END AS shared,
       a.driver_id || '/' || a.vehicle_id AS first_driver_vehicle,
       b.driver_id || '/' || b.vehicle_id AS second_driver_vehicle,
       a.busy_from || ' (' || a.from_kind || ')' AS first_from,
       a.busy_until || ' (' || a.until_kind || ')' AS first_until,
       b.busy_from || ' (' || b.from_kind || ')' AS second_from,
       b.busy_until || ' (' || b.until_kind || ')' AS second_until
FROM busy a
JOIN busy b
  ON a.shipment_id < b.shipment_id
 AND (a.driver_id = b.driver_id OR a.vehicle_id = b.vehicle_id)
 AND julianday(a.busy_from) < julianday(b.busy_until)
 AND julianday(b.busy_from) < julianday(a.busy_until)
ORDER BY shipment_pair;
