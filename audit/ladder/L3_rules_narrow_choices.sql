-- Level: L3
-- Situation: Rules and compatibility narrow the choices
-- Seed IDs: SHP1010, SHP1015, SHP1016, RULE005
-- As of: 2026-08-04T10:15:00+05:30
-- What it proves: Feasibility is more than an empty row.
-- Related findings: A10, A15, A16, A17
WITH shp AS (
    SELECT s.*, v.effective_eta_ts
    FROM shipments s JOIN v_latest_eta v ON v.shipment_id = s.shipment_id
    WHERE s.shipment_id IN ('SHP1010', 'SHP1015', 'SHP1016')
),
dock_fit AS (
    SELECT s.shipment_id, d.dock_id, d.dock_code
    FROM shp s JOIN docks d ON d.facility_id = s.destination_facility_id
    WHERE s.required_dock_type IN ('ANY', d.dock_type)
      AND (s.temperature_control_required = 0 OR d.supports_refrigerated = 1)
      AND s.load_weight_kg <= d.max_vehicle_weight_kg
),
candidate AS (
    SELECT f.shipment_id, sl.slot_id, f.dock_code, sl.slot_start_ts
    FROM dock_fit f
    JOIN shp s ON s.shipment_id = f.shipment_id
    JOIN appointment_slots sl ON sl.dock_id = f.dock_id AND sl.slot_status = 'OPEN'
    WHERE sl.slot_start_ts >= s.effective_eta_ts
      AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.slot_id = sl.slot_id
                         AND a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED', 'IN_PROGRESS'))
      AND NOT EXISTS (SELECT 1 FROM dock_status_events e WHERE e.dock_id = sl.dock_id
                         AND e.event_type IN ('BREAKDOWN', 'MAINTENANCE', 'MANUAL_BLOCK')
                         AND julianday(sl.slot_start_ts) < julianday(COALESCE(e.event_end_ts, '9999-12-31'))
                         AND julianday(e.event_start_ts) < julianday(sl.slot_end_ts))
)
SELECT 'L3' AS level, s.shipment_id AS seed_id, 'needs' AS fact,
       s.required_dock_type || ', ' || s.load_weight_kg || ' kg'
       || CASE WHEN s.temperature_control_required = 1 THEN ', temperature-controlled' ELSE '' END
       || ', ' || s.expected_unload_min || ' min unload' AS value
FROM shp s
UNION ALL
SELECT 'L3', s.shipment_id, 'effective ETA', s.effective_eta_ts FROM shp s
UNION ALL
SELECT 'L3', s.shipment_id, 'compatible docks at destination',
       COALESCE((SELECT group_concat(dock_code, ', ') FROM dock_fit f
                  WHERE f.shipment_id = s.shipment_id), 'none')
FROM shp s
UNION ALL
SELECT 'L3', s.shipment_id, 'appointments',
       COALESCE((SELECT group_concat(a.appointment_id || ' ' || a.appointment_status || ' '
                                     || substr(sl.slot_start_ts, 12, 5) || '-'
                                     || substr(sl.slot_end_ts, 12, 5), '; ')
                   FROM appointments a JOIN appointment_slots sl ON sl.slot_id = a.slot_id
                  WHERE a.shipment_id = s.shipment_id), 'none')
FROM shp s
UNION ALL
SELECT 'L3', s.shipment_id, 'outages on compatible docks',
       COALESCE((SELECT group_concat(e.dock_event_id || ' ' || e.event_type || ' '
                                     || substr(e.event_start_ts, 12, 5) || '-'
                                     || substr(e.event_end_ts, 12, 5), '; ')
                   FROM dock_fit f JOIN dock_status_events e ON e.dock_id = f.dock_id
                  WHERE f.shipment_id = s.shipment_id
                    AND e.event_type IN ('BREAKDOWN', 'MAINTENANCE', 'MANUAL_BLOCK')), 'none')
FROM shp s
UNION ALL
SELECT 'L3', s.shipment_id, 'candidate slots at or after ETA (first 3)',
       COALESCE((SELECT group_concat(dock_code || ' ' || substr(slot_start_ts, 12, 5), ', ')
                   FROM (SELECT * FROM candidate c WHERE c.shipment_id = s.shipment_id
                         ORDER BY slot_start_ts, dock_code LIMIT 3)), 'none')
FROM shp s
UNION ALL
SELECT 'L3', 'RULE005', rule_type, rule_value || ': ' || description
FROM facility_rules WHERE rule_id = 'RULE005'
UNION ALL
SELECT 'L3', 'RULE005', 'open Jaipur slots running past 21:00',
       group_concat(slot_id || ' ' || substr(slot_start_ts, 12, 5) || '-'
                    || substr(slot_end_ts, 12, 5), ', ')
FROM (SELECT * FROM appointment_slots
       WHERE facility_id = 'FAC-JAI-01' AND slot_status = 'OPEN'
         AND substr(slot_end_ts, 12, 5) > '21:00' ORDER BY slot_id);
