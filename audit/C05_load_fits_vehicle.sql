-- Issue: Clean check. Each load fits its vehicle: weight within capacity, refrigeration when the
--   load needs it, and the vehicle type's usual dock matches the shipment's required dock type.
-- Why it matters: If the truck itself were wrong, no dock choice could make the booking valid.
-- Expect: none
SELECT s.shipment_id, s.load_weight_kg, v.capacity_kg, s.temperature_control_required,
       v.refrigeration_capable, s.required_dock_type, vt.typical_dock_type
FROM shipments s
JOIN vehicles v ON v.vehicle_id = s.vehicle_id
JOIN vehicle_types vt ON vt.vehicle_type_code = v.vehicle_type_code
WHERE s.load_weight_kg > v.capacity_kg
   OR (s.temperature_control_required = 1 AND v.refrigeration_capable = 0)
   OR (s.required_dock_type <> 'ANY' AND vt.typical_dock_type NOT IN ('ANY', s.required_dock_type));
