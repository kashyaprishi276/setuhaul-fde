-- Level: L4
-- Situation: Several delayed trucks chase nearby slots
-- Seed IDs: SHP1006, SHP1012, SHP1013, SHP1014, SHP1009
-- As of: 2026-08-04T10:15:00+05:30
-- What it proves: You hold a defensible allocation policy.
-- Related findings: A13, A15, A23, A24, A27
-- Note: candidate = OPEN, unbooked, dock-compatible (type, refrigeration, weight), no outage, and
--   starting within two hours after the truck's effective ETA. Not a feasibility decision.
WITH shp AS (
    SELECT s.*, v.effective_eta_ts, v.eta_confidence
    FROM shipments s JOIN v_latest_eta v ON v.shipment_id = s.shipment_id
    WHERE s.shipment_id IN ('SHP1006', 'SHP1012', 'SHP1013', 'SHP1014', 'SHP1009')
),
candidate AS (
    SELECT s.shipment_id, sl.slot_id, d.dock_code, sl.slot_start_ts
    FROM shp s
    JOIN appointment_slots sl ON sl.facility_id = s.destination_facility_id AND sl.slot_status = 'OPEN'
    JOIN docks d ON d.dock_id = sl.dock_id
    WHERE s.required_dock_type IN ('ANY', d.dock_type)
      AND (s.temperature_control_required = 0 OR d.supports_refrigerated = 1)
      AND s.load_weight_kg <= d.max_vehicle_weight_kg
      AND julianday(sl.slot_start_ts) >= julianday(s.effective_eta_ts)
      AND julianday(sl.slot_start_ts) < julianday(s.effective_eta_ts) + 2.0 / 24
      AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.slot_id = sl.slot_id
                         AND a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS'))
      AND NOT EXISTS (SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
                         AND e.event_type IN ('BREAKDOWN', 'MAINTENANCE', 'MANUAL_BLOCK')
                         AND julianday(sl.slot_start_ts) < julianday(COALESCE(e.event_end_ts, '9999-12-31'))
                         AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts))
)
SELECT 'L4' AS level, s.shipment_id AS seed_id, 'priority / load / unload' AS fact,
       s.priority_code || ' / ' || s.load_weight_kg || ' kg / ' || s.expected_unload_min || ' min'
           AS value
FROM shp s
UNION ALL
SELECT 'L4', s.shipment_id, 'effective ETA (confidence)',
       s.effective_eta_ts || ' (' || s.eta_confidence || ')' FROM shp s
UNION ALL
SELECT 'L4', s.shipment_id, 'appointments',
       COALESCE((SELECT group_concat(a.appointment_id || ' ' || a.appointment_status || ' '
                                     || d.dock_code || ' ' || substr(sl.slot_start_ts, 12, 5), '; ')
                   FROM appointments a JOIN appointment_slots sl ON sl.slot_id = a.slot_id
                   JOIN docks d ON d.dock_id = sl.dock_id
                  WHERE a.shipment_id = s.shipment_id), 'none')
FROM shp s
UNION ALL
SELECT 'L4', s.shipment_id, 'candidate slots within 2h of ETA',
       COALESCE((SELECT group_concat(dock_code || ' ' || substr(slot_start_ts, 12, 5), ', ')
                   FROM (SELECT * FROM candidate c WHERE c.shipment_id = s.shipment_id
                         ORDER BY slot_start_ts, dock_code)), 'none')
FROM shp s
UNION ALL
SELECT 'L4', 'FAC-JAI-01', 'slots wanted by more than one of these trucks',
       group_concat(slot_label, '; ')
FROM (SELECT dock_code || ' ' || substr(slot_start_ts, 12, 5) || ' <- '
             || group_concat(shipment_id, ', ') AS slot_label
        FROM candidate GROUP BY slot_id HAVING COUNT(*) > 1 ORDER BY slot_start_ts, dock_code);
