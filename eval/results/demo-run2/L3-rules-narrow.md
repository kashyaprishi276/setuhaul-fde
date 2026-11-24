# L3-rules-narrow: Rules and compatibility narrow the choices (live model)

Level L3 · seed SHP1010, DRV010, SHP1016, THR006, DRV007, RULE003, RULE004 · clock snapshot
**Result:** PASS · calls {'extract': 2, 'choose': 4, 'word': 2} · tokens {'extract': {'input': 3828, 'output': 358}, 'choose': {'input': 5212, 'output': 189}, 'word': {'input': 1422, 'output': 177}}

**DRV010 (SCN-L3-DRV010)**: Frozen load, reaching 11:30. Which dock can take me?

- extracted: `{"shipment_hint": "frozen load", "eta_time": "11:30", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": "frozen load"}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Slots available at D5:
> 1. D5, start 12:00, reach the gate by 11:50
> 2. D5, start 13:00, reach the gate by 12:50
> 3. D5, start 14:00, reach the gate by 13:50
> Reply with 1, 2 or 3.

**DRV007 (THR006)**: Heavy trailer ETA 12:00. Original heavy-bay slot will be missed. What is next?

- extracted: `{"shipment_hint": "heavy trailer", "eta_time": "12:00", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": "heavy trailer"}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Pick a slot at dock D6:
> 1. Unloading starts 12:30, reach the gate by 12:20
> 2. Unloading starts 14:00, reach the gate by 13:50
> 3. Unloading starts 15:30, reach the gate by 15:20

