# Discovery script: SPIN interviews with SetuHaul

**Purpose:** turn the assumptions (AS) and unknowns (U) in `docs/problem-definition.md` into facts. There
are two interviews of about 25 minutes each: the **head of operations (HO)** and a **warehouse planner (PL)**,
ideally from Jaipur. Every question lists the IDs it resolves. The coverage table at the end checks that
nothing is missed.

## Ground rules

- **Do not mention the agent, the chat service or any fix before the N questions.** Start with how they
  work today.
- Aim to talk less than 30% of the time. After an important answer, hold the silence for three seconds
  before speaking.
- **Mirror** a loaded word by repeating it back as a question ("Chaos?"). Prompts are listed per interview.
- Ask about events, not opinions: "tell me about the last time…" works better than "do you think…".
- Bring audit evidence in only **after** they have answered in their own words. The point is to test our
  findings, not to win an argument.
- If they deflect (for example "is this secure?" or "who's liable?"), acknowledge it in one sentence, note
  it as an open question, and go back to the workflow.
- Log each answer against its ID straight after the call. A fact moves from [A]/[U] to [F] only when the
  person states it, or when a document or data they hand over shows it.

**Key-force IDs used below** (all [A] in the Key Forces box of the sheet):

| ID | Assumption |
|---|---|
| KF1 | Head of ops fears customer penalties |
| KF2 | Head of ops fears an AI pilot failing in public |
| KF3 | Head of ops wants to absorb spikes without adding coordinators |
| KF4 | Head of ops wants proof, not a demo |
| KF5 | Planner's fear of control: "a chatbot will give away my docks" |
| KF6 | Planner wants feasible arrivals and no overbooking |
| KF7 | Coordinators fear being replaced |
| KF8 | Coordinators fear messy hand-offs at night with half the facts |
| KF9 | Coordinators want fewer repeat chats and complete context on hand-off |
| KF10 | Drivers fear losing their place, unpaid waiting, and missing the next pickup |
| KF11 | Drivers want a quick, clear answer |
| KF12 | Customers fear stockouts and spoiled cold-chain goods |
| KF13 | Customers want a reliable revised arrival time |
| KF14 | Conflict: each driver wants the earliest slot, but the planner must ration |
| KF15 | Conflict: ops wants automation share, the planner wants control |
| KF16 | Conflict: customer priority vs first-come fairness (also U2) |
| KF17 | Conflict: holding a slot speeds the answer but blocks capacity (also U4) |

---

## Interview 1: Head of operations

**Opening (no pitch):** "Thanks for the time. I've read the brief and some of your data, but I haven't seen
how your team actually handles a late truck. Can I start there?"

### S: Situation (3)

| ID | Question | Resolves |
|---|---|---|
| HO-S1 | "Walk me through one late-driver case today, from the first message to a new confirmed slot. Who touches it, and roughly how long does each step take?" *Probe:* "And when a driver phones instead of messaging, who records the new ETA?" *Probe:* "Do drivers use WhatsApp, SMS or calls, in which languages, and do they send voice notes?" | AS1, AS5, U7, U9, U13 |
| HO-S2 | "Compare a normal day with a rain day. How many of these come in, and what else are your five coordinators doing at the same time?" | AS2, AS3, KF3 |
| HO-S3 | "When two late trucks want the same slot, who decides who gets it, and is that written down anywhere?" | U2, AS5, KF16 |

### P: Problem (4)

| ID | Question | Resolves |
|---|---|---|
| HO-P1 | "Where does this process break first on a spike day?" | KF3, KF8, AS1, AS2 |
| HO-P2 | "Tell me about the last evening case where a late load had no slot. Who picked it up?" *After they answer:* "In the data, the reefer case for SHP1015 was emailed to a night-shift address that bounced. Does that match what you'd expect at Jaipur?" | U3, KF8, KF12 |
| HO-P3 | "How often does a driver or customer come back to you because a promised slot didn't hold?" | KF1, KF10, KF13 |
| HO-P4 | "When a late truck is moved to a later slot, what do you hear from the driver and the carrier?" | KF10, KF11, KF14 |

### I: Implication (6)

| ID | Question | Resolves |
|---|---|---|
| HO-I1 | "What does one hour of a truck waiting at your dock cost you, and who pays it: you, the carrier or the driver?" | U1, U7, KF10 |
| HO-I2 | "When a delivery window is missed, what does the customer do: a penalty, a complaint, or moving volume elsewhere? Is cold chain different?" | U1, KF1, KF12, KF13 |
| HO-I3 | "If 30 drivers message in half an hour, what happens to the last ten? How long until they have an answer?" | AS1, AS2, U7, KF10 |
| HO-I4 | "If a chilled load sits overnight with nobody owning it, what's the exposure, and who would answer for it?" | U3, KF1, KF12 |
| HO-I5 | "What would it cost you if a promise to a key customer broke in a way the board heard about?" | KF2, KF1 |
| HO-I6 | "How do coordinators cope when a spike lands, or when a case reaches them at night half-finished? When their tools changed before, how did they take it?" | KF7, KF8, KF9 (second-hand) |

