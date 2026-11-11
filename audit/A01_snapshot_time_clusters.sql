-- Issue: The snapshot is not one moment in time. Recorded-event timestamps form a main cluster
--   (04:00-10:15) and two later clusters: 12:20-12:35 (SHP1015 departs, APT1018 marked NO_SHOW)
--   and 16:24-16:30 (the THR005 reefer case). This query lists every event after the main cluster.
-- Why it matters: Any single "now" makes part of the data wrong. At 10:15 these 11 events lie in
--   the future; at 16:30 dozens of rows are stale (SHP1003 still WAITING_EARLY for a 09:00 slot,
--   SHP1002 unloading since 08:08). Stale-ETA, past-slot and hold-expiry logic all depend on it.
-- Decisions: 3, 5, 9
-- Seed IDs: THR012, APT1018, SHP1018, SHP1015, THR005, MSG009, MSG010, EXC005, ETA010, OM004,
--   APT1015A
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: "now" must come from an injected clock per scenario, never from MAX(ts) in the data.
-- Basis: interpretation
-- Basis note: only observed events dated 4 Aug (the snapshot date in the brief) count, not plans,
--   slots or ETAs; a gap of more than 60 minutes starts a new cluster; the largest is the main one.
-- Expect: SHP1015.actual_departure_ts, APT1018.updated_at, SHP1018.updated_at, EXC005.reported_at,
--   MSG009.message_ts, THR005.opened_at, MSG010.message_ts, ETA010.created_at, OM004.sent_at,
--   APT1015A.updated_at, SHP1015.updated_at
WITH events(record, ts) AS (
    SELECT appointment_id || '.booked_at', booked_at FROM appointments
    UNION ALL SELECT appointment_id || '.confirmed_at', confirmed_at FROM appointments
    UNION ALL SELECT appointment_id || '.cancelled_at', cancelled_at FROM appointments
    UNION ALL SELECT appointment_id || '.updated_at', updated_at FROM appointments
    UNION ALL SELECT slot_id || '.created_at', created_at FROM appointment_slots
    UNION ALL SELECT chat_message_id || '.message_ts', message_ts FROM chat_messages
    UNION ALL SELECT thread_id || '.opened_at', opened_at FROM chat_threads
    UNION ALL SELECT thread_id || '.closed_at', closed_at FROM chat_threads
    UNION ALL SELECT dock_event_id || '.created_at', created_at FROM dock_status_events
    UNION ALL SELECT exception_id || '.reported_at', reported_at FROM driver_exceptions
    UNION ALL SELECT eta_update_id || '.created_at', created_at FROM eta_updates
    UNION ALL SELECT checkin_id || '.gate_in_ts', gate_in_ts FROM facility_checkins
    UNION ALL SELECT checkin_id || '.yard_queue_enter_ts', yard_queue_enter_ts FROM facility_checkins
    UNION ALL SELECT checkin_id || '.dock_in_ts', dock_in_ts FROM facility_checkins
    UNION ALL SELECT checkin_id || '.unload_start_ts', unload_start_ts FROM facility_checkins
    UNION ALL SELECT checkin_id || '.unload_end_ts', unload_end_ts FROM facility_checkins
    UNION ALL SELECT checkin_id || '.gate_out_ts', gate_out_ts FROM facility_checkins
    UNION ALL SELECT checkin_id || '.updated_at', updated_at FROM facility_checkins
    UNION ALL SELECT operational_message_id || '.sent_at', sent_at FROM operational_messages
    UNION ALL SELECT shipment_id || '.actual_departure_ts', actual_departure_ts FROM shipments
    UNION ALL SELECT shipment_id || '.created_at', created_at FROM shipments
    UNION ALL SELECT shipment_id || '.updated_at', updated_at FROM shipments
),
ordered AS (
    SELECT record, ts, julianday(ts) AS jd,
           CASE WHEN (julianday(ts) - LAG(julianday(ts)) OVER (ORDER BY julianday(ts), record))
                     * 1440 > 60 THEN 1 ELSE 0 END AS new_cluster
    FROM events
    WHERE ts IS NOT NULL
      AND substr(ts, 1, 10) = '2026-08-04'  -- snapshot date; all *_ts share +05:30 (A02)
),
clustered AS (
    SELECT record, ts, jd,
           SUM(new_cluster) OVER (ORDER BY jd, record ROWS UNBOUNDED PRECEDING) AS cluster
    FROM ordered
),
sizes AS (
    SELECT cluster, COUNT(*) AS n, MIN(ts) AS first_ts, MAX(ts) AS last_ts
    FROM clustered GROUP BY cluster
),
main AS (SELECT cluster, n, first_ts, last_ts FROM sizes ORDER BY n DESC, cluster LIMIT 1)
SELECT c.record,
       c.ts,
       c.cluster - m.cluster AS clusters_after_main,
       m.first_ts AS main_cluster_start,
       m.last_ts AS main_cluster_end,
       m.n AS main_cluster_events
FROM clustered c, main m
WHERE c.cluster > m.cluster
ORDER BY c.jd, c.record;
