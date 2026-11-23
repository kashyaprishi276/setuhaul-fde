# Problem Definition Sheet: SetuHaul driver exceptions

**Evidence used:** the project brief (`docs/brief.pdf`) and the data audit (`audit/findings.md`).
**There was no stakeholder interview.** Every fear, priority and agenda below is an assumption to test
with `docs/discovery-script.md`.

**Tags**

| Tag | Meaning |
|---|---|
| **[F]** | Fact. A query in `audit/` returns it directly (findings.md basis: *fact*), or the brief states it |
| **[F\*]** | Fact with one stated judgement. The query's rows are exact, but the claim also depends on one judgement that findings.md records as *interpretation*. Usually that judgement is that "now" is 10:15 on 4 Aug (A01). With a different judgement the count can change. The rows themselves do not |
| **[E]** | Estimate. Its derivation is in the evidence register |
| **[A]** | Assumption. AS-ids are listed with how to validate each |
| **[U]** | Unknown. U-ids are listed with the question to ask |

A01–A29 and C01–C13 are audit queries in `audit/`. L1–L7 are ladder queries in `audit/ladder/`.

---

## Page 1

### Problem Statement

Late drivers are only the surface. The real problem: when many trucks run late at once, they compete for
a few docks that fit their load [F brief p.1, p.4; F L4: five trucks, two noon slots], and the availability
view shows unusable slots as available [F\* A14: 17 slots]. Promises are already breaking: nine live
bookings can no longer be met [F\* A27], and one slot was confirmed to two trucks for almost three days
[F\* A26]. When nothing can be done, no one is told: the evening reefer case was escalated to an address that
does not exist, and there is no after-hours owner at Jaipur [F A22; F, A30]. In operational terms, on the
snapshot day this ties up about 9 dock-hours, roughly 11% of Jaipur's dock time [E2]. It also means 9
appointments missed, plus 3 trucks arriving with no booking [F\* A27, F A24]. Detention hours can't be
measured from the snapshot [U7], and the money cost is deferred to U1.

### Decision Maker(s) [S]: RAPID

| | Set the rules (priority order, hold time, who owns escalations) | Routine rebooking inside the rules | No feasible slot, start after 21:00, or contradictory data | Penalty, compensation, customer promise |
|---|---|---|---|---|
| Head of operations | **D** [A] | I | I | **D** [A] |
| Warehouse planner | **A**: can veto any capacity rule [A] | **D**: owns the dock schedule. The code applies the planner's agreed rules, and the planner can override | **D** [A] | I |
| Coordinators (5 per shift) [F brief p.1] | I | I: sees the queue | **R + P**: takes the hand-off, proposes an option, calls the driver | R |
| Drivers | I: constraints and next pickup | **A**: nothing is booked without the driver's explicit "yes" to one option [A] | I | I |
| Customers / consignees | I: receiving window, cold chain | I: revised arrival | I | I |
| The service (agent + code) | R: evidence from scenarios | **P**: extracts facts, calls tools, books only what the code proves feasible | **P**: builds the hand-off record | none |

**The agent holds no D anywhere.** The LLM reads text, picks a tool and words replies. The code that checks
capacity also holds no D. It only applies rules that a named person owns. All roles are [A], see AS5.

### Criteria / Measures for Success [N]

| Brief's measure | Need-payoff: "If we had this, then…" | Target |
|---|---|---|
| Conflicting or duplicate allocations | …no two trucks are ever sent to the same door, so A26 cannot happen again | **0** in the concurrency test, under retries and duplicate messages (A20) |
| Options later found infeasible | …a driver never drives to a slot that has gone or never fit | **0** bookings confirmed infeasible. **100%** of shown options re-checked at commit, and the driver told when one changes (A14, A27) |
| No-slot escalations handled correctly | …every stuck load has a named, reachable owner with the full story | **100%** handed off with a complete record **and** confirmed delivered (A22) |
| Priority-policy violations | …the planner can defend every allocation | **0** against the written policy [U2] |
| Driver clarification turns | …drivers aren't asked what we already know | **0** questions about facts the DB holds. Median ≤ 2 questions per case [A, AS8] |
| Time from first message to usable outcome | …a driver has an answer before the slot is taken | median ≤ 5 min and ≤ 4 driver turns [A, AS8], against a baseline we don't have [U7] |
| Share resolved without manual takeover | …coordinators handle only the cases that need a person | **100% of eligible cases** (feasible slot, no person-only trigger). The overall share is reported, not targeted |
| Driver waiting after rescheduling (gate-in to dock-in) | …less unpaid waiting in the yard | no worse than the original plan in the scenario run. Baseline needed [U7] |
| Warehouse slot utilisation | …a freed slot goes to a truck that can use it | no freed slot left empty while a compatible truck waits. Every hold expires (A23) |

