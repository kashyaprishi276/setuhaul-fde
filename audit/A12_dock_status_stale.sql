-- Issue: docks.dock_status says ACTIVE for D3 at 10:15 while its BREAKDOWN (DEVT001, 09:15-13:00)
--   is in force. All nine docks are ACTIVE; the table has no updated_at to show when it was set.
-- Why it matters: Anything that reads dock_status (including v_slot_availability, which ignores
--   it anyway) sees a working dock. Dock state must be derived from events at the time asked.
-- Decisions: 4
-- Seed IDs: DOCK-JAI-D3, DEVT001
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: compute dock availability from dock_status_events for the requested time.
-- Basis: interpretation
-- Basis note: judged at 10:15 (A01); at any time between 09:16 and 13:00 the result is the same.
-- Expect: DOCK-JAI-D3
WITH asof(ts) AS (SELECT '2026-08-04T10:15:00+05:30')  -- main-cluster end, derived in A01
SELECT d.dock_id,
       d.dock_status,
       e.dock_event_id,
       e.event_type,
       e.event_start_ts,
       e.event_end_ts,
       e.created_at AS event_created_at
FROM docks d
CROSS JOIN asof
JOIN dock_status_events e
  ON e.dock_id = d.dock_id
 AND e.event_type IN ('BREAKDOWN', 'MAINTENANCE', 'MANUAL_BLOCK')
 AND julianday(e.event_start_ts) <= julianday(asof.ts)
 AND (e.event_end_ts IS NULL OR julianday(asof.ts) < julianday(e.event_end_ts))
WHERE d.dock_status = 'ACTIVE'
ORDER BY d.dock_id;
