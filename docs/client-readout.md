# Late-truck rebooking service: readout for SetuHaul operations

**For:** the head of operations and the Jaipur warehouse planner
**From:** the FDE team (Rishi, Aakash) · **Date:** 28 Nov 2026 · **Status:** DRAFT. Every number
comes from a committed result file in `eval/results/`.

---

## What it does

A driver who is running late messages SetuHaul, the way they would message a coordinator today.
The service:
1. **Works out which delivery the driver means** from our own records. It asks the driver only
   for what we can't know: when they'll really arrive, and when they must leave.
2. **Finds the dock slots that will genuinely work** for that truck. The slot must be:
   - the right dock type
   - within the dock's weight limit
   - on a dock that isn't broken down or under maintenance
   - long enough for the unload
   - within your opening hours and your 21:00 rule
3. **Shows the driver up to three options.** When the driver picks one, it is held for them for
   5 minutes. When they say yes, it is booked, and they're told *"Reach the gate by 11:50.
   Unloading starts 12:00."*
4. **Hands the case to a person when there is no safe answer**, with everything that person needs
   to decide in one go.

**Drivers can speak instead of type.** In English, Hindi or Hinglish, the driver holds a button and
talks. They see the words and can correct them before sending, and the reply is read aloud. The spoken
words go through exactly the same checks as typed ones, and a booking still needs the driver's "yes".
Today this works in the Chrome browser chat. Voice notes on WhatsApp are the next step, not built yet.

## What you can rely on

- **One slot, one truck. Always.** Two drivers can see the same free slot, but only one can book
   it. We tested this by having up to 50 simulated drivers grab the same slot at the same moment,
   over and over: **0 double bookings in 335 concurrent attempts.** The rule is enforced by the database
   itself, not by the chat assistant.
- **The chat assistant can't give away a dock.** The AI only reads the driver's message and words
   the replies. Every check on capacity, compatibility, weight, hours and priority is done by
   ordinary code, against rules you sign off. Every time and dock number in a reply comes from
   that code.
- **Every option is checked twice:** once when it's shown, and again at the moment of booking. If
   a dock broke down in between, the driver is told why and gets new options.
- **Nothing is booked without the driver's "yes".** Asking what's free never books anything.

## The rules it applies today (please confirm or change)

| Situation | What the service does now | Your call |
|---|---|---|
| Two late trucks want the same slot | **Whoever confirms first gets it.** It doesn't offer a reefer or heavy-dock slot to a truck that has a normal-dock option, so trucks with no alternative keep their only choices | Is first-come right, or should some customers or loads come first? (U2) |
| How long a driver can think | A chosen slot is held for **5 minutes**, then released | Longer or shorter? (U4) |
| A truck can only start after 21:00, or would finish after 22:00 | **Never booked automatically.** It goes to a person, with the options that need approval | Who approves, and by when? (U5) |
| No slot works today | Goes to a person, with a recommended next step. **Chilled or frozen loads are marked urgent** | Who owns these cases after 18:00? (U3) |
| A load needs longer than one slot (e.g. 75 min on a 60-min slot) | Books the next slot on the same dock too, but only if it's free | Is that how you want long unloads handled? (U15) |
| Time between trucks on a dock | **0 minutes** assumed: your slot grid has no gaps | What's the real figure? (U14) |
| Gate to dock | **10 minutes** assumed; drivers are told when to reach the gate | What's the real figure? (U14) |

## What we found in your data (top 4; full list in the audit)

1. **When nothing can be done, nobody is told.** The one evening refrigerated case was "escalated"
   to an email address that doesn't exist. Jaipur has no night contact on file at all.
2. **Trucks are booked onto docks that can't take them.** Two loads are heavier than their dock's
   limit. One of those was proposed by the previous chat assistant.
3. **At 10:15, all three trucks waiting in your yard have no booking they can still meet.**
   SHP1003, SHP1004 and SHP1005 were all booked for 09:00 and have already waited 115, 50 and
   70 minutes. Yet only 8 of the 56 usable slots left today are booked.
