-- Issue: Low-confidence, inferred ETAs are stored as the shipment's latest ETA. SHP1013's driver
--   said only "I am late by one hour" (MSG005: no extracted ETA, flagged for human review), yet
--   11:00 was written to eta_updates, driver_exceptions and shipments.latest_eta_ts. SHP1017's
--   driver gave a range (12:30-13:00) that was stored as the point 12:45.
-- Why it matters: Downstream code sees a precise ETA and cannot tell it was a guess. A slot
--   chosen on a guessed ETA is a promise the data does not support.
-- Decisions: 1, 3
-- Seed IDs: SHP1013, MSG005, ETA008, EXC003, SHP1017, ETA012, MSG018
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: keep confidence and range with the ETA and ask before acting on a LOW one.
-- Basis: fact
-- Expect: ETA008, ETA012
SELECT e.eta_update_id,
       e.shipment_id,
       e.declared_eta_ts,
       e.confidence_code,
       e.note,
       s.latest_eta_ts AS shipment_latest_eta,
       (SELECT group_concat(x.exception_id || '=' || COALESCE(x.declared_eta_ts, 'NULL'), '; ')
          FROM driver_exceptions x WHERE x.shipment_id = e.shipment_id) AS exception_etas,
       (SELECT group_concat(m.chat_message_id || ' "' || m.message_text || '" extracted='
                            || COALESCE(m.extracted_eta_ts, 'NULL')
                            || ' review=' || m.requires_human_review, '; ')
          FROM chat_messages m JOIN chat_threads t ON t.thread_id = m.thread_id
         WHERE t.shipment_id = e.shipment_id AND m.sender_type = 'DRIVER') AS driver_said
FROM eta_updates e
JOIN shipments s ON s.shipment_id = e.shipment_id
WHERE e.confidence_code = 'LOW'
  AND s.latest_eta_ts = e.declared_eta_ts
ORDER BY e.eta_update_id;