### N: Need-payoff (3)

| ID | Question | Resolves |
|---|---|---|
| HO-N1 | "If every late driver got either a confirmed slot or a named person within a few minutes, what would change for your coordinators and your customers?" | KF3, KF9, KF13 |
| HO-N2 | "What would you need to see before you trusted a system to book inside your rules: numbers, a test, a replay of a bad day? Which numbers?" | KF4, KF2, KF15, AS8 |
| HO-N3 | "Which decisions would you never let a system take, even if it were always right? Who should hold them?" | AS5, U11, KF15 |

### Mirroring prompts

| If they say… | Mirror | Listen for |
|---|---|---|
| "It's chaos when it rains." | "Chaos?" | Real volumes and handling times (AS1, AS2) |
| "The coordinators manage." | "They manage?" | Workarounds, overtime, fear of night hand-offs (KF8, KF7) |
| "The customer escalates." | "Escalates?" | Penalty terms and lost volume (U1, KF1) |
| "That's the planner's call." | "The planner's call?" | Who really holds the D (AS5, U2) |
| "We've tried tools before." | "Tried tools?" | A past failure that shapes their fear (KF2, KF4) |

### Close

"Can I check what I heard?" Read back the U-answers in one line each. Then ask for the data we can't get by
interview: two to four weeks of bookings, chat logs and gate times (AS3, AS6), and each facility's rule set
(AS7). Then ask: "Who else should I talk to: a coordinator, a driver, a key customer's receiving team?"

---

## Interview 2: Warehouse planner

**Opening (no pitch):** "I'm trying to understand how the dock schedule really works on the floor, not
how it looks in the system. Can you show me how you'd handle a late truck?"

### S: Situation (3)

| ID | Question | Resolves |
|---|---|---|
| PL-S1 | "When a slot changes, which screen do you book from? How do you know a slot is really free?" | U12, KF6 |
| PL-S2 | "Before you put a truck on a dock, what do you check: type, reefer, weight? Is a dock's weight limit for the load or for the loaded truck?" *Probe:* "How long from the gate to the dock, and before the next truck can back in? When a load needs 75 minutes on an hour slot, what happens to the next slot?" | U10, U14, U15, KF6 |
| PL-S3 | "When a coordinator or the chat assistant asks you to confirm a slot, how does the request reach you, and how fast do you usually answer?" | U4, KF17 |

### P: Problem (4)

| ID | Question | Resolves |
|---|---|---|
| PL-P1 | "When does the schedule say a slot is free but it isn't?" | U12, U6 |
| PL-P2 | "When a dock breaks down or runs at reduced capacity, what do you take out of the schedule, and how quickly does that show up?" | U6 |
| PL-P3 | "'No new unloading after 21:00': a truck gates in at 20:50 for a 20:00 slot. What do you do?" | U5 |
| PL-P4 | "In the data, D1 10:00 was confirmed to two trucks for almost three days. How could a booking get in twice? Are there other ways bookings get written?" *Frame it as a question about the system, never as blame.* | U8 |

### I: Implication (5)

| ID | Question | Resolves |
|---|---|---|
| PL-I1 | "When a request sits pending and nobody answers, what happens to that slot and to the trucks that wanted it?" | U4, KF17 |
| PL-I2 | "If a truck ends up on a dock that can't take its weight, what happens on the floor, and who answers for it?" | KF5 |
| PL-I3 | "The earlier chat assistant proposed D1 11:00 for SHP1014, a dock rated below that load (APT1014A). What would have happened if it had been confirmed?" | KF5 |
| PL-I4 | "When five late trucks want two noon slots, how long does sorting it out take, and what waits meanwhile?" | KF14, AS1, KF10 |
| PL-I5 | "When a driver misses a slot and loses their next pickup, does that come back to you, or to someone else?" | KF10, KF11 |

### N: Need-payoff (3)

| ID | Question | Resolves |
|---|---|---|
| PL-N1 | "If every booking were checked against your own rules before anyone saw it, and you could override any of them, which changes could go through without you, and which must you approve?" | U11, AS5, KF15, KF6 |
| PL-N2 | "What would a hand-off need to contain for you to decide a no-slot case in one go?" | KF8, KF9, U3 |
| PL-N3 | "What would make you stop trusting it on day one?" | KF5 |

