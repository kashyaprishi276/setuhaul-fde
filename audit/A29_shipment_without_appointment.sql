-- Issue: SHP1021 (DRV006, to Gurugram, ETA 14:00) is ASSIGNED but has never had an appointment.
--   It is also the only shipment for FAC-GGN-01, whose 27 slots are all unbooked.
-- Why it matters: A driver message about this shipment is a first booking, not a reschedule.
--   Code that assumes "every shipment has a current slot" will fail or invent one.
-- Decisions: 2
-- Seed IDs: SHP1021, DRV006, FAC-GGN-01
-- Severity: cosmetic
-- Impact: handle in code
-- Impact reason: treat "no appointment yet" as a normal state with its own path.
-- Basis: fact
-- Expect: SHP1021
SELECT s.shipment_id,
       s.driver_id,
       s.current_status,
       s.destination_facility_id,
       s.original_eta_ts,
       (SELECT COUNT(*) FROM appointment_slots sl
         WHERE sl.facility_id = s.destination_facility_id AND sl.slot_status = 'OPEN')
           AS open_slots_at_destination
FROM shipments s
WHERE s.current_status NOT IN ('COMPLETED', 'CANCELLED')
  AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.shipment_id = s.shipment_id)
ORDER BY s.shipment_id;
