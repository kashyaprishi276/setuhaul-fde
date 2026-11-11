-- Issue: Facility rules are not a complete statement of dock compatibility. RULE003 has value
--   'TRUE' and names its dock ("D5") only in free text. RULE004 lets loads up to 25,000 kg use any
--   standard dock, yet D1 and D3 cap at 20,000 kg (the gap SHP1005 and SHP1014 fell into, A15).
--   FAC-GGN-01 has a reefer dock but no reefer rule, and no heavy dock and no heavy rule at all.
-- Why it matters: Compatibility lives in five places (shipments.required_dock_type and
--   temperature_control_required, vehicle_types, docks, facility_rules). Code that trusts the
--   rules alone offers docks the truck cannot use.
-- Decisions: 4
-- Seed IDs: RULE003, RULE004, FAC-JAI-01, FAC-GGN-01, DOCK-JAI-D1, DOCK-JAI-D3, DOCK-GGN-D3
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: derive compatibility from dock attributes (type, reefer, weight) and treat
--   facility rules as extra constraints, never as the full list.
-- Basis: fact
-- Expect: FAC-GGN-01:HEAVY, FAC-GGN-01:REEFER, RULE003, RULE004
WITH dock_summary AS (
    SELECT facility_id,
           SUM(dock_type = 'REEFER') AS reefer_docks,
           SUM(dock_type = 'HEAVY') AS heavy_docks,
           group_concat(CASE WHEN dock_type = 'STANDARD' THEN dock_code || '=' || max_vehicle_weight_kg END,
                        ', ') AS standard_dock_limits
    FROM docks GROUP BY facility_id
),
gaps(gap, facility_id, detail) AS (
    SELECT r.rule_id, r.facility_id,
           'rule_value=' || r.rule_value || '; dock named only in description: ' || r.description
    FROM facility_rules r
    WHERE r.rule_type = 'REEFER_DOCK_REQUIRED' AND r.rule_value NOT GLOB '*D[0-9]*'
    UNION ALL
    SELECT r.rule_id, r.facility_id,
           'heavy only above ' || r.rule_value || ' kg, but standard dock limits are '
           || ds.standard_dock_limits
    FROM facility_rules r
    JOIN dock_summary ds ON ds.facility_id = r.facility_id
    JOIN docks d ON d.facility_id = r.facility_id AND d.dock_type = 'STANDARD'
    WHERE r.rule_type = 'HEAVY_DOCK_REQUIRED_KG'
      AND d.max_vehicle_weight_kg < CAST(r.rule_value AS INTEGER)
    GROUP BY r.rule_id
    UNION ALL
    SELECT f.facility_id || ':REEFER', f.facility_id,
           ds.reefer_docks || ' reefer dock(s), no REEFER_DOCK_REQUIRED rule'
    FROM facilities f JOIN dock_summary ds ON ds.facility_id = f.facility_id
    WHERE NOT EXISTS (SELECT 1 FROM facility_rules r
                       WHERE r.facility_id = f.facility_id AND r.rule_type = 'REEFER_DOCK_REQUIRED')
    UNION ALL
    SELECT f.facility_id || ':HEAVY', f.facility_id,
           ds.heavy_docks || ' heavy dock(s), no HEAVY_DOCK_REQUIRED_KG rule'
    FROM facilities f JOIN dock_summary ds ON ds.facility_id = f.facility_id
    WHERE NOT EXISTS (SELECT 1 FROM facility_rules r
                       WHERE r.facility_id = f.facility_id AND r.rule_type = 'HEAVY_DOCK_REQUIRED_KG')
)
SELECT gap, facility_id, detail FROM gaps ORDER BY gap;
