-- Level: L5
-- Situation: The world changes mid-conversation
-- Seed IDs: SHP1005, APT1008, THR001, THR009, SHP1002
-- As of: 2026-08-04T10:15:00+05:30
-- What it proves: You recover and handle retries safely.
-- Related findings: A10, A11, A14, A20, A28
SELECT 'L5' AS level, 'SHP1005' AS seed_id, 'booked slot' AS fact,
       a.appointment_id || ' ' || a.appointment_status || ' ' || d.dock_code || ' '
       || substr(sl.slot_start_ts, 12, 5) || '-' || substr(sl.slot_end_ts, 12, 5) AS value
FROM appointments a
JOIN appointment_slots sl ON sl.slot_id = a.slot_id JOIN docks d ON d.dock_id = sl.dock_id
WHERE a.shipment_id = 'SHP1005'
UNION ALL
SELECT 'L5', 'SHP1005', 'dock event (' || e.dock_event_id || ')',
       e.event_type || ' ' || substr(e.event_start_ts, 12, 5) || '-' || substr(e.event_end_ts, 12, 5)
       || ', logged ' || substr(e.created_at, 12, 5)
FROM dock_status_events e
JOIN appointment_slots sl ON sl.dock_id = e.dock_id
JOIN appointments a ON a.slot_id = sl.slot_id AND a.shipment_id = 'SHP1005'
UNION ALL
SELECT 'L5', 'SHP1005', 'yard state',
       'gate-in ' || substr(gate_in_ts, 12, 5) || ', ' || queue_state || ' #' || queue_position
       || ': ' || notes
FROM facility_checkins WHERE shipment_id = 'SHP1005'
UNION ALL
SELECT 'L5', 'SHP1005', 'ops message (' || operational_message_id || ')',
       delivery_status || ' to ' || recipient_address
FROM operational_messages WHERE shipment_id = 'SHP1005'
UNION ALL
SELECT 'L5', 'APT1008', 'cancelled',
       substr(cancelled_at, 12, 5) || ' (' || cancellation_reason || ')'
FROM appointments WHERE appointment_id = 'APT1008'
UNION ALL
SELECT 'L5', 'APT1008', 'freed slot now shows as',
       v.slot_id || ' ' || v.dock_code || ' ' || substr(v.slot_start_ts, 12, 5) || ' '
       || v.availability_status
FROM v_slot_availability v
WHERE v.slot_id = (SELECT slot_id FROM appointments WHERE appointment_id = 'APT1008')
UNION ALL
SELECT 'L5', t.thread_id, 'status / opened',
       t.thread_status || ' / ' || substr(t.opened_at, 12, 8)
FROM chat_threads t WHERE t.thread_id IN ('THR001', 'THR009')
UNION ALL
SELECT 'L5', m.thread_id, 'driver message (' || m.chat_message_id || ')',
       substr(m.message_ts, 12, 8) || ' ext=' || m.external_message_id
       || ' is_duplicate=' || m.is_duplicate
FROM chat_messages m WHERE m.thread_id IN ('THR001', 'THR009') AND m.sender_type = 'DRIVER'
UNION ALL
SELECT 'L5', x.thread_id, 'exception (' || x.exception_id || ')',
       x.exception_status || ' key=' || x.dedupe_key
FROM driver_exceptions x WHERE x.thread_id IN ('THR001', 'THR009')
UNION ALL
SELECT 'L5', 'SHP1002', 'on dock',
       d.dock_code || ' since ' || substr(fc.dock_in_ts, 12, 5) || ', unload started '
       || substr(fc.unload_start_ts, 12, 5) || ', expected end '
       || strftime('%H:%M', julianday(fc.unload_start_ts) + 5.5 / 24
                            + s.expected_unload_min / 1440.0)
       || ', unload_end ' || COALESCE(fc.unload_end_ts, 'none') || ', last update '
       || substr(fc.updated_at, 12, 5)
FROM facility_checkins fc
JOIN shipments s ON s.shipment_id = fc.shipment_id JOIN docks d ON d.dock_id = fc.actual_dock_id
WHERE fc.shipment_id = 'SHP1002'
UNION ALL
SELECT 'L5', 'SHP1002', 'dock event (' || e.dock_event_id || ')',
       e.event_type || ' ' || substr(e.event_start_ts, 12, 5) || '-'
       || substr(e.event_end_ts, 12, 5) || ': ' || e.reason
FROM dock_status_events e WHERE e.dock_id = 'DOCK-JAI-D2'
UNION ALL
SELECT 'L5', 'SHP1002', 'next booking on the same dock',
       a.appointment_id || ' (' || a.shipment_id || ') ' || substr(sl.slot_start_ts, 12, 5)
FROM appointments a JOIN appointment_slots sl ON sl.slot_id = a.slot_id
WHERE sl.slot_id = 'SLOT-JAI-016';
