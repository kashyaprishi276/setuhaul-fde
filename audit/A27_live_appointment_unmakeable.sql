-- Issue: Live (CONFIRMED or PENDING) appointments that the truck can no longer complete inside
--   the slot: the earliest it can start (the later of slot start, arrival and 10:15) plus its
--   unload time ends after the slot. Arrival is gate-in if checked in, else the effective ETA.
-- Why it matters: Each of these slots is promised to a truck that will not use it as booked, so
--   the dock is both "taken" and idle. Some (APT1003, APT1004) have trucks waiting in the yard.
-- Decisions: 4, 9
-- Seed IDs: APT1003, APT1004, APT1005, APT1006, APT1007, APT1009, APT1014A, APT1015A, APT1017
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: re-check every shown or held option against arrival + unload at commit time.
-- Basis: interpretation
-- Basis note: judged at 10:15 (A01) using effective ETAs; APT1015A's ETA (18:30) is from the later
--   16:24 cluster.
-- Expect: APT1003, APT1004, APT1005, APT1006, APT1007, APT1009, APT1014A, APT1015A, APT1017
WITH asof(ts) AS (SELECT '2026-08-04T10:15:00+05:30'),  -- main-cluster end, derived in A01
timing AS (
    SELECT a.appointment_id, a.appointment_status, s.shipment_id, sl.slot_id,
           sl.slot_start_ts, sl.slot_end_ts, s.expected_unload_min,
           fc.gate_in_ts, v.effective_eta_ts,
           MAX(julianday(sl.slot_start_ts),
               julianday(COALESCE(fc.gate_in_ts, v.effective_eta_ts)),
               julianday(asof.ts)) AS earliest_start_jd
    FROM appointments a
    CROSS JOIN asof
    JOIN shipments s ON s.shipment_id = a.shipment_id
    JOIN appointment_slots sl ON sl.slot_id = a.slot_id
    JOIN v_latest_eta v ON v.shipment_id = s.shipment_id
    LEFT JOIN facility_checkins fc ON fc.shipment_id = s.shipment_id
    WHERE a.appointment_status IN ('PENDING_CONFIRMATION', 'CONFIRMED')
)
SELECT appointment_id,
       appointment_status,
       shipment_id,
       slot_id,
       substr(slot_start_ts, 12, 5) || '-' || substr(slot_end_ts, 12, 5) AS slot,
       COALESCE('gate-in ' || substr(gate_in_ts, 12, 5), 'ETA ' || substr(effective_eta_ts, 12, 5))
           AS arrival,
       expected_unload_min,
       CAST(round((earliest_start_jd + expected_unload_min / 1440.0
                   - julianday(slot_end_ts)) * 1440) AS INTEGER) AS minutes_past_slot_end
FROM timing
WHERE earliest_start_jd + expected_unload_min / 1440.0 > julianday(slot_end_ts) + 1e-9
ORDER BY appointment_id;
