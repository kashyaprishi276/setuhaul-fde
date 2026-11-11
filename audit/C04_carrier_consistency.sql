-- Issue: Clean check. Each shipment's driver and vehicle belong to the shipment's carrier.
-- Why it matters: A mismatch would mean the driver messaging us is not the one the plan expects.
-- Expect: none
SELECT s.shipment_id, s.carrier_id, d.carrier_id AS driver_carrier, v.carrier_id AS vehicle_carrier
FROM shipments s
JOIN drivers d ON d.driver_id = s.driver_id
JOIN vehicles v ON v.vehicle_id = s.vehicle_id
WHERE s.carrier_id <> d.carrier_id OR s.carrier_id <> v.carrier_id;
