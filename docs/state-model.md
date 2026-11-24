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

## 3. Conversation (per thread, `thread_state`)

Code owns this state machine. The LLM picks a tool, but code refuses any tool the current state
doesn't allow, and logs the attempt.

```
NEW ──identify──► IDENTIFIED ──search──► OPTIONS_SHOWN ──hold──► HELD ──confirm──► CONFIRMED
 │                    │                      │  ▲                 │                    │
 │                    │                      │  └─expired/taken───┘                    │
 └──────────── any state: no safe outcome ─────────────────────────► ESCALATED         ▼
                                                                                     CLOSED
```

| State | Allowed tools | Leaves when |
|---|---|---|
| `NEW` | `identify_shipment`, `check_status`, `escalate` | the shipment is resolved from DB facts: driver → live shipments. If there are two (A18), ask which one. Never ask for a fact the DB holds |
| `IDENTIFIED` | `get_current_appointment`, `search_options`, `check_status`, `escalate`, `propose_sequence` | options are shown, or there are none (→ escalate) |
| `OPTIONS_SHOWN` | `search_options`, `hold_option`, `check_status`, `escalate`, `propose_sequence` | the driver picks one (→ hold) or asks again |
| `HELD` | `confirm_hold`, `release_hold`, `search_options`, `escalate` | the driver confirms, declines or switches, or the hold expires |
| `CONFIRMED` | `check_status`, `search_options` | a new delay reopens the search |
| `ESCALATED` | `check_status` | a coordinator takes the case |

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
| Escalated | "I can't find a safe slot. *Name/role* at the facility has your case and will call you." Or, if nobody is reachable: "Our operations team has your case, marked urgent." |

## 5. Escalation records (`handoffs`)

Created by `escalation.escalate()` (triggers: decision 12, `EscalationReason`). It holds:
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
