# State model

The source of truth for what states exist, what moves between them, and what the driver sees.
Code: `src/setuhaul/migrations/001_capacity.sql` (tables and indexes), `src/setuhaul/contracts.py`
(types), `src/setuhaul/capacity.py` (the only writer). Decisions: [decision-register.md](decision-register.md).

**Three rules hold everywhere**
1. **Showing an option is not a hold. A hold is not a booking.** (Decisions 5 and 6.)
2. **Every write is one `BEGIN IMMEDIATE` transaction** that expires due holds, re-checks
   feasibility against fresh rows, then writes. Partial unique indexes are the last guard.
3. **Every write carries an idempotency key.** The same key returns the stored result and changes nothing.

---

## 1. Slot capacity: claims

A **slot** is a fixed window on one dock (`appointment_slots`). The warehouse owns the grid:
1-hour slots, and 90 minutes on heavy dock D6. We never create, move or resize slots.

A **claim** (`slot_claims`) is one row per slot that a hold or booking covers. A 75-min unload on a
60-min grid claims **two consecutive slots on the same dock** (I5). **At most one ACTIVE claim per
slot** is enforced by `ux_active_claim_per_slot`. That one index protects single-slot bookings,
multi-slot bookings, holds and seed bookings alike.

```
               hold_option                confirm_hold
 (no claim) ───────────────► HOLD/ACTIVE ─────────────► BOOKING/ACTIVE ──► ENDED (unloaded)
                                 │                           │
                    release_hold │ TTL passes                │ cancelled / replaced
                                 ▼                           ▼
                         RELEASED / EXPIRED              CANCELLED
```

| From | Event | To | Guard |
|---|---|---|---|
| no claim | `hold_option` | `HOLD/ACTIVE` | every slot in the option has no ACTIVE claim, and feasibility re-checked in the transaction |
| `HOLD/ACTIVE` | `confirm_hold` before `expires_at` | `BOOKING/ACTIVE` | feasibility re-checked in the transaction (rule 3), and an appointment row written |
| `HOLD/ACTIVE` | `release_hold`, or the driver picks another option | `RELEASED` | none |
| `HOLD/ACTIVE` | `expires_at ≤ now` (lazy, at the start of every capacity transaction) | `EXPIRED` | none |
| `BOOKING/ACTIVE` | a new booking replaces this shipment's appointment | `CANCELLED` | same transaction as the new booking |
| `BOOKING/ACTIVE` | the unload completes (outside the MVP) | `ENDED` | none |

