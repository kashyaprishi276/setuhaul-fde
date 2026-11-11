-- Level: L7 (optional)
-- Situation: An early truck, a late truck and work in progress share one facility
-- Seed IDs: SHP1002, SHP1003, SHP1004, SHP1006
-- As of: 2026-08-04T10:15:00+05:30
-- What it proves: Optional: a facility-level objective with protected work.
-- Related findings: A07, A11, A27, A28
WITH shp AS (
    SELECT s.*, v.effective_eta_ts
    FROM shipments s JOIN v_latest_eta v ON v.shipment_id = s.shipment_id
    WHERE s.shipment_id IN ('SHP1002', 'SHP1003', 'SHP1004', 'SHP1006')
)
SELECT 'L7' AS level, s.shipment_id AS seed_id, 'role' AS fact,
       CASE WHEN fc.queue_state = 'IN_DOCK' THEN 'work in progress (fixed)'
            WHEN fc.arrival_state = 'EARLY' THEN 'early truck in yard'
            WHEN fc.arrival_state = 'LATE' THEN 'late truck in yard'
            ELSE 'late truck on the road' END AS value
FROM shp s LEFT JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id
UNION ALL
SELECT 'L7', s.shipment_id, 'priority / unload',
       s.priority_code || ' / ' || s.expected_unload_min || ' min' FROM shp s
UNION ALL
SELECT 'L7', s.shipment_id, 'booked slot',
       a.appointment_id || ' ' || a.appointment_status || ' ' || d.dock_code || ' '
       || substr(sl.slot_start_ts, 12, 5) || '-' || substr(sl.slot_end_ts, 12, 5)
FROM shp s
JOIN appointments a ON a.shipment_id = s.shipment_id AND a.is_current = 1
JOIN appointment_slots sl ON sl.slot_id = a.slot_id JOIN docks d ON d.dock_id = sl.dock_id
UNION ALL
SELECT 'L7', s.shipment_id, 'arrival',
       COALESCE('gate-in ' || substr(fc.gate_in_ts, 12, 5) || ', ' || fc.queue_state
                || COALESCE(' #' || fc.queue_position, ''),
                'not arrived, ETA ' || substr(s.effective_eta_ts, 12, 5))
FROM shp s LEFT JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id
UNION ALL
SELECT 'L7', s.shipment_id, 'yard note', fc.notes
FROM shp s JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id;
