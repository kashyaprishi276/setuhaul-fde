-- Issue: Live appointments where the shipment's expected_unload_min is longer than the slot it
--   holds: 70-75 minutes of unloading booked into 60-minute slots.
-- Why it matters: Each overrun pushes into the next slot on the same dock (SHP1002 is doing this
--   now, see A11). A slot is not "fitting" just because it exists; duration is part of feasibility.
-- Decisions: 4
-- Seed IDs: APT1002, SHP1002, APT1005, SHP1005, APT1009, SHP1009, APT1014A, SHP1014
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: feasibility must check arrival + unload time against the slot end.
-- Basis: fact
-- Expect: APT1002, APT1005, APT1009, APT1014A
SELECT a.appointment_id,
       a.appointment_status,
       s.shipment_id,
       sl.slot_id,
       d.dock_code,
       CAST(round((julianday(sl.slot_end_ts) - julianday(sl.slot_start_ts)) * 1440) AS INTEGER)
           AS slot_min,
       s.expected_unload_min
FROM appointments a
JOIN shipments s ON s.shipment_id = a.shipment_id
JOIN appointment_slots sl ON sl.slot_id = a.slot_id
JOIN docks d ON d.dock_id = sl.dock_id
WHERE a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
  AND s.expected_unload_min
      > round((julianday(sl.slot_end_ts) - julianday(sl.slot_start_ts)) * 1440)
ORDER BY a.appointment_id;
