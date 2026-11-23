# Deck outline: mentor presentation (Sat 28 Nov)

**Audience:** FDE Academy mentors judging against the brief's rubric (p. 9): framing and data audit,
conversation design, capacity integrity, failure and escalation, decision defence.
**Length:** 12 slides, about 12 minutes, plus the live demo. Every number comes from
`eval/results/*.json`; ⏳ means it gets filled in after the final run.
**The one sentence to leave them with:** *Code decides capacity; the AI only reads and writes
words. That's why it can't double-book, and we can prove it.*

| # | Slide | Message | Evidence |
|---|---|---|---|
| 1 | **Title** | SetuHaul late-truck service: correct when ten drivers want one dock | n/a |
| 2 | **The problem underneath** | Late drivers are the surface. Underneath, many trucks compete for a few compatible docks, and promises are already breaking | brief p. 1, p. 4; L4: five trucks, two noon slots |
| 3 | **What the data told us** (top 4) | Escalation to an address that doesn't exist; trucks on docks too weak for them; one slot confirmed twice for 3 days; **3 yard trucks with no usable booking at 10:15** | A22/A30, A15, A26, `baseline.json` |
| 4 | **Who decides what** | The agent decides nothing. The planner owns the rules; the driver's "yes" is required; a person takes no-slot cases | RAPID table, Problem Definition Sheet |
| 5 | **Architecture** | Five layers. The LLM only extracts, picks an allowed tool and words the reply. Times and docks in replies come from code (D8) | build-plan §2 diagram |
| 6 | **State model** | Shown ≠ held ≠ booked. One claim row per slot, with one active claim enforced by the DB. A 75-min unload claims 2 slots | state-model §1 diagram |
| 7 | **LIVE DEMO** | Two drivers race for the same noon slot. One gets it; the other hears why and gets new options. The board updates live | deployed URL; recorded backup |
| 8 | **Integrity proof** | ⏳ N concurrent attempts across 5 race types → **0 double bookings** | `integrity.json` |
| 9 | **Before vs after** | Baseline vs service run: yard trucks with an answer, turns to outcome, clarification questions, automation share, utilisation | `baseline.json` vs `metrics.json` ⏳ |
| 10 | **When nothing works** | The L6 reefer case: an urgent hand-off with a complete record, routed to a reachable owner or flagged to the ops queue, never "escalated" into the void | L6 transcript, `handoffs` |
| 11 | **Beyond the brief** | Scheduler: scored dispatch vs first-come (waiting, missed, changed promises) ⏳. Hindi/Hinglish extraction accuracy ⏳ (dedh baje, paune ek) | `scheduling.json`, `multilingual.json` |
| 12 | **What we need from SetuHaul, and what's next** | U2 priority, U3 night owner, U4 hold time, U5 the 21:00 rule, U14 turnover. Adoption: WhatsApp, numbered replies, own language, a pilot measuring chat vs calls. Roadmap (labelled): check-in nudges, voice notes | client-readout, I1/I3/I9 |

## Likely mentor questions, with short answers

| Question | Answer |
|---|---|
| "Why not let the LLM decide?" | Capacity is a structured decision (brief p. 3). The LLM's worst failure here is a badly worded message, never a bad booking |
| "SQLite won't scale." | The guarantee is the partial unique index plus `BEGIN IMMEDIATE`. On Postgres the same design is a unique partial index plus a serialisable transaction. The model carries over; the engine is incidental |
| "How did you choose 5 min / 10 min / 0 min?" | They're settings with stated reasons (D4–D6), and they're open questions for the planner. D4 is backed by data: at +10 min, every heavy load stops fitting |
| "First-come isn't fair." | Booking is first-confirm (provable). Offers protect scarce docks. The real priority policy is the client's call (U2), and the scheduler shows the trade-off |
| "What if the driver lies about the ETA?" | We plan against the late end of a confidence range. A gate-in overrides everything. No GPS exists (brief p. 1), and we say so |
| "Is the multilingual number real?" | 36 labelled messages, measured on the real model. Translations by the team; the set is small, and we say so |
