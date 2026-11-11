-- Issue: Clean check. Today's data satisfies both partial unique indexes: at most one live
--   appointment per slot, and at most one current live appointment per shipment.
-- Why it matters: Confirms the indexes hold now; A26 shows they did not hold in the past.
-- Expect: none
SELECT 'slot ' || slot_id AS duplicate_key, COUNT(*) AS live
FROM appointments
WHERE appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
GROUP BY slot_id HAVING COUNT(*) > 1
UNION ALL
SELECT 'shipment ' || shipment_id, COUNT(*)
FROM appointments
WHERE is_current = 1 AND appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
GROUP BY shipment_id HAVING COUNT(*) > 1;
