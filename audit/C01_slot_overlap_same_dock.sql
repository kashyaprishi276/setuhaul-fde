-- Issue: Clean check. No two slots on the same dock overlap in time.
-- Why it matters: The schema only forbids identical (dock, start, end) triples; overlapping
--   slots would let the slot index pass while the dock is double-booked.
-- Expect: none
SELECT a.slot_id, b.slot_id AS overlapping_slot, a.dock_id
FROM appointment_slots a
JOIN appointment_slots b
  ON a.dock_id = b.dock_id
 AND a.slot_id < b.slot_id
 AND julianday(a.slot_start_ts) < julianday(b.slot_end_ts)
 AND julianday(b.slot_start_ts) < julianday(a.slot_end_ts);
