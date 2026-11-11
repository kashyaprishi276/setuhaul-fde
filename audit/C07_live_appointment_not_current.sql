-- Issue: Clean check. No live appointment has is_current = 0, and no terminal one has
--   is_current = 1 except COMPLETED.
-- Why it matters: The per-shipment index only counts is_current = 1; a live non-current row would
--   let one shipment hold two slots.
-- Expect: none
SELECT appointment_id, appointment_status, is_current
FROM appointments
WHERE (appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS') AND is_current = 0)
   OR (appointment_status IN ('CANCELLED', 'NO_SHOW', 'REJECTED') AND is_current = 1);