### Key Forces Acting on Decision Makers [P+I]: all [A], see AS4

| Who | Likely fear | Likely agenda |
|---|---|---|
| Head of ops | Customer penalties, and an AI pilot failing in public | Absorb spikes without adding coordinators. Wants proof, not a demo |
| Warehouse planner | **Fear of control**: "a chatbot will give away my docks, and I'll answer for the overweight truck." The previous assistant did exactly that (APT1014A, A15) | Feasible arrivals and no overbooking [F brief p.2] |
| Coordinators | Being replaced, or getting messy hand-offs at night with half the facts | Fewer repeat "where's my slot?" chats. Complete context when a case reaches them |
| Drivers | Losing their place, unpaid waiting, missing the next pickup [F brief p.3 example] | A quick, clear answer they can trust |
| Customers | Stockouts, or spoiled cold-chain goods (the dairy load in A22) | A reliable revised arrival time [F brief p.2] |

**Conflicts.** (1) Each driver wants the earliest slot, but the planner must ration: five trucks, two noon
slots [F L4]. (2) Ops wants a high automation share. The planner wants control. (3) Customer priority
competes with first-come fairness, and the policy is not written down [U2]. (4) Holding a slot speeds up the
answer, but it blocks capacity, and today's holds never expire [F A23].

**Answer to the planner's fear.** The LLM cannot write a booking. Capacity, compatibility, weight, hours and
priority are checked in code, using rules the planner signs off. Every booking is re-checked at commit, and
the planner can override. The LLM's worst failure is a badly worded message. It cannot cause a bad booking.

**Implication [E1]: can 5 coordinators absorb a spike of 20–35 messages in 30 minutes?** [F brief p.1]
Each cell shows the load as a multiple of what the coordinators can handle, then the time needed after the
spike to clear the backlog. Both inputs are assumed (AS1, AS2).

| Minutes per exception [AS1] | Coordinators fully on exceptions (150 min) | Half on exceptions (75 min) |
|---|---|---|
| 3 | 0.4–0.7×, no backlog | 0.8–1.4×, 0–6 min |
| 6 | 0.8–1.4×, 0–12 min | 1.6–2.8×, 9–27 min |
| 9 | 1.2–2.1×, 6–33 min | 2.4–4.2×, 21–48 min |

At the top of a spike, coordinators are overloaded in 5 of the 6 cases. While drivers wait in that queue,
the slots they want go to other trucks [F brief p.4].

### Time Frame for Resolution [S]

| Clock | Window | Evidence |
|---|---|---|
| A shown option is taken by another driver | **seconds to minutes** in a spike: a message every 51–90 s | [F brief p.4], [E1] |
| Hold expiry | minutes. No TTL exists today, so pending holds last forever | [F A23], value [U4] |
| No-show grace once a slot starts | 30 min (Jaipur), 20 min (Gurugram) | [F findings, observations] |
| Last new unloading start | **21:00**, after which manual approval is needed (RULE005). 5 slots start at or run past it | [F\* A17], meaning [U5] |
| Evening reefer case | 16:24 message → D5 maintenance from 18:00 → no reefer slot after 18:30 | [F L3, L6] |
| Detention | grows every hour the truck waits. SetuHaul's hours and rate are unknown. ATRI's US figures are context only | [U7], [U1], [F brief p.1] |
| No after-hours owner at Jaipur (A22) | **fix before the next evening shift**. It needs no code | [F A22], [F, A30], [U3] |

### Boundaries / Constraints [I + RAPID]

| Brief's list | Item | Who holds the D |
|---|---|---|
| **Agent never decides alone** | Two drivers promised the same capacity | Nobody. The answer is always no: DB unique index plus a guarded transaction (C08 holds today) |
| | Whether a vehicle fits a dock | Planner, through dock attributes and rules (A15, A16) |
| | How scarce capacity is ranked | Head of ops sets it, planner agrees [U2] |
| | Whether a booking committed | The system of record. The agent reports only what the DB says |
| **A person approves or takes over** | Driver safety | Driver and carrier. The coordinator acts [A] |
| | Penalties, compensation, customer commitments | Head of ops |
| | No feasible slot | Planner decides; coordinator acts (A22, L6) |
| | Contradictory data (A05, A19, A28), regulated loads, emergencies | The data owner (planner for docks, carrier for trucks). Head of ops for emergencies [A] |
| **Out of scope** | Network optimisation, carrier selection and rates, autonomous safety decisions, customs, hazmat and legal work, penalty approval | Owners outside this service [A] |

### Accuracy Necessary [I → constraint]

