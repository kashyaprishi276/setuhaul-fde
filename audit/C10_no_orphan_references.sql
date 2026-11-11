-- Issue: Clean check. Every foreign-key value points at an existing row.
-- Why it matters: SQLite only enforces foreign keys when a connection turns them on, so the seed
--   could contain dangling references.
-- Expect: none
SELECT 'appointments.shipment_id ' || a.appointment_id AS orphan FROM appointments a
 WHERE NOT EXISTS (SELECT 1 FROM shipments s WHERE s.shipment_id = a.shipment_id)
UNION ALL SELECT 'appointments.slot_id ' || a.appointment_id FROM appointments a
 WHERE NOT EXISTS (SELECT 1 FROM appointment_slots sl WHERE sl.slot_id = a.slot_id)
UNION ALL SELECT 'appointments.replaced ' || a.appointment_id FROM appointments a
 WHERE a.replaced_appointment_id IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM appointments p WHERE p.appointment_id = a.replaced_appointment_id)
UNION ALL SELECT 'appointment_slots.dock_id ' || sl.slot_id FROM appointment_slots sl
 WHERE NOT EXISTS (SELECT 1 FROM docks d WHERE d.dock_id = sl.dock_id)
UNION ALL SELECT 'chat_messages.thread_id ' || m.chat_message_id FROM chat_messages m
 WHERE NOT EXISTS (SELECT 1 FROM chat_threads t WHERE t.thread_id = m.thread_id)
UNION ALL SELECT 'chat_threads.shipment_id ' || t.thread_id FROM chat_threads t
 WHERE t.shipment_id IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM shipments s WHERE s.shipment_id = t.shipment_id)
UNION ALL SELECT 'chat_threads.driver_id ' || t.thread_id FROM chat_threads t
 WHERE NOT EXISTS (SELECT 1 FROM drivers d WHERE d.driver_id = t.driver_id)
UNION ALL SELECT 'driver_exceptions.thread_id ' || x.exception_id FROM driver_exceptions x
 WHERE NOT EXISTS (SELECT 1 FROM chat_threads t WHERE t.thread_id = x.thread_id)
UNION ALL SELECT 'eta_updates.shipment_id ' || e.eta_update_id FROM eta_updates e
 WHERE NOT EXISTS (SELECT 1 FROM shipments s WHERE s.shipment_id = e.shipment_id)
UNION ALL SELECT 'facility_checkins.actual_dock_id ' || fc.checkin_id FROM facility_checkins fc
 WHERE fc.actual_dock_id IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM docks d WHERE d.dock_id = fc.actual_dock_id)
UNION ALL SELECT 'operational_messages.appointment_id ' || om.operational_message_id
  FROM operational_messages om
 WHERE om.appointment_id IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM appointments a WHERE a.appointment_id = om.appointment_id)
UNION ALL SELECT 'shipments.vehicle_id ' || s.shipment_id FROM shipments s
 WHERE NOT EXISTS (SELECT 1 FROM vehicles v WHERE v.vehicle_id = s.vehicle_id)
UNION ALL SELECT 'shipments.driver_id ' || s.shipment_id FROM shipments s
 WHERE NOT EXISTS (SELECT 1 FROM drivers d WHERE d.driver_id = s.driver_id)
UNION ALL SELECT 'dock_status_events.dock_id ' || e.dock_event_id FROM dock_status_events e
 WHERE NOT EXISTS (SELECT 1 FROM docks d WHERE d.dock_id = e.dock_id);
