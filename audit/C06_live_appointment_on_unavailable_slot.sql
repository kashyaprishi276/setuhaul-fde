-- Issue: Clean check. No live appointment sits on a BLOCKED or CLOSED slot.
-- Why it matters: The slot index ignores slot_status, so only the data keeps this true today.
-- Expect: none
SELECT a.appointment_id, a.appointment_status, sl.slot_id, sl.slot_status
FROM appointments a
JOIN appointment_slots sl ON sl.slot_id = a.slot_id
WHERE a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
  AND sl.slot_status <> 'OPEN';
