# L1-options-only: A driver only asks about options (live model)

Level L1 · seed THR011, SHP1017, DRV001 · clock snapshot
**Result:** PASS · calls {'extract': 2, 'choose': 3, 'word': 2} · tokens {'extract': {'input': 3865, 'output': 280}, 'choose': {'input': 4107, 'output': 306}, 'word': {'input': 1160, 'output': 146}}

**DRV001 (THR011)**: What slots are possible after 1 PM if I reach around 12:45?

- extracted: `{"eta_time": "12:45", "vague_time": true, "earliest_wanted": "13:00", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": null}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Slots available:
> 1. D1 – start 13:00, report by 13:15
> 2. D2 – start 13:00, report by 13:15
> 3. D3 – start 13:00, report by 13:15
> Reply with 1, 2 or 3.

- (soft) reply_contains 'reach the gate by' not met
**DRV001 (THR011)**: Anything later in the afternoon? I want to compare.

- extracted: `{"vague_time": true, "intent": "ASK_OPTIONS"}`
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Slots available today, please pick one:
> 1. D1 at 13:00, report by 13:15
> 2. D2 at 13:00, report by 13:15
> 3. D3 at 13:00, report by 13:15

