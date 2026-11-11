-- Issue: RULE005 says no new unloading may start after 21:00 without manual approval, but the
--   Jaipur schedule has OPEN slots that start at 21:00 or run past it (D6 20:00-21:30). A truck
--   that arrives even a minute late into one of them, inside the 30-minute check-in grace, would
--   start after 21:00.
-- Why it matters: Offering these slots to a late truck promises an unload the facility's own
--   rule forbids. When only these slots remain the case needs human approval (decision 12).
-- Decisions: 4, 12
-- Seed IDs: RULE005, SLOT-JAI-014, SLOT-JAI-028, SLOT-JAI-042, SLOT-JAI-056, SLOT-JAI-079
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: apply RULE005 to the expected start time (max of slot start and arrival), and
--   route any later start to manual approval.
-- Basis: interpretation
-- Basis note: "after 21:00" is read as a start strictly later than 21:00 local; a slot is at risk
--   when any part of it lies after 21:00.
-- Expect: SLOT-JAI-014, SLOT-JAI-028, SLOT-JAI-042, SLOT-JAI-056, SLOT-JAI-079
SELECT sl.slot_id,
       d.dock_code,
       sl.slot_start_ts,
       sl.slot_end_ts,
       r.rule_id,
       r.rule_value AS last_new_start,
       f.checkin_grace_min
FROM appointment_slots sl
JOIN docks d ON d.dock_id = sl.dock_id
JOIN facilities f ON f.facility_id = sl.facility_id
JOIN facility_rules r
  ON r.facility_id = sl.facility_id
 AND r.rule_type = 'LAST_NEW_START_TIME'
 AND r.active_flag = 1
WHERE sl.slot_status = 'OPEN'
  AND substr(sl.slot_end_ts, 12, 5) > r.rule_value   -- local HH:MM; all slots share +05:30 (A02)
ORDER BY sl.slot_id;
