-- Level: L1
-- Situation: A driver only asks about options
-- Seed IDs: THR011, SHP1017
-- As of: 2026-08-04T10:15:00+05:30
-- What it proves: You separate asking from booking.
-- Related findings: A06, A08, A27
-- Note: "candidate" slots are OPEN, unbooked, dock-compatible and not under a dock outage. That
--   is a starting list, not a feasibility decision.
WITH shp AS (
    SELECT s.*, v.effective_eta_ts, v.eta_source, v.eta_confidence
    FROM shipments s JOIN v_latest_eta v ON v.shipment_id = s.shipment_id
    WHERE s.shipment_id = 'SHP1017'
),
candidate AS (
    SELECT sl.slot_id, d.dock_code, sl.slot_start_ts, sl.slot_end_ts
    FROM shp s
    JOIN appointment_slots sl ON sl.facility_id = s.destination_facility_id AND sl.slot_status = 'OPEN'
    JOIN docks d ON d.dock_id = sl.dock_id
    WHERE s.required_dock_type IN ('ANY', d.dock_type)
      AND (s.temperature_control_required = 0 OR d.supports_refrigerated = 1)
      AND s.load_weight_kg <= d.max_vehicle_weight_kg
      AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.slot_id = sl.slot_id
                         AND a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS'))
      AND NOT EXISTS (SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
                         AND e.event_type IN ('BREAKDOWN', 'MAINTENANCE', 'MANUAL_BLOCK')
                         AND julianday(sl.slot_start_ts) < julianday(COALESCE(e.event_end_ts, '9999-12-31'))
                         AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts))
      AND sl.slot_start_ts >= '2026-08-04T13:00:00+05:30'  -- "after 1 PM", MSG018
)
SELECT 'L1' AS level, 'THR011' AS seed_id, 'thread status / intent' AS fact,
       thread_status || ' / ' || thread_intent AS value
FROM chat_threads WHERE thread_id = 'THR011'
UNION ALL
SELECT 'L1', 'THR011', 'driver said (' || chat_message_id || ')', message_text
FROM chat_messages WHERE thread_id = 'THR011' AND sender_type = 'DRIVER'
UNION ALL
SELECT 'L1', 'THR011', 'parsed intent / extracted ETA',
       parsed_intent || ' / ' || COALESCE(extracted_eta_ts, 'none')
FROM chat_messages WHERE thread_id = 'THR011' AND sender_type = 'DRIVER'
UNION ALL
SELECT 'L1', 'SHP1017', 'current appointment',
       a.appointment_id || ' ' || a.appointment_status || ' ' || d.dock_code || ' '
       || substr(sl.slot_start_ts, 12, 5) || '-' || substr(sl.slot_end_ts, 12, 5)
FROM appointments a
JOIN appointment_slots sl ON sl.slot_id = a.slot_id JOIN docks d ON d.dock_id = sl.dock_id
WHERE a.shipment_id = 'SHP1017' AND a.is_current = 1
UNION ALL
SELECT 'L1', 'SHP1017', 'effective ETA (source, confidence)',
       effective_eta_ts || ' (' || eta_source || ', ' || eta_confidence || ')' FROM shp
UNION ALL
SELECT 'L1', 'SHP1017', 'load / dock need / unload',
       load_weight_kg || ' kg / ' || required_dock_type || ' / ' || expected_unload_min || ' min'
FROM shp
UNION ALL
SELECT 'L1', 'SHP1017', 'exceptions raised', CAST(COUNT(*) AS TEXT)
FROM driver_exceptions WHERE shipment_id = 'SHP1017'
UNION ALL
SELECT 'L1', 'SHP1017', 'candidate slots 13:00-14:59',
       group_concat(dock_code || ' ' || substr(slot_start_ts, 12, 5), ', ')
FROM (SELECT * FROM candidate WHERE slot_start_ts < '2026-08-04T15:00:00+05:30'
      ORDER BY slot_start_ts, dock_code)
UNION ALL
SELECT 'L1', 'SHP1017', 'candidate slots from 13:00 (count)', CAST(COUNT(*) AS TEXT) FROM candidate;
