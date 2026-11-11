-- Issue: v_latest_eta reports the wrong ETA or the wrong source. (a) SHP1002, SHP1009, SHP1010 and
--   SHP1011 have latest_eta_ts different from original_eta_ts but no eta_updates row, so the view
--   labels a changed ETA as ORIGINAL_PLAN with HIGH confidence. (b) SHP1004 gated in at 09:25 but
--   the view still gives the driver's 09:20 estimate: an actual arrival never overrides an ETA.
-- Why it matters: Feasibility and priority read the ETA. A mislabelled source hides who changed
--   it; ignoring gate-in means a truck already in the yard is treated as still on the road.
-- Decisions: 3
-- Seed IDs: SHP1002, SHP1004, SHP1009, SHP1010, SHP1011, ETA003, CHK1004
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: derive the effective ETA ourselves (gate-in first, then the latest dated source).
-- Basis: fact
-- Expect: SHP1002, SHP1004, SHP1009, SHP1010, SHP1011
SELECT v.shipment_id,
       CASE WHEN fc.gate_in_ts IS NOT NULL AND v.effective_eta_ts <> fc.gate_in_ts
                 AND (v.eta_source <> 'ORIGINAL_PLAN' OR v.effective_eta_ts = v.original_eta_ts)
            THEN 'gate-in ignored'
            WHEN fc.gate_in_ts IS NOT NULL AND v.effective_eta_ts <> fc.gate_in_ts
            THEN 'gate-in ignored; source mislabelled'
            ELSE 'source mislabelled' END AS problem,
       v.original_eta_ts,
       s.latest_eta_ts,
       v.effective_eta_ts,
       v.eta_source,
       v.eta_confidence,
       fc.gate_in_ts
FROM v_latest_eta v
JOIN shipments s ON s.shipment_id = v.shipment_id
LEFT JOIN facility_checkins fc ON fc.shipment_id = v.shipment_id
WHERE (v.eta_source = 'ORIGINAL_PLAN' AND v.effective_eta_ts <> v.original_eta_ts)
   OR (fc.gate_in_ts IS NOT NULL AND v.effective_eta_ts <> fc.gate_in_ts)
ORDER BY v.shipment_id;
