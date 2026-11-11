-- Level: L2
-- Situation: The message misses key facts
-- Seed IDs: THR003, SHP1013, THR010, DRV004
-- As of: 2026-08-04T10:15:00+05:30
-- What it proves: You ask before you call a tool.
-- Related findings: A08, A18, A19, A23
SELECT 'L2' AS level, 'THR003' AS seed_id, 'driver said (' || chat_message_id || ')' AS fact,
       message_text AS value
FROM chat_messages WHERE thread_id = 'THR003' AND sender_type = 'DRIVER'
UNION ALL
SELECT 'L2', 'THR003', 'extracted ETA / needs human review',
       COALESCE(extracted_eta_ts, 'none') || ' / ' || requires_human_review
FROM chat_messages WHERE thread_id = 'THR003' AND sender_type = 'DRIVER'
UNION ALL
SELECT 'L2', 'THR003', 'agent asked (' || chat_message_id || ')', message_text
FROM chat_messages WHERE thread_id = 'THR003' AND sender_type = 'AGENT'
UNION ALL
SELECT 'L2', 'SHP1013', 'original ETA -> stored latest ETA',
       s.original_eta_ts || ' -> ' || s.latest_eta_ts
FROM shipments s WHERE s.shipment_id = 'SHP1013'
UNION ALL
SELECT 'L2', 'SHP1013', 'ETA record (' || eta_update_id || ')',
       confidence_code || ' confidence: ' || note
FROM eta_updates WHERE shipment_id = 'SHP1013'
UNION ALL
SELECT 'L2', 'SHP1013', 'current appointment',
       a.appointment_id || ' ' || a.appointment_status || ' ' || d.dock_code || ' '
       || substr(sl.slot_start_ts, 12, 5) || '-' || substr(sl.slot_end_ts, 12, 5)
FROM appointments a
JOIN appointment_slots sl ON sl.slot_id = a.slot_id JOIN docks d ON d.dock_id = sl.dock_id
WHERE a.shipment_id = 'SHP1013'
UNION ALL
SELECT 'L2', 'SHP1013', 'warehouse request (' || operational_message_id || ')', delivery_status
FROM operational_messages WHERE shipment_id = 'SHP1013'
UNION ALL
SELECT 'L2', 'THR010', 'linked shipment', COALESCE(shipment_id, 'none')
FROM chat_threads WHERE thread_id = 'THR010'
UNION ALL
SELECT 'L2', 'THR010', 'driver said (' || chat_message_id || ')', message_text
FROM chat_messages WHERE thread_id = 'THR010' AND sender_type = 'DRIVER'
UNION ALL
SELECT 'L2', 'THR010', 'agent asked (' || chat_message_id || ')', message_text
FROM chat_messages WHERE thread_id = 'THR010' AND sender_type = 'AGENT'
UNION ALL
SELECT 'L2', 'DRV004', 'live shipment ' || s.shipment_id,
       s.current_status || ', ' || s.order_reference || ', ETA ' || substr(s.latest_eta_ts, 12, 5)
       || COALESCE(', gate-in ' || substr(fc.gate_in_ts, 12, 5) || ' (' || fc.queue_state || ')',
                   ', planned departure ' || substr(s.planned_departure_ts, 12, 5))
FROM shipments s LEFT JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id
WHERE s.driver_id = 'DRV004' AND s.current_status NOT IN ('COMPLETED', 'CANCELLED')
UNION ALL
SELECT 'L2', 'DRV004', 'open threads',
       group_concat(thread_id || ' (' || COALESCE(shipment_id, 'no shipment') || ', '
                    || thread_status || ')', '; ')
FROM chat_threads WHERE driver_id = 'DRV004';