| Business tolerance | If it fails | Technical constraint |
|---|---|---|
| Double booking: **zero** | Two trucks at one door. One waits, a customer promise breaks, and trust goes (A26 already happened) | `BEGIN IMMEDIATE` + conditional write + partial unique indexes. Concurrency test. Code must cover the 9 index gaps listed in findings.md |
| Stale options: **zero confirmed** | Driver travels to a slot that has gone | Showing ≠ holding. Re-check inside the commit transaction. Never build offers from `v_slot_availability` (A14, A27) |
| ETA confidence (A08) | A guess treated as exact wastes a scarce slot | Keep the source, confidence and range. A LOW-confidence ETA triggers one question or a booking at the late end of the range. A past ETA with no gate-in counts as unknown (A09) |
| Feasibility (A15, A16, A10, A13, A17) | Truck turned away, or a dock overloaded | Hard checks from dock attributes (type, reefer, weight), outages, arrival + unload ≤ slot end, and RULE005. Facility rules are never the full list |
| Message understanding (A18, A19, A20) | The wrong shipment is rebooked, or a retry books twice | The LLM fills a fixed schema. Two live shipments → ask which. Booking needs an explicit "yes" to one option. Idempotency key = sender + content + time window |
| Escalation delivery (A22) | A stuck load with no owner, marked "escalated" | Delivery is checked, with a fallback contact. The record stays open until a person acknowledges it |
| **If any accuracy bar can't be met** | Bad answer | **Make no offer. Escalate** with a complete record |

---

## Page 2: Evidence register

### Facts

| # | Fact | Source |
|---|---|---|
| F1 | 280–360 loads/day, 6 facilities, 32 docks, 190–240 appointments/day, 15–25 exception messages on a normal day, 20–35 in 30 min in a spike, 5 coordinators per shift, no GPS | brief p.1 |
| F2 | Snapshot: 2 facilities, 9 docks, 21 shipments, 4 Aug 2026 (Asia/Kolkata), with no single "as of" time | brief p.6. A01 |
| F3 | The availability view (`v_slot_availability`) shows 17 past, started or no-show slots as AVAILABLE | A14 [F\*: at 10:15] |
| F4 | 9 confirmed or pending bookings can't be finished inside their slot. 3 trucks still coming have no booking | A27 [F\*], A24 |
| F5 | D1 10:00 was confirmed to two trucks for almost three days. Today both unique rules hold | A26 [F\*], C08 |
| F6 | The evening reefer escalation (OM004) FAILED to an unknown address. The only night-shift contact on file is vacant | A22 |
| F6a | That vacant night post (CON005) belongs to Gurugram. Jaipur, where SHP1015 is headed, has no contact with a night, after-hours or on-call role at all: only a warehouse coordinator, gate supervisor and shift manager (CON001–CON003). Whether the shift manager covers evenings is U3 | [F, A30] |
| F7 | 2 loads booked over the dock weight limit, including the agent-proposed APT1014A. Facility rules miss this | A15, A16 |
| F8 | A confirmed booking sits on D3 during its breakdown, and D3 is still ACTIVE in `docks` | A10, A12 [F\*] |
| F9 | 2 guessed or range ETAs are stored as exact. The ETA view mislabels changed ETAs. 3 ETAs had lapsed by 10:15 | A08, A07, A09 [F\*] |
| F10 | Pending requests hold slots with no expiry. One request was never sent | A23 |
| F11 | 4 drivers have two live shipments. One thread has no shipment. A retry opened a second thread | A18, A19, A20 |
| F12 | 4 unload times are longer than their slot. Capacity reduction isn't modelled | A13, A11 |
| F13 | 5 delayed trucks want D2 12:00 and D4 12:00 | L4 |
| F14 | The reefer load can only use D5. D5 is under maintenance from 18:00. No reefer slot exists after 18:30 | L3, L6 |
| F15 | RULE005: no new unloading after 21:00 without manual approval. 5 slots start at or run past 21:00 | A17 [F\*] |
| F16 | The two unique indexes don't prevent 9 kinds of conflict (overlap, outage, incompatible dock, time, history…) | findings, index-gap table |

### Estimates