**Seed bookings.** Migrations backfill one `BOOKING/ACTIVE` claim for each of the 14 live seed
appointments on its booked slot (001). A booking whose unload overruns its slot (A13) **also claims
the next slot on the same dock when that slot is free** (002: SHP1009's 75-min unload at D4 11:00
claims D4 12:00, so 12:00 can't be offered to anyone else). Where the next slot already belongs to
another booking (SHP1014 at D1 11:00 into SHP1017's 12:00), nothing more is claimed. That conflict
is the warehouse's data issue, and feasibility reports it.

**What counts as free.** A slot is free for a shipment when all of these hold:
- its `slot_status` is `OPEN`
- no ACTIVE claim is on it
- no BREAKDOWN, MAINTENANCE or MANUAL_BLOCK event (`dock_status_events`) overlaps it
- the slot hasn't started more than the no-show grace before the truck can reach the dock

CAPACITY_REDUCTION doesn't block a slot (U6, recorded as an assumption).
**We never read availability from `v_slot_availability`** (A14).

## 2. Holds

| State | Meaning | Driver sees |
|---|---|---|
| `ACTIVE` | The option is reserved for this shipment until `expires_at` (5 min, D6) | "Dock D4 at 12:00 is held for you for 5 minutes. Reply YES to book it." |
| `CONFIRMED` | It became a booking | the confirmation (§4) |
| `RELEASED` | The driver declined, or chose another option | nothing, or the new option |
| `EXPIRED` | The TTL passed with no confirmation | on the next message: "That hold ran out. Here is what's free now: …" |

A shipment has at most **one** ACTIVE hold (`ux_active_hold_per_shipment`). Holding a new option
releases the old one in the same transaction.

**Who takes holds.** The driver chat (after the driver picks an option), a person on `/cases`
(D26), and, since D29, code right after a shipment is planned on the portal
(`plan_booking.book_new_shipment`: the chat's own search for the planned ETA, then `hold_option` →
`confirm_hold` at once, `thread_id` NULL, booking source `PLANNER`, keys `plan:<Idempotency-Key>:…`).
A planned load therefore starts `BOOKING/ACTIVE`; a later delay goes through the chat and replaces
that booking only after the driver's YES (§1, "a new booking replaces this shipment's appointment").
No FEASIBLE slot at the planned ETA: no hold at all, and a hand-off (§5).

## 3. Conversation (per thread, `thread_state`)

Code owns this state machine. The LLM picks a tool, but code refuses any tool the current state
doesn't allow, and logs the attempt.

```
NEW ──identify──► IDENTIFIED ──search──► OPTIONS_SHOWN ──hold──► HELD ──confirm──► CONFIRMED
 ▲ │                ▲ │                      │  ▲                 │                    │
 │ │                │ │                      │  └─expired/taken───┘                    │
 │ └──────────── any state: no safe outcome (code) ────────────────► ESCALATED         ▼
 │                  │                                                  │             CLOSED
 └──────────────────┴──── reopen (code, D27): new details from the driver ┘
                          → IDENTIFIED if the shipment is known, else NEW
```

| State | Allowed tools | Leaves when |
|---|---|---|
| `NEW` | `identify_shipment`, `check_status`, `escalate` | the shipment is resolved from DB facts: driver → live shipments. If there are two (A18), ask which one. Never ask for a fact the DB holds |
| `IDENTIFIED` | `get_current_appointment`, `search_options`, `check_status`, `escalate`, `propose_sequence` | options are shown, or there are none (→ escalate) |
| `OPTIONS_SHOWN` | `search_options`, `hold_option`, `check_status`, `escalate`, `propose_sequence` | the driver picks one (→ hold) or asks again |
| `HELD` | `confirm_hold`, `release_hold`, `search_options`, `escalate` | the driver confirms, declines or switches, or the hold expires |
| `CONFIRMED` | `check_status`, `search_options` | a new delay reopens the search |
| `ESCALATED` | `check_status` | a coordinator books (→ `CONFIRMED`), or code reopens it (D27, below) |

**Reopen: from ESCALATED back to the agent (D27).** Code, never the model, decides it, and only
when the driver's message brings new details (an arrival time, a delay, a time window, a shipment
reference, or a delay/options request). It reads the thread's **latest** case
(`domain/review.handback`):

| Latest case | Result |
|---|---|
| resolved on `/cases`, any outcome but `CANCELLED_LOAD` | back to the agent; the agent writes nothing to the case |
| resolved `CANCELLED_LOAD` | stays `ESCALATED` |
| nobody has taken it, reason `NO_FEASIBLE_SLOT`, `SHIPMENT_UNRESOLVED` or `LLM_FAILURE` | the agent closes it as `/cases` does (`casework.agent_close`: one `BEGIN IMMEDIATE`, guarded `UPDATE handoffs … WHERE taken_by IS NULL`, TAKE and RESOLVE rows in `case_actions`, outcome `OTHER`, actor `setuhaul-agent`), then back to the agent. If a person took it first, it stays theirs |
| taken by a person, or reason `SAFETY`, `DRIVER_REQUEST`, `NEEDS_APPROVAL`, `PERISHABLE_URGENT`, `CONTRADICTORY_DATA` | stays `ESCALATED` |

Back to the agent means `IDENTIFIED` (shipment known) or `NEW`, with no options, hold or
candidates and the question count reset; the turn then runs as normal. The turn trace shows the
step as `reopen`, picked and decided by code. `setuhaul-agent` is never a reviewer id, so no person
can act as it; its closures are not counted as human reviews on `/analytics`.

**Who starts a hand-off (D27).** The model may escalate only as `DRIVER_REQUEST`, `SAFETY` or
`CONTRADICTORY_DATA`; code refuses any other reason. `NO_FEASIBLE_SLOT`, `NEEDS_APPROVAL`,
`PERISHABLE_URGENT` come only from a real search, `SHIPMENT_UNRESOLVED` from identification or the
question limit, `LLM_FAILURE` from a failed model call.

**Question limit (D12, D27).** After the third clarifying question in a row: shipment unknown →
`SHIPMENT_UNRESOLVED`. Shipment known, thread `IDENTIFIED`, a delay reported, and nothing only the
driver can answer (an unfixed breakdown) → code runs `search_options` from the backend ETA (latest
ETA update or plan, never before now, LOW confidence); options are shown with a line saying they
are based on the planned arrival and asking for the driver's time; nothing found → the usual
search hand-off (`NO_FEASIBLE_SLOT`, or `NEEDS_APPROVAL` / `PERISHABLE_URGENT`). Otherwise the
driver is asked again, and the turn cap ends the chat.

**The facility scheduler (decision 8).** `propose_sequence` re-sequences every live truck at the
facility and **only proposes**: it never holds or books, and the thread state does not move. When
`search_options` finds nothing FEASIBLE, code escalates (NO_FEASIBLE_SLOT, NEEDS_APPROVAL or
PERISHABLE_URGENT) and the escalation runs the scheduler, so its proposal goes into the hand-off
record's recommended action for a person to approve.

**Asking vs booking (L1).** "What slots are possible after 1 PM?" ends at `OPTIONS_SHOWN`. Nothing
is held without the driver choosing an option, and nothing is booked without an explicit yes.

## 4. What the driver sees: code-supplied facts

Every time, dock and "reach the gate by" in a reply comes from tool output, never from the LLM.
The reply check fails the turn if the text contains a time or dock code that code didn't supply.

| Outcome | Message (wording by LLM, facts by code) |
|---|---|
| Options | numbered: "1) D4 12:00, reach gate by 11:50 · 2) D1 13:00 …" |
| Held | "D4 12:00 is held for you until 10:20. Reply YES to book." |
| Confirmed | "Booked: Dock D4. Reach the gate by 11:50. Unloading starts 12:00." |
| Taken by another truck | "Sorry, D4 12:00 was just booked by another truck. Next free: …" (decision 11) |
| No longer feasible | "D4 12:00 can't work any more: *reason in plain words*. Next free: …" |
| Options without a time from the driver (question limit, D27) | the numbered options, then "These slots are based on your planned arrival. What time will you reach the gate?" |
| Escalated | "I can't find a safe slot. *Name/role* at the facility has your case and will call you." Or, if nobody is reachable: "Our operations team has your case, marked urgent." |

## 5. Escalation records (`handoffs`)

Created by `escalation.escalate()` (triggers: decision 12, `EscalationReason`; since D29 also a
portal-planned load with no FEASIBLE slot at its planned ETA, with no thread). It holds:
- a summary
- the facts known
- the options tried
- the options that need approval
- a recommended action
- the urgency (URGENT for perishable loads)
- the recipient

**Delivery is checked, not assumed.** The recipient must be an active `facility_contacts` row
with a phone or email. Otherwise `delivery_status = OPS_QUEUE` and the case is flagged (A22, A30).

## 6. Time

"Now" comes only from `setuhaul.clock`:
- `FixedClock(SNAPSHOT_TS)` at **10:15 on 4 Aug** for tests and scenarios (D0); the L6 evening
  case uses `EVENING_TS` = 16:30.
- `SimulatedClock` for the hosted demo: it starts at the snapshot and moves with real time, so
  holds really expire.
