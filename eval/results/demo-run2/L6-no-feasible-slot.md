# L6-no-feasible-slot: No feasible slot exists (live model)

Level L6 · seed SHP1015, THR005, DRV015, OM004, DEVT002, RULE003 · clock evening
**Result:** PASS · calls {'extract': 1, 'choose': 2, 'word': 1} · tokens {'extract': {'input': 1980, 'output': 148}, 'choose': {'input': 2634, 'output': 79}, 'word': {'input': 589, 'output': 48}}

**DRV015 (THR005)**: Evening traffic. ETA 6:30. Can the reefer unload tonight?

- extracted: `{"shipment_hint": "reefer", "eta_time": "06:30", "delay_reason": "TRAFFIC", "intent": "ASK_OPTIONS"}`
- chose: `identify_shipment` {"hint": "reefer"}
- chose: `search_options`

> **Agent** `[ESCALATED]`: Your case has been escalated urgently to Anita Joshi (shift manager).
> Anita Joshi (shift manager) will contact you directly.

- (soft) reply_contains 'has your case' not met