4. **Your "available slots" view shows 17 slots that can't actually be used.** Some are in the
   past, some have already started, and some are on a broken dock. We don't use it.

## Results from the test run

The conversation results come from 6 scripted scenarios (13 driver conversations) replayed
through the real booking code with a scripted language model, then once more with the live model.

| Measure | Target | Result |
|---|---|---|
| Double bookings (5 kinds of concurrent race, 335 runs) | 0 | **0** |
| Bookings that break a dock, weight, hours or outage rule (re-checked after the run) | 0 | **0 of 2**. The previous assistant's proposals: **1 of 2** (APT1014A: overweight, and it overruns into the next truck's slot) |
| No-slot cases handed to a reachable person (or the flagged ops queue) with a complete record | 100% | **1 of 1** (the evening reefer case, marked urgent) |
| Clarifying questions per conversation | median ≤ 2, none about facts we hold | **median 0, max 2** (the max is asking which of a driver's two deliveries they mean) |
| Driver messages to a usable answer (median) | ≤ 4 | **2** |
| Cases resolved without a coordinator, of those that could be | 100% | **9 of 9**. The 10th (no slot) went to a person, as it should |
| Message understanding accuracy: English / Hindi / Hinglish (12 real driver messages from your data, each written in all 3 languages: 174 facts) | reported | **98.9%** overall: English **100%**, Hindi **98.3%**, Hinglish **98.3%**. The one real miss: "paune ek baje tak" ("by quarter to one") was not flagged as a vague time. Counted strictly on the model's raw text it is 96.0%: the other 5 misses were 12-hour times ("06:30" said at 16:24) that the service turns into 18:30 itself |
| The same scenarios with the live language model | reported | **4 of 6** scenarios end in the expected outcome. In the other 2, the model took a valid shorter route (it searched straight away on "late by one hour" instead of asking first). **0** rule breaks, **0** double bookings, **0** model outages. The reply check stopped 2 replies before they were sent: one was re-worded, the other was replaced by the safe fixed wording. No unchecked time or dock reached a driver |
| Facility schedule: suggested order vs first-come (waiting, missed slots, changed promises) | reported | Jaipur at 10:15, 16 trucks to place: suggested order **1005 min waiting, 11 missed, 8 changed** vs first-come **510 min, 13 missed, 11 changed**. On our assumed weights, first-come scores lower (1860 vs 2145): the suggested order keeps more promises but makes trucks already in the yard wait longer. Across our 3 test cases, first-come scores lower in 2 (Jaipur; 5 trucks chasing nearby slots: 525 vs 535) and ties in 1. **This is a trade-off for your planner, not a win for either rule:** the weights are ours until you set them (U1, U2). Proposal only, never booked |

## Limits: what this does not do

- It doesn't track trucks. With no GPS, an arrival time is only as good as the driver's word.
  We plan against the late end of what they say.
- It doesn't decide penalties, compensation or customer promises. Those stay with your team.
- Voice works in the browser demo only, in English, Hindi and Hinglish. WhatsApp voice notes and other
  languages (Punjabi, Marathi) need a pilot and a native-speaker check first.
- It doesn't create capacity. It won't book tomorrow's slots or open a dock after hours on its own.
- It was tested on one day's snapshot of 2 facilities and 21 shipments. Before going live, it
  should be replayed on 2–4 weeks of real data.

## Open risks

| Risk | What we did | What we need from you |
|---|---|---|
| No after-hours owner at Jaipur | Night cases go to the operations queue, flagged | A named night contact per facility (U3) |
| Drivers keep phoning | WhatsApp-style chat, numbered replies, the driver's own language, a person always one message away | A pilot with one carrier, measuring the chat-vs-call share |
| Our assumed timings are wrong | All of them are settings, changed in one place | The real turnover and gate-to-dock times (U14) |

## Questions for you

U2 priority policy · U3 the after-hours owner · U4 hold time · U5 the meaning of the 21:00 rule ·
U13 how drivers reach you (WhatsApp, calls, language, voice notes) · U14 turnover and
gate-to-dock time · U15 long unloads. The exact wording is in our Problem Definition Sheet.
