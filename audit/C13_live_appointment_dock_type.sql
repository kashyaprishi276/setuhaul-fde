-- Issue: Clean check. Every live appointment is on a dock of the shipment's required type, with
--   refrigeration when the load needs it. (Weight is the exception, see A15.)
-- Why it matters: Neither unique index looks at dock type; only the data keeps this true today.
-- Expect: none
SELECT a.appointment_id, s.required_dock_type, s.temperature_control_required,
       d.dock_type, d.supports_refrigerated
FROM appointments a
JOIN shipments s ON s.shipment_id = a.shipment_id
JOIN appointment_slots sl ON sl.slot_id = a.slot_id
JOIN docks d ON d.dock_id = sl.dock_id
WHERE a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
  AND (   (s.required_dock_type <> 'ANY' AND d.dock_type <> s.required_dock_type)
       OR (s.temperature_control_required = 1 AND d.supports_refrigerated = 0));
