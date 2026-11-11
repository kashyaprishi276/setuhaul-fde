-- Issue: Clean check. Every slot's facility_id equals its dock's facility_id.
-- Why it matters: Both columns are stored and no composite key ties them together.
-- Expect: none
SELECT sl.slot_id, sl.facility_id, d.facility_id AS dock_facility_id
FROM appointment_slots sl
JOIN docks d ON d.dock_id = sl.dock_id
WHERE sl.facility_id <> d.facility_id;
