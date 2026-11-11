-- Issue: replaced_appointment_id is NULL on every appointment, yet five IDs carry an "A" suffix
--   that reads as "replacement of": APT1012A ... APT1016A. None of the base IDs (APT1012 ...
--   APT1016) exists. SHP1013 and SHP1014 have only a DRIVER_CHAT pending appointment, so their
--   original slots are missing entirely.
-- Why it matters: The reschedule history cannot be reconstructed: which slot a driver gave up,
--   and whether that slot was released, is unknowable. Disputes and replays need that chain.
-- Decisions: 6, 9
-- Seed IDs: APT1012A, APT1013A, APT1014A, APT1015A, APT1016A, SHP1013, SHP1014
-- Severity: cosmetic
-- Impact: flag to client
-- Impact reason: only the scheduler's history can say what these appointments replaced.
-- Basis: interpretation
-- Basis note: the "A" suffix is read as "replacement"; the schema documents no ID convention.
-- Expect: APT1012A, APT1013A, APT1014A, APT1015A, APT1016A
SELECT a.appointment_id,
       a.shipment_id,
       a.appointment_status,
       a.booking_source,
       a.replaced_appointment_id,
       substr(a.appointment_id, 1, length(a.appointment_id) - 1) AS implied_predecessor,
       (SELECT COUNT(*) FROM appointments p
         WHERE p.appointment_id = substr(a.appointment_id, 1, length(a.appointment_id) - 1))
           AS predecessor_exists,
       (SELECT COUNT(*) FROM appointments o WHERE o.shipment_id = a.shipment_id)
           AS appointments_for_shipment
FROM appointments a
WHERE a.appointment_id GLOB 'APT[0-9]*[A-Z]'
  AND a.replaced_appointment_id IS NULL
ORDER BY a.appointment_id;
