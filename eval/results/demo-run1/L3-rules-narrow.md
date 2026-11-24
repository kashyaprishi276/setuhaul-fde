# L3-rules-narrow: Rules and compatibility narrow the choices (live model)

Level L3 · seed SHP1010, DRV010, SHP1016, THR006, DRV007, RULE003, RULE004 · clock snapshot
**Result:** FAIL · calls {'extract': 2, 'choose': 3, 'word': 2} · tokens {'extract': {'input': 3778, 'output': 414}, 'choose': {'input': 3795, 'output': 147}, 'word': {'input': 1179, 'output': 155}}

**DRV010 (SCN-L3-DRV010)**: Frozen load, reaching 11:30. Which dock can take me?

- extracted: `{"shipment_hint": "Frozen load", "eta_time": "11:30", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": "Frozen load"}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Slots at dock D5, reply with 1, 2 or 3:
> 1. D5 at 12:00, report by 11:50
> 2. D5 at 13:00, report by 12:50
> 3. D5 at 14:00, report by 13:50

**DRV007 (THR006)**: Heavy trailer ETA 12:00. Original heavy-bay slot will be missed. What is next?

- extracted: `{"eta_time": "12:00", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": null}

> **Agent** `[NEW]`: Which shipment are you bringing to SetuHaul Jaipur Distribution Centre?
> 1. SHP1007 – ETA 09:50
> 2. SHP1016 – ETA 12:00
> Reply 1 or 2.

- ❌ state: state NEW not in ['OPTIONS_SHOWN', 'ESCALATED']