### Mirroring prompts

| If they say… | Mirror | Listen for |
|---|---|---|
| "The screen is mostly right." | "Mostly right?" | Which view they trust, and where it lies (U12, A14) |
| "I fix it by hand." | "By hand?" | Unrecorded outages and capacity cuts (U6, A10, A11) |
| "A system shouldn't do that." | "Shouldn't?" | The exact boundary of their fear of control (KF5, U11) |
| "Nobody answered." | "Nobody?" | Pending requests and after-hours gaps (U4, U3) |
| "It depends on the load." | "Depends?" | Unwritten compatibility rules (A16, U10) |

### Close

Read back the rules they gave you (U5, U6, U10). Ask for a copy of any written dock or priority rules.
Ask: "Would you review the rule set before anything goes live?" This tests the planner's A on rules (AS5).

---

## Coverage

| Item | Questions | Note |
|---|---|---|
| U1 cost of waiting, missed windows | HO-I1, HO-I2 | |
| U2 priority policy | HO-S3 | Also KF16 |
| U3 after-hours owner | HO-P2, HO-I4, PL-N2 | Ask by facility. Jaipur has no night contact on file |
| U4 hold time, unanswered requests | PL-S3, PL-I1 | Also KF17 |
| U5 meaning of RULE005 | PL-P3 | |
| U6 capacity reduction | PL-P1, PL-P2 | |
| U7 baselines, detention hours | HO-S1, HO-I1, HO-I3 | Ask for gate-in to dock-in data at close |
| U8 past double-booking | PL-P4 | |
| U9 ETA channel | HO-S1 probe | |
| U10 dock weight limit | PL-S2 | |
| U11 planner veto | PL-N1, HO-N3 | |
| U12 booking from `v_slot_availability` | PL-S1, PL-P1 | |
| U13 driver channel, language, literacy | HO-S1 probe | **Second-hand.** Confirm with 3–5 driver calls (same as KF10) |
| U14 dock turnover, gate-to-dock time | PL-S2 probe | Ask per facility; Gurugram is a cross-dock |
| U15 loads longer than one slot | PL-S2 probe | SHP1005, SHP1009, SHP1014 |
| AS1 handling time | HO-S1, HO-P1, HO-I3, PL-I4 | Confirm with coordinator logs |
| AS2 coordinator availability | HO-S2, HO-P1, HO-I3 | Confirm by shadowing a shift |
| AS3 one message ≈ one exception | HO-S2 | Confirm with chat logs |
| AS5 RAPID roles | HO-S1, HO-S3, HO-N3, PL-N1, PL close | |
| AS6, AS7 data representative, rules typical | HO close (data request) | Not resolvable by interview |
| AS8 targets | HO-N2 | |
| KF1 penalties | HO-P3, HO-I2, HO-I4, HO-I5 | |
| KF2 public pilot failure | HO-I5, HO-N2 | |
| KF3 absorb spikes without hiring | HO-S2, HO-P1, HO-N1 | |
| KF4 proof, not demo | HO-N2 | |
| KF5 planner fear of control | PL-I2, PL-I3, PL-N3 | |
| KF6 planner agenda | PL-S1, PL-S2, PL-N1 | |
| KF7 coordinators fear replacement | HO-I6 | **Second-hand.** Ask coordinators directly, not in front of their manager |
| KF8 messy night hand-offs | HO-P1, HO-P2, HO-I6, PL-N2 | Second-hand |
| KF9 coordinator agenda | HO-I6, HO-N1, PL-N2 | Second-hand |
| KF10 driver fears | HO-P3, HO-P4, HO-I1, HO-I3, PL-I4, PL-I5 | **Second-hand.** Needs 3–5 driver calls |
| KF11 driver agenda | HO-P4, PL-I5 | Second-hand |
| KF12 customer fears | HO-P2, HO-I2, HO-I4 | **Second-hand.** Needs one key customer's receiving team |
| KF13 customer agenda | HO-P3, HO-I2, HO-N1 | Second-hand |
| KF14 earliest slot vs rationing | HO-P4, PL-I4 | |
| KF15 automation vs control | HO-N2, HO-N3, PL-N1 | Ask both people. The conflict only shows when their answers are compared |
| KF16 priority vs fairness | HO-S3 | Same as U2 |
| KF17 hold vs capacity | PL-S3, PL-I1 | Same as U4 |

**Limit.** These two interviews can only give second-hand answers on drivers, customers and coordinators.
Those key forces stay [A] until we speak to those people directly.
