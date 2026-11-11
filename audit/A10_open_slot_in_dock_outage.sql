-- Issue: SLOT-JAI-030 (D3, 09:00-10:00) is OPEN and holds CONFIRMED APT1005, although D3 has been
--   broken down since 09:15 (DEVT001). Only the 10:00-13:00 slots were BLOCKED, so the outage
--   window 09:15-10:00 (45 min) is covered by no block at all; this is the only slot in it.
--   SHP1005 is waiting in the yard (CHK1005, WAITING_DOCK_UNAVAILABLE).
-- Why it matters: slot_status alone says the slot is usable. A feasibility check that trusts it
--   offers or keeps a booking on a dock that cannot unload. The unblocked_* columns show the exact
--   part of each outage that no BLOCKED slot covers.
-- Decisions: 4, 5
-- Seed IDs: SLOT-JAI-030, APT1005, DEVT001, SHP1005, CHK1005
-- Severity: blocks booking
-- Impact: handle in code
-- Impact reason: availability must subtract dock outage events, not only BLOCKED slots.
-- Basis: fact
-- Expect: SLOT-JAI-030
SELECT sl.slot_id,
       d.dock_code,
       sl.slot_start_ts,
       sl.slot_end_ts,
       sl.slot_status,
       e.dock_event_id,
       e.event_type,
       e.event_start_ts,
       e.event_end_ts,
       CASE WHEN julianday(e.event_start_ts) > julianday(sl.slot_start_ts)
            THEN e.event_start_ts ELSE sl.slot_start_ts END AS unblocked_from,
       CASE WHEN e.event_end_ts IS NOT NULL
                 AND julianday(e.event_end_ts) < julianday(sl.slot_end_ts)
            THEN e.event_end_ts ELSE sl.slot_end_ts END AS unblocked_until,
       CAST(round((MIN(julianday(sl.slot_end_ts),
                       julianday(COALESCE(e.event_end_ts, sl.slot_end_ts)))
                   - MAX(julianday(sl.slot_start_ts), julianday(e.event_start_ts))) * 1440)
            AS INTEGER) AS unblocked_min,
       a.appointment_id,
       a.appointment_status
FROM appointment_slots sl
JOIN docks d ON d.dock_id = sl.dock_id
JOIN dock_status_events e
  ON e.dock_id = sl.dock_id
 AND e.event_type IN ('BREAKDOWN', 'MAINTENANCE', 'MANUAL_BLOCK')
 AND julianday(sl.slot_start_ts) < julianday(COALESCE(e.event_end_ts, '9999-12-31'))
 AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
LEFT JOIN appointments a
  ON a.slot_id = sl.slot_id
 AND a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS')
WHERE sl.slot_status = 'OPEN'
ORDER BY sl.slot_id;
