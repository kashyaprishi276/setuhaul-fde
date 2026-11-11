-- Issue: Clean check. Within each thread, message IDs follow message time (A21 shows they do
--   not across threads).
-- Why it matters: Confirms that the per-thread history can be read in ID order today, while
--   cross-thread order must come from timestamps.
-- Expect: none
SELECT a.chat_message_id, b.chat_message_id AS later_id_earlier_time, a.thread_id
FROM chat_messages a
JOIN chat_messages b
  ON a.thread_id = b.thread_id
 AND a.chat_message_id < b.chat_message_id
 AND julianday(a.message_ts) > julianday(b.message_ts);
