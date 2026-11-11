-- Issue: Not every time value is a full ISO-8601 timestamp with an offset. Facility hours are
--   bare HH:MM, rule validity is a bare date, and RULE005's value is a bare HH:MM. Every *_ts and
--   *_at column is uniform (YYYY-MM-DDTHH:MM:SS+05:30; see audit/profile.md, non-ISO = 0).
-- Why it matters: Opening hours and the 21:00 last-start rule must be compared with slot
--   timestamps. A bare "21:00" has no date or zone; it only means 21:00 in the facility timezone.
--   Note also that SQLite's date()/julianday() convert offset timestamps to UTC, so events before
--   05:30 local (e.g. 02:45 departures) fall on the previous UTC date.
-- Decisions: 4
-- Seed IDs: FAC-JAI-01, FAC-GGN-01, RULE001, RULE002, RULE003, RULE004, RULE005, RULE006
-- Severity: cosmetic
-- Impact: handle in code
-- Impact reason: combine HH:MM values with the slot date and facilities.timezone before comparing.
-- Basis: fact
-- Expect: FAC-GGN-01.close_time, FAC-GGN-01.open_time, FAC-JAI-01.close_time, FAC-JAI-01.open_time,
--   RULE001.effective_from, RULE002.effective_from, RULE003.effective_from,
--   RULE004.effective_from, RULE005.effective_from, RULE005.rule_value,
--   RULE006.effective_from
WITH iso(pattern) AS (
    SELECT '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]+05:30'
),
time_values(record, value) AS (
    SELECT facility_id || '.open_time', open_time FROM facilities
    UNION ALL SELECT facility_id || '.close_time', close_time FROM facilities
    UNION ALL SELECT rule_id || '.effective_from', effective_from FROM facility_rules
    UNION ALL SELECT rule_id || '.effective_to', effective_to FROM facility_rules
    UNION ALL SELECT rule_id || '.rule_value', rule_value FROM facility_rules
        WHERE rule_value GLOB '[0-9][0-9]:[0-9][0-9]'
)
SELECT record,
       value,
       CASE WHEN value GLOB '[0-9][0-9]:[0-9][0-9]' THEN 'time of day, no date or offset'
            WHEN value GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' THEN 'date only, no offset'
            ELSE 'other' END AS format
FROM time_values, iso
WHERE value IS NOT NULL AND value NOT GLOB iso.pattern
ORDER BY record;
