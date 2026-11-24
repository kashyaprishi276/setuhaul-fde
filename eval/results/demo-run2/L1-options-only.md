# L1-options-only: A driver only asks about options (live model)

Level L1 · seed THR011, SHP1017, DRV001 · clock snapshot
**Result:** PASS · calls {'extract': 2, 'choose': 3, 'word': 2} · tokens {'extract': {'input': 3922, 'output': 402}, 'choose': {'input': 4107, 'output': 352}, 'word': {'input': 1398, 'output': 331}}

**DRV001 (THR011)**: What slots are possible after 1 PM if I reach around 12:45?

- extracted: `{"eta_time": "12:45", "vague_time": true, "earliest_wanted": "13:00", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": null}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: 1. D1: start 13:00, reach the gate by 13:15
> 2. D2: start 13:00, reach the gate by 13:15
> 3. D3: start 13:00, reach the gate by 13:15
> Reply 1, 2 or 3 to choose.

**DRV001 (THR011)**: Anything later in the afternoon? I want to compare.

- extracted: `{"intent": "ASK_OPTIONS"}`
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Pick a dock slot (reply 1, 2 or 3):
> 1. D1, unloading starts 13:00, reach the gate by 13:15
> 2. D2, unloading starts 13:00, reach the gate by 13:15
> 3. D3, unloading starts 13:00, reach the gate by 13:15

