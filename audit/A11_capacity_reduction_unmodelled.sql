-- Issue: DEVT003 records a CAPACITY_REDUCTION on D2 (08:00-09:20, unload overrun), but the schema
--   has no notion of capacity below one truck per slot: both overlapping slots stay OPEN and fully
--   booked. Physically, SHP1002 (CHK1002) is still unloading on D2 with no unload_end, so it
--   occupies the 09:00 slot that APT1004 holds for SHP1004, who is waiting in the yard.
-- Why it matters: A booking says the dock is free at 09:00; the dock is not. "Available" must
--   account for the truck physically on the dock, not just the appointment rows.
-- Decisions: 4, 5, 8
-- Seed IDs: DEVT003, DOCK-JAI-D2, SLOT-JAI-015, SLOT-JAI-016, APT1002, APT1004, SHP1002, CHK1002,
--   SHP1004
-- Severity: wrong promise
-- Impact: flag to client
-- Impact reason: the client must say what a capacity reduction means (fewer slots? longer ones?).
-- Basis: fact
-- Expect: SLOT-JAI-015, SLOT-JAI-016
SELECT sl.slot_id,
       d.dock_code,
       sl.slot_start_ts,
       sl.slot_end_ts,
       sl.slot_status,
       e.dock_event_id,
       e.event_start_ts,
       e.event_end_ts,
       a.appointment_id AS booked_appointment,
       a.shipment_id AS booked_shipment,
       fc.shipment_id AS physically_on_dock,
       fc.dock_in_ts,
       fc.unload_end_ts,
       fc.queue_state
FROM appointment_slots sl
JOIN docks d ON d.dock_id = sl.dock_id
JOIN dock_status_events e
  ON e.dock_id = sl.dock_id
 AND e.event_type = 'CAPACITY_REDUCTION'
 AND julianday(sl.slot_start_ts) < julianday(e.event_end_ts)
 AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
LEFT JOIN appointments a
  ON a.slot_id = sl.slot_id
 AND a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
LEFT JOIN facility_checkins fc
  ON fc.actual_dock_id = sl.dock_id
 AND julianday(fc.dock_in_ts) < julianday(sl.slot_end_ts)
 AND (fc.unload_end_ts IS NULL OR julianday(fc.unload_end_ts) > julianday(sl.slot_start_ts))
ORDER BY sl.slot_id;
