-- Level: L6
-- Situation: No feasible slot exists
-- Seed IDs: SHP1015, THR005, OM004
-- As of: 2026-08-04T16:30:00+05:30
-- What it proves: You escalate instead of inventing an answer.
-- Related findings: A01, A17, A22, A27
-- Note: this case lives in the 16:24-16:30 cluster (A01), so it is walked at 16:30.
WITH shp AS (
    SELECT s.*, v.effective_eta_ts, v.eta_source, v.eta_confidence
    FROM shipments s JOIN v_latest_eta v ON v.shipment_id = s.shipment_id
    WHERE s.shipment_id = 'SHP1015'
),
dock_fit AS (
    SELECT d.dock_id, d.dock_code, d.facility_id
    FROM shp s JOIN docks d ON d.facility_id = s.destination_facility_id
    WHERE s.required_dock_type IN ('ANY', d.dock_type)
      AND (s.temperature_control_required = 0 OR d.supports_refrigerated = 1)
      AND s.load_weight_kg <= d.max_vehicle_weight_kg
),
candidate AS (
    SELECT sl.slot_id
    FROM dock_fit f CROSS JOIN shp s
    JOIN appointment_slots sl ON sl.dock_id = f.dock_id AND sl.slot_status = 'OPEN'
    WHERE julianday(sl.slot_start_ts) >= julianday(s.effective_eta_ts)
      AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.slot_id = sl.slot_id
                         AND a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS'))
      AND NOT EXISTS (SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
                         AND e.event_type IN ('BREAKDOWN', 'MAINTENANCE', 'MANUAL_BLOCK')
                         AND julianday(sl.slot_start_ts) < julianday(COALESCE(e.event_end_ts, '9999-12-31'))
                         AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts))
)
SELECT 'L6' AS level, 'SHP1015' AS seed_id, 'needs' AS fact,
       required_dock_type || ', temperature-controlled=' || temperature_control_required || ', '
       || load_weight_kg || ' kg, ' || expected_unload_min || ' min unload' AS value
FROM shp
UNION ALL
SELECT 'L6', 'SHP1015', 'effective ETA (source, confidence)',
       effective_eta_ts || ' (' || eta_source || ', ' || eta_confidence || ')' FROM shp
UNION ALL
SELECT 'L6', 'SHP1015', 'current appointment',
       a.appointment_id || ' ' || a.appointment_status || ' ' || d.dock_code || ' '
       || substr(sl.slot_start_ts, 12, 5) || '-' || substr(sl.slot_end_ts, 12, 5)
FROM appointments a
JOIN appointment_slots sl ON sl.slot_id = a.slot_id JOIN docks d ON d.dock_id = sl.dock_id
WHERE a.shipment_id = 'SHP1015'
UNION ALL
SELECT 'L6', 'SHP1015', 'compatible docks at destination', group_concat(dock_code, ', ')
FROM dock_fit
UNION ALL
SELECT 'L6', 'SHP1015', 'outage on compatible dock (' || e.dock_event_id || ')',
       e.event_type || ' ' || substr(e.event_start_ts, 12, 5) || '-' || substr(e.event_end_ts, 12, 5)
FROM dock_fit f JOIN dock_status_events e ON e.dock_id = f.dock_id
UNION ALL
SELECT 'L6', 'SHP1015', 'last new start (' || rule_id || ')', rule_value
FROM facility_rules r JOIN shp s ON s.destination_facility_id = r.facility_id
WHERE r.rule_type = 'LAST_NEW_START_TIME'
UNION ALL
SELECT 'L6', 'SHP1015', 'candidate slots at or after ETA', CAST(COUNT(*) AS TEXT) FROM candidate
UNION ALL
SELECT 'L6', 'SHP1015', 'reefer docks elsewhere in the network',
       group_concat(d.dock_id, ', ')
FROM docks d CROSS JOIN shp s
WHERE d.supports_refrigerated = 1 AND d.facility_id <> s.destination_facility_id
UNION ALL
SELECT 'L6', 'THR005', 'status', thread_status FROM chat_threads WHERE thread_id = 'THR005'
UNION ALL
SELECT 'L6', 'THR005', sender_type || ' (' || chat_message_id || ')', message_text
FROM chat_messages WHERE thread_id = 'THR005'
UNION ALL
SELECT 'L6', 'OM004', 'sent / delivery', substr(sent_at, 12, 5) || ' / ' || delivery_status
FROM operational_messages WHERE operational_message_id = 'OM004'
UNION ALL
SELECT 'L6', 'OM004', 'recipient (in facility_contacts?)',
       om.recipient_address || ' ('
       || CASE WHEN EXISTS (SELECT 1 FROM facility_contacts c WHERE c.email = om.recipient_address)
               THEN 'yes' ELSE 'no' END || ')'
FROM operational_messages om WHERE om.operational_message_id = 'OM004';
