-- 002_seed_overrun_claims (decision register D11).
-- A live seed booking whose unload runs past its slot end (A13) also claims the next slot on the
-- same dock, when that slot is OPEN and unclaimed. Without this, the overrun slot could be offered
-- to another truck: one slot promised twice in practice (found by Track A: D4 12:00 after
-- SHP1009's 75-min APT1009 at 11:00). Where the next slot already belongs to another booking
-- (SHP1014 at D1 11:00 into SHP1017's D1 12:00) nothing is claimed: that is the planner's A13
-- conflict, reported by feasibility. One extra slot covers every seed case (longest overrun:
-- 75 min on a 60-min slot; D6's 90-min unloads fit its 90-min slots).
INSERT INTO slot_claims (claim_id, slot_id, shipment_id, claim_kind, claim_status,
                         appointment_id, seq, created_at, updated_at)
SELECT 'CLM-SEED-' || c.appointment_id || '-1', nxt.slot_id, c.shipment_id, 'BOOKING', 'ACTIVE',
       c.appointment_id, 1, c.created_at, c.updated_at
FROM slot_claims c
JOIN appointment_slots cur ON cur.slot_id = c.slot_id
JOIN shipments s ON s.shipment_id = c.shipment_id
JOIN appointment_slots nxt ON nxt.dock_id = cur.dock_id
     AND julianday(nxt.slot_start_ts) = julianday(cur.slot_end_ts)
WHERE c.claim_id LIKE 'CLM-SEED-%'
  AND c.claim_status = 'ACTIVE' AND c.seq = 0
  AND julianday(cur.slot_start_ts) + s.expected_unload_min / 1440.0 > julianday(cur.slot_end_ts)
  AND nxt.slot_status = 'OPEN'
  AND NOT EXISTS (SELECT 1 FROM slot_claims o WHERE o.slot_id = nxt.slot_id
                    AND o.claim_status = 'ACTIVE');
