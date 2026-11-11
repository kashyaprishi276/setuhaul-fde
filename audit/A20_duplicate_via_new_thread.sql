-- Issue: A messaging retry of MSG001 arrived 62 seconds later as MSG015 with a different
--   external_message_id (wa-9009 vs wa-9001) and opened a second thread (THR009). Both threads are
--   still OPEN. Its exception EXC009 reuses EXC001's dedupe_key; nothing enforces that key.
-- Why it matters: Deduplicating on the channel's message id would miss this retry, and two open
--   threads for one delay can each go on to book a slot.
-- Decisions: 9
-- Seed IDs: MSG001, MSG015, THR001, THR009, EXC001, EXC009, DRV006, SHP1006
-- Severity: wrong promise
-- Impact: handle in code
-- Impact reason: idempotency must key on sender + content + time window, not only the channel id.
-- Basis: fact
-- Expect: MSG015
SELECT dup.chat_message_id AS duplicate_message,
       orig.chat_message_id AS original_message,
       CAST(round((julianday(dup.message_ts) - julianday(orig.message_ts)) * 86400) AS INTEGER)
           AS seconds_apart,
       orig.external_message_id AS original_external_id,
       dup.external_message_id AS duplicate_external_id,
       dup.is_duplicate,
       orig.thread_id || ':' || tor.thread_status AS original_thread,
       dup.thread_id || ':' || td.thread_status AS duplicate_thread,
       (SELECT group_concat(x.exception_id || ':' || x.exception_status || ':' || x.dedupe_key, '; ')
          FROM driver_exceptions x WHERE x.thread_id IN (orig.thread_id, dup.thread_id))
           AS exceptions
FROM chat_messages dup
JOIN chat_messages orig
  ON orig.sender_reference = dup.sender_reference
 AND orig.message_text = dup.message_text
 AND julianday(orig.message_ts) < julianday(dup.message_ts)
JOIN chat_threads tor ON tor.thread_id = orig.thread_id
JOIN chat_threads td ON td.thread_id = dup.thread_id
WHERE dup.sender_type = 'DRIVER'
ORDER BY dup.chat_message_id;
