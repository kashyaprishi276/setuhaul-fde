-- Issue: Clean check. Every appointment's slot is at the shipment's destination facility.
-- Why it matters: Nothing in the schema prevents booking a Jaipur truck into a Gurugram slot.
-- Expect: none
SELECT a.appointment_id, s.destination_facility_id, sl.facility_id AS slot_facility_id
FROM appointments a
JOIN shipments s ON s.shipment_id = a.shipment_id
JOIN appointment_slots sl ON sl.slot_id = a.slot_id
WHERE sl.facility_id <> s.destination_facility_id;
