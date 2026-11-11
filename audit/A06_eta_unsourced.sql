-- Issue: Driver-declared ETAs are recorded with no driver chat message on or before them. ETA012
--   (09:55) predates the only message that states it (MSG018, 10:02); ETA001 and ETA004 have no
--   thread at all. eta_updates holds only DRIVER_DECLARED rows (audit/profile.md), so there is no
--   warehouse or operations ETA to cross-check against.
-- Why it matters: An ETA nobody can trace back to what the driver said cannot be defended to the
--   driver or the warehouse. ETA source precedence (decision 3) cannot be tested on this data.
-- Decisions: 3
-- Seed IDs: ETA001, ETA002, ETA003, ETA004, ETA005, ETA012, MSG018, THR011, SHP1017
-- Severity: cosmetic
-- Impact: flag to client
-- Impact reason: the ETAs may come from phone calls or another channel; the client must say which.
-- Basis: interpretation
-- Basis note: no chat message is taken as "no traceable source"; a phone call would also explain it.
-- Expect: ETA001, ETA002, ETA003, ETA004, ETA005, ETA012
SELECT e.eta_update_id,
       e.shipment_id,
       e.declared_eta_ts,
       e.created_at,
       e.note,
       (SELECT MIN(m.message_ts)
          FROM chat_messages m
          JOIN chat_threads t ON t.thread_id = m.thread_id
         WHERE t.shipment_id = e.shipment_id AND m.sender_type = 'DRIVER') AS first_driver_message_ts
FROM eta_updates e
WHERE e.source_type = 'DRIVER_DECLARED'
  AND NOT EXISTS (
        SELECT 1
          FROM chat_messages m
          JOIN chat_threads t ON t.thread_id = m.thread_id
         WHERE t.shipment_id = e.shipment_id
           AND m.sender_type = 'DRIVER'
           AND julianday(m.message_ts) <= julianday(e.created_at))
ORDER BY e.eta_update_id;
