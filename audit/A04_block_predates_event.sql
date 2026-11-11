-- Issue: Blocked slots carry no time of blocking. Their only timestamp (created_at, 1 Aug 12:00)
--   is earlier than the dock event that explains the block: the D3 breakdown was logged on
--   4 Aug 09:16 and the D5 maintenance on 1 Aug 14:00.
-- Why it matters: Without a blocked_at time you cannot tell when a slot stopped being bookable,
--   so you cannot judge whether an option shown to a driver was already stale when it was shown.
-- Decisions: 5, 9
-- Seed IDs: SLOT-JAI-031, SLOT-JAI-032, SLOT-JAI-033, SLOT-JAI-067, SLOT-JAI-068, SLOT-JAI-069,
--   SLOT-JAI-070, DEVT001, DEVT002
-- Severity: cosmetic
-- Impact: flag to client
-- Impact reason: the scheduler should record when and why a slot is blocked; we cannot derive it.
-- Basis: fact
-- Expect: SLOT-JAI-031, SLOT-JAI-032, SLOT-JAI-033, SLOT-JAI-067, SLOT-JAI-068, SLOT-JAI-069,
--   SLOT-JAI-070
SELECT sl.slot_id,
       sl.dock_id,
       sl.block_reason,
       sl.created_at AS slot_created_at,
       e.dock_event_id,
       e.event_type,
       e.reason AS event_reason,
       e.created_at AS event_created_at
FROM appointment_slots sl
JOIN dock_status_events e
  ON e.dock_id = sl.dock_id
 AND julianday(sl.slot_start_ts) < julianday(e.event_end_ts)
 AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts)
WHERE sl.slot_status = 'BLOCKED'
  AND julianday(sl.created_at) < julianday(e.created_at)
ORDER BY sl.slot_id;
