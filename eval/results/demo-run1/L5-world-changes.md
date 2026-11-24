# L5-world-changes: The world changes mid-conversation (live model)

Level L5 · seed THR001, THR009, SHP1006, DRV006, SHP1005, APT1008, DEVT001 · clock snapshot
**Result:** FAIL · calls {'extract': 1, 'choose': 1, 'word': 1} · tokens {'extract': {'input': 1966, 'output': 148}, 'choose': {'input': 1226, 'output': 77}, 'word': {'input': 587, 'output': 93}}

**DRV006 (THR001)**: Traffic after Shahpura. Reaching around 11:20. Any slot after 12?

- extracted: `{"eta_time": "11:20", "delay_reason": "TRAFFIC", "vague_time": true, "earliest_wanted": "12:00", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": null}

> **Agent** `[NEW]`: Which shipment are you on? Reply 1 or 2:
> 1. SHP1006 – SetuHaul Jaipur Distribution Centre, ETA 11:20
> 2. SHP1021 – SetuHaul Gurugram Cross-Dock, ETA 14:00

- ❌ state: state NEW not in ['OPTIONS_SHOWN']
- ❌ min_options: fewer than 2 options shown
**DRV006 (THR009)**: Traffic after Shahpura. Reaching around 11:20. Any slot after 12?


> **Agent** `[NEW]`: Which shipment are you on? Reply 1 or 2:
> 1. SHP1006 – SetuHaul Jaipur Distribution Centre, ETA 11:20
> 2. SHP1021 – SetuHaul Gurugram Cross-Dock, ETA 14:00

- ❌ error: AssertionError: outage: THR001 has no option 1
