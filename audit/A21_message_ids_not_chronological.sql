-- Issue: chat_message_id order does not follow message_ts. Each row is a message whose timestamp
--   is earlier than the message with the previous ID: e.g. MSG012 (08:22) comes right after
--   MSG011 (09:39), and MSG016 (09:31) right after MSG015 (09:35). IDs run in order within each
--   thread but are numbered thread by thread, not in arrival order.
-- Why it matters: Replaying or picking "the latest message" by ID gives the wrong order across
--   threads. Out-of-order arrival is normal on chat channels, so order must come from timestamps.
-- Decisions: 9
-- Seed IDs: MSG002, MSG003, MSG004, MSG005, MSG010, MSG011, MSG012, MSG015, MSG016
-- Severity: cosmetic
-- Impact: handle in code
-- Impact reason: order by message_ts with the id only as a tie-breaker.
-- Basis: fact
-- Expect: MSG003, MSG005, MSG011, MSG012, MSG016
WITH by_id AS (
    SELECT chat_message_id, thread_id, message_ts,
           LAG(chat_message_id) OVER (ORDER BY chat_message_id) AS previous_id,
           LAG(message_ts) OVER (ORDER BY chat_message_id) AS previous_ts,
           LAG(thread_id) OVER (ORDER BY chat_message_id) AS previous_thread
    FROM chat_messages
)
SELECT chat_message_id, thread_id, message_ts, previous_id, previous_thread, previous_ts
FROM by_id
WHERE julianday(message_ts) < julianday(previous_ts)
ORDER BY chat_message_id;
