-- Issue: Appointments were booked before the slot they occupy and the shipment they serve
--   existed. Slots and shipments all carry created_at 2026-08-01 12:00; these appointments carry
--   booked_at between 10:00 and 11:50 the same morning.
-- Why it matters: The audit trail cannot prove the order in which things happened, so it cannot
--   be used to replay "who held the slot first" in a dispute or a concurrency proof.
-- Decisions: 6, 13
-- Seed IDs: APT1001, APT1002, APT1003, APT1004, APT1005, APT1006, APT1007, APT1008, APT1009,
--   APT1010, APT1011, APT1012A
-- Severity: cosmetic
-- Impact: seed artifact
-- Impact reason: created_at looks like a bulk-load time stamped on every slot and shipment, not
--   a real creation time.
-- Basis: fact
-- Expect: APT1001, APT1002, APT1003, APT1004, APT1005, APT1006, APT1007, APT1008, APT1009, APT1010,
--   APT1011, APT1012A
SELECT a.appointment_id,
       a.booked_at,
       sl.slot_id,
       sl.created_at AS slot_created_at,
       s.shipment_id,
       s.created_at AS shipment_created_at
FROM appointments a
JOIN appointment_slots sl ON sl.slot_id = a.slot_id
JOIN shipments s ON s.shipment_id = a.shipment_id
WHERE julianday(a.booked_at) < julianday(sl.created_at)
   OR julianday(a.booked_at) < julianday(s.created_at)
ORDER BY a.appointment_id;