| # | Estimate | Derivation |
|---|---|---|
| E1 | Coordinator load in a spike (table on page 1) | Arrival: 1800 s ÷ 35 = 51 s and 1800 s ÷ 20 = 90 s between messages. Work = (20 to 35) × minutes per exception [AS1: 3, 6 or 9]. Capacity = 5 coordinators × 30 min × share of time on exceptions [AS2: 100% → 150 min, 50% → 75 min]. Load = work ÷ capacity. Backlog = work − capacity (if positive). Time to clear = backlog ÷ 5. Example, 6 min at 50%: work 120–210, capacity 75, load 1.6–2.8×, backlog 45–135, time to clear 9–27 min |
| E2 | ~9 dock-hours, about 11% of Jaipur's dock time on the snapshot day, tied up in promises that can't be kept | 9 bookings (A27) × ~1-hour slots (brief p.6 chart) ≈ 9 h. Jaipur ≈ 6 docks × ~14 h (08:00–22:00, brief p.6) ≈ 84 dock-hours. 9/84 ≈ 11%. This is one day, not a daily rate (AS6) |
| E3 | 6–13% of appointments raise an exception message on a normal day | 15–25 ÷ 190–240 = 6.3–13.2%, if there is one message per exception [AS3]. Duplicates (A20) push the real figure lower |
| E4 | In a wave, most drivers will not get the slot they want | 5 trucks, 2 slots (L4), so at least 3 of 5 (60%) are refused that slot. This is one snapshot, not a rate |

**Cost in operational units.** Dock-hours tied up: ~9 on the snapshot day [E2]. Missed appointments:
9 live bookings that can't be met, plus 3 trucks with no booking [F\* A27, F A24]. Detention hours: can't be
measured, because the snapshot has no dock-in times for trucks waiting in the yard [U7]. Money: deferred to U1.

### Assumptions

| # | Assumption | How to validate |
|---|---|---|
| AS1 | A coordinator spends 3–9 min (central 6) on one exception by hand | Time 10 real exceptions end to end, or read coordinator logs (discovery: HO-S1, HO-I3) |
| AS2 | 50–100% of coordinator time is free for exceptions during a spike | Shadow one shift on a rain day (discovery: HO-S2) |
| AS3 | One message ≈ one exception | Deduplicate a week of chat logs (A20 method) |
| AS4 | All stakeholder fears and agendas in Key Forces | Discovery script, coverage table. Driver, customer and coordinator fears also need direct conversations |
| AS5 | RAPID roles: head of ops sets policy, the planner owns the schedule and can veto rules, drivers can veto a booking | Confirm the org chart and current sign-off practice (HO-S3, HO-N3, PL-N1) |
| AS6 | The snapshot's patterns resemble a real disruption day. The seed is synthetic in places (A03) | Re-run the audit queries on 2–4 weeks of production data |
| AS7 | Jaipur's rules (RULE001–005) are typical of the other 4 facilities | Get the rule set for each facility |
| AS8 | Targets for turns, time and clarification are reasonable | Agree them with the head of ops once there is a baseline (U7) |

### Unknowns: questions for SetuHaul's head of operations

| # | Unknown | Exact question |
|---|---|---|
| U1 | Cost of waiting and of missed windows | "What does one hour of a truck waiting at your dock cost you, and what do customers charge when a delivery window is missed?" |
| U2 | Priority policy | "When two late trucks want the same slot, who should get it, and who decides that today?" |
| U3 | After-hours owner (A22) | "Who, by name and phone, owns a no-slot case at Jaipur, and at each other facility, after 18:00, and how do they confirm they've got it?" |
| U4 | Hold time and unanswered requests (A23) | "How long may we hold a slot while a driver decides, and who decides when the warehouse doesn't answer a request?" |
| U5 | Meaning of RULE005 (A17) | "Does 'no new unloading after 21:00' mean the booked slot start, or the moment unloading actually begins?" |
| U6 | Capacity reduction (A11) | "When a dock is on reduced capacity, what does it lose: slots, or longer slots?" |
| U7 | Baselines and detention hours | "Today, how long does it take from a driver's first message to a confirmed new slot, and how long do trucks wait between gate-in and dock?" |
| U8 | Past double-booking (A26) | "Was the D1 10:00 double-booking a scheduler bypass, or from before the rule existed? Can bookings be written any other way?" |
| U9 | ETA channel (A06) | "Do drivers also give ETAs by phone, and who records them?" |
| U10 | Dock weight limit (A15) | "Is a dock's weight limit for the load or for the loaded truck?" |
| U11 | Planner veto | "Which booking changes must a planner approve, and which can go through on agreed rules?" |
| U12 | Whether anyone trusts the broken view (A14) | "Do planners book from `v_slot_availability`?" |
| U13 | How drivers reach us: phone type, channel, language, text literacy. The seed has only English messages and no language field | "Do your drivers message by WhatsApp, SMS or a call? In which languages, and do they send voice notes instead of text?" |
| U14 | Dock turnover and gate-to-dock time. The slot grid has no gap between trucks, and the heavy dock's 90-min slots equal the 90-min heavy unload | "After one truck leaves a dock, how long before the next can back in? And how long from the gate to the dock?" |
| U15 | Loads longer than one slot. SHP1005, SHP1009 and SHP1014 need 75 min on 60-min slots (A13) | "When a load needs 75 minutes and the slot is an hour, do you keep the next slot free, or let it run over?" |
