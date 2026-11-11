-- Issue: Clean check. Where a row names both a driver and a shipment, the driver is the
--   shipment's driver: chat threads, driver exceptions (and their thread) and ETA updates.
-- Why it matters: A thread linked to someone else's shipment would leak or change another
--   driver's booking.
-- Expect: none
SELECT 'chat_threads ' || t.thread_id AS mismatch FROM chat_threads t
  JOIN shipments s ON s.shipment_id = t.shipment_id WHERE t.driver_id <> s.driver_id
UNION ALL SELECT 'driver_exceptions ' || x.exception_id FROM driver_exceptions x
  JOIN shipments s ON s.shipment_id = x.shipment_id WHERE x.driver_id <> s.driver_id
UNION ALL SELECT 'driver_exceptions.thread ' || x.exception_id FROM driver_exceptions x
  JOIN chat_threads t ON t.thread_id = x.thread_id
 WHERE x.driver_id <> t.driver_id
    OR (x.shipment_id IS NOT NULL AND t.shipment_id IS NOT NULL AND x.shipment_id <> t.shipment_id)
UNION ALL SELECT 'eta_updates ' || e.eta_update_id FROM eta_updates e
  JOIN shipments s ON s.shipment_id = e.shipment_id
 WHERE e.reported_by_driver_id IS NOT NULL AND e.reported_by_driver_id <> s.driver_id
UNION ALL SELECT 'chat_messages ' || m.chat_message_id FROM chat_messages m
  JOIN chat_threads t ON t.thread_id = m.thread_id
 WHERE m.sender_type = 'DRIVER' AND m.sender_reference <> t.driver_id;
