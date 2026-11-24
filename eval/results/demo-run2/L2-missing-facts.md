# L2-missing-facts: The message misses key facts (live model)

Level L2 · seed THR003, SHP1013, DRV013, THR010, DRV004, SHP1004, SHP1020 · clock snapshot
**Result:** FAIL · calls {'extract': 6, 'choose': 8, 'word': 6} · tokens {'extract': {'input': 12098, 'output': 1185}, 'choose': {'input': 10811, 'output': 748}, 'word': {'input': 4034, 'output': 475}}

**DRV013 (THR003)**: I am late by one hour.

- extracted: `{"delay_minutes": 60, "vague_time": true, "intent": "REPORT_DELAY"}`
- chose: `identify_shipment` {"hint": null}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Choose a slot, reply with the number:
> 1. D2, unloading starts 12:00, reach the gate by 11:50
> 2. D1, unloading starts 13:00, reach the gate by 12:50
> 3. D2, unloading starts 13:00, reach the gate by 12:50

- ❌ state: state OPTIONS_SHOWN not in ['IDENTIFIED']
- (soft) reply_contains '?' not met
**DRV013 (THR003)**: I will reach the gate by 11:00.

- extracted: `{"eta_time": "11:00", "intent": "REPORT_DELAY"}`
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Pick a slot (reply 1, 2 or 3):
> 1. D2, starts 11:00, reach the gate by 11:00
> 2. D2, starts 12:00, reach the gate by 11:50
> 3. D1, starts 13:00, reach the gate by 12:50

**DRV013 (THR003)**: 1

- extracted: `{"intent": "CHOOSE_OPTION", "chosen_option": 1}`
- chose: `hold_option` {"option": 1}

> **Agent** `[HELD]`: Slot held at dock D2, unloading starts 11:00. Please reach the gate by 11:00.
> This hold expires at 10:20. Confirm before then to keep it.

**DRV013 (THR003)**: Yes, book it.

- extracted: `{"intent": "CONFIRM"}`
- chose: `confirm_hold`

> **Agent** `[CONFIRMED]`: Your slot is confirmed at dock D2.
> Please reach the gate by 11:00.
> Unloading starts 11:10.

- (soft) reply_contains 'Reach the gate by' not met
**DRV004 (THR010)**: I will be late by 45 minutes.

- extracted: `{"delay_minutes": 45, "vague_time": true, "intent": "REPORT_DELAY"}`
- chose: `identify_shipment` {"hint": null}

> **Agent** `[NEW]`: Which shipment are you driving? Reply 1 or 2:
> 1. SHP1004, SetuHaul Jaipur Distribution Centre, ETA 09:20
> 2. SHP1020, SetuHaul Jaipur Distribution Centre, ETA 18:00

**DRV004 (THR010)**: The first one, I'm already in the yard.

- extracted: `{"intent": "CHOOSE_OPTION", "chosen_option": 1}`
- chose: `identify_shipment` {"hint": "SHP1004"}
- chose: `search_options`

> **Agent** `[OPTIONS_SHOWN]`: Choose your dock (reply 1, 2 or 3):
> 1. D1, unloading starts 13:00, reach the gate by 12:50
> 2. D2, unloading starts 13:00, reach the gate by 12:50
> 3. D3, unloading starts 13:00, reach the gate by 12:50

- ❌ state: state OPTIONS_SHOWN not in ['IDENTIFIED']
