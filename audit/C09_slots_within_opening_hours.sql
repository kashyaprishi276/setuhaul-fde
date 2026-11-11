-- Issue: Clean check. Every slot starts and ends within its facility's opening hours, on the
--   same local day (HH:MM compared in the facility's +05:30 zone, see A02).
-- Why it matters: Opening hours are stored as bare HH:MM and are not tied to slots by any key.
-- Expect: none
SELECT sl.slot_id, f.facility_id, f.open_time, f.close_time, sl.slot_start_ts, sl.slot_end_ts
FROM appointment_slots sl
JOIN facilities f ON f.facility_id = sl.facility_id
WHERE substr(sl.slot_start_ts, 12, 5) < f.open_time
   OR substr(sl.slot_end_ts, 12, 5) > f.close_time
   OR substr(sl.slot_start_ts, 1, 10) <> substr(sl.slot_end_ts, 1, 10);
