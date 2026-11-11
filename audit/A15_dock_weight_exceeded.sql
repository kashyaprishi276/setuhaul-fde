-- Issue: Live appointments on docks whose max_vehicle_weight_kg is below the load alone:
--   SHP1005 (20,500 kg) on D3 (20,000) and SHP1014 (21,000 kg) on D1 (20,000). APT1014A is the
--   slot the agent proposed in MSG008 and asked the warehouse to confirm (OM001).
-- Why it matters: The truck cannot use that dock. The earlier agent offered an incompatible slot,
--   which is exactly the wrong promise this service must not make.
-- Decisions: 4
-- Seed IDs: APT1005, SHP1005, DOCK-JAI-D3, APT1014A, SHP1014, DOCK-JAI-D1, MSG008, OM001
-- Severity: blocks booking
-- Impact: handle in code
-- Impact reason: dock weight limit is a hard feasibility rule checked before any offer.
-- Basis: fact
-- Expect: APT1005, APT1014A
SELECT a.appointment_id,
       a.appointment_status,
       a.booking_source,
       s.shipment_id,
       s.load_weight_kg,
       d.dock_id,
       d.max_vehicle_weight_kg,
       s.load_weight_kg - d.max_vehicle_weight_kg AS over_by_kg
FROM appointments a
JOIN shipments s ON s.shipment_id = a.shipment_id
JOIN appointment_slots sl ON sl.slot_id = a.slot_id
JOIN docks d ON d.dock_id = sl.dock_id
WHERE a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
  AND s.load_weight_kg > d.max_vehicle_weight_kg
ORDER BY a.appointment_id;
