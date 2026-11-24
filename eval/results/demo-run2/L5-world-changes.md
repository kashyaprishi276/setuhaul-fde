# L5-world-changes: The world changes mid-conversation (live model)

Level L5 · seed THR001, THR009, SHP1006, DRV006, SHP1005, APT1008, DEVT001 · clock snapshot
**Result:** FAIL · calls {'extract': 4, 'choose': 7, 'word': 5} · tokens {'extract': {'input': 8370, 'output': 665}, 'choose': {'input': 10034, 'output': 703}, 'word': {'input': 3389, 'output': 413}}

**DRV006 (THR001)**: Traffic after Shahpura. Reaching around 11:20. Any slot after 12?

- extracted: `{"eta_time": "11:20", "delay_reason": "TRAFFIC", "vague_time": true, "earliest_wanted": "12:00", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": null}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Slots available, reply with 1, 2 or 3:
> 1. D2, unloading starts 12:00, reach the gate by 11:50
> 2. D1, unloading starts 13:00, reach the gate by 12:50
> 3. D2, unloading starts 13:00, reach the gate by 12:50

**DRV006 (THR009)**: Traffic after Shahpura. Reaching around 11:20. Any slot after 12?


> **Agent** `[NEW]`: Slots available, reply with 1, 2 or 3:
> 1. D2, unloading starts 12:00, reach the gate by 11:50
> 2. D1, unloading starts 13:00, reach the gate by 12:50
> 3. D2, unloading starts 13:00, reach the gate by 12:50

**DRV006 (THR001)**: 1

- extracted: `{"intent": "CHOOSE_OPTION", "chosen_option": 1}`
- chose: `hold_option` {"option": 1}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: D2 at 12:00 is taken, as it no longer works for your truck. Please pick one:
> 1. D1, unloading starts 13:00, reach the gate by 12:50
> 2. D3, unloading starts 13:00, reach the gate by 12:50
> 3. D4, unloading starts 13:00, reach the gate by 12:50

**DRV006 (THR001)**: OK, the first one then.

- extracted: `{"intent": "CHOOSE_OPTION", "chosen_option": 1}`
- chose: `hold_option` {"option": 1}
- ⚠️ reply check: unsupplied time 12:50
- ⚠️ reply check: unsupplied time 12:50
- ⚠️ sent the deterministic template instead of the model's wording

> **Agent** `[HELD]`: Dock D1 at 13:00 is held for you until 10:20. Reply YES to book it.

**DRV006 (THR001)**: Yes book it.

- extracted: `{"intent": "CONFIRM"}`
- chose: `confirm_hold`
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Sorry, D1 at 13:00 is taken because your hold ran out. Pick one:
> 1. D1, 13:00, reach the gate by 12:50
> 2. D3, 13:00, reach the gate by 12:50
> 3. D4, 13:00, reach the gate by 12:50

- ❌ state: state OPTIONS_SHOWN not in ['IDENTIFIED']
