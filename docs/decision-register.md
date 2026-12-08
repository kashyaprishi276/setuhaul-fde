# Decision register

Deliverable 2. For each decision in the brief (p. 8), plus our own design decisions: the answer,
the reason, and the evidence (a query, test or transcript). **Status:**
- *decided*: built and tested
- *working assumption*: decided by us, to be confirmed by SetuHaul (U-id)
- *pending evidence*: decided, with the proving test or transcript still to land

State model: [state-model.md](state-model.md). Open questions U1–U15:
[problem-definition.md](problem-definition.md#unknowns-questions-for-setuhauls-head-of-operations).

---

## Brief decisions

### 1. What must you collect before you show useful options?
**Answer.** From the DB:
- the shipment, its facility, dock type, reefer flag, weight and unload time
- the current appointment
- the latest ETA update
- gate-in, if any

From the driver, only what the DB can't know:
- the new arrival time, or the delay plus its cause, and whether the cause is resolved
- the latest time they can finish (their next pickup)
- whether they want to see options or book one

**Reason.** Rule 2: never ask the driver for a fact the backend holds (brief p. 3).
**Evidence.** `DriverFacts` (`contracts.py`) and the extraction schema (`agent/extraction.py`).
Code guards in `agent/loop.py` (`_guard`): no search while a breakdown is unfixed
(`test_unfixed_breakdown_blocks_search`). Ask before searching when the time is missing: THR003
(`test_l2_missing_fact_is_asked_before_search_thr003`). Example chats: `scenarios/L2/missing_facts.yaml`
(THR003, THR010), `scenarios/L1/options_only.yaml` (THR011) and `scenarios/L3/rules_narrow.yaml`
(SHP1010, THR006). Transcripts are in `eval/out/transcripts/` once Track A lands.
**Status:** decided (code and tests). The transcripts are pending the Track A merge.

### 2. How does a conversation link to the right driver, shipment and appointment?
**Answer.** Thread → driver → the driver's *live* shipments (not COMPLETED or CANCELLED):
- With exactly one, use it.
- With two (A18: four drivers do), ask which one, naming both by destination and time.
- Never trust the thread's `shipment_id` alone (A19: THR010 has none).

Then shipment → current live appointment (`is_current = 1` and a live status).
**Reason.** A18, A19, A20 show that a message doesn't reliably say which delivery it means.
**Evidence.** `tools.identify_shipment`: AMBIGUOUS with two live shipments
(`test_identify_two_live_shipments_asks_a18`). A hint narrows them by id, product, city or load
type, e.g. THR006 "heavy trailer" → SHP1016 (`test_identify_hint_by_load_type_thr006`). The
thread's own shipment is never used: THR010 → DRV004 → SHP1004/SHP1020
(`test_l2_two_live_shipments_asks_which_thr010`, `scenarios/L2/missing_facts.yaml`).
**Status:** decided.

### 3. How do you set the revised ETA and show how sure it is?
**Answer.** An ETA is a **range with a confidence level**, set by code (I2).
- **Order of trust:** gate-in (a fact) > this message > the latest `eta_updates` row > the original plan.
- **Confidence:**
  - HIGH = an exact time and the cause is resolved
  - MEDIUM = a time, but the cause is ordinary and unresolved
  - LOW = a vague or relative time
  - A breakdown that isn't fixed → we ask; a repair time is not an arrival time.
- **Late end** = the stated time + a buffer of 0, 15 or 30 min (HIGH, MEDIUM, LOW). Feasibility
  plans against the late end.

**Reason.** A promise made on the early end breaks as soon as the driver is a little late.
- **As built:** "late by N min" is read relative to the planned ETA, the way the seed's ETA008
  reads it. A window ("12:30–13:00") plans on its own end, with no extra buffer. An ETA that has
  passed with no gate-in (A09) becomes "from now", LOW. With no driver update, the plan's latest
  ETA is used, MEDIUM.

**Reason.** A promise made on the early end breaks as soon as the driver is a little late.
**Evidence.** [domain/eta.py](../src/setuhaul/domain/eta.py);
[tests/unit/test_eta.py](../tests/unit/test_eta.py) covers SHP1013 (LOW, "late by one hour" →
11:00–11:30), SHP1017 (window 12:30–13:00), SHP1006 (MEDIUM, +15), SHP1012 (repaired → HIGH),
an unfixed breakdown (LOW, ask), gate-in (SHP1005), a stale ETA (A09) and the settings buffers.
**Status:** decided. Working assumption: the buffer sizes are ours (`SETUHAUL_ETA_BUFFER_*`).

### 4. What makes a slot feasible for this shipment?
**Answer.** It must pass every one of these checks (`domain/feasibility.py`):
- **Dock type and reefer**, derived from dock attributes, not only from rules (A16, RULE003).
- **Weight:** load ≤ dock limit (A15, RULE004).
- **Slot state:** OPEN and not claimed.
- **No outage:** no breakdown or maintenance on the dock (A10).
- **Timing:** unload start = later of (slot start, late-end ETA + gate-to-dock 10 min). Unload end =
  unload start + unload time + turnover (0 min, I4/U14).
- **Long unloads:** every consecutive slot the unload overlaps must be free (I5).
- **Not missed:** the truck reaches the dock by slot start + no-show grace (RULE002).
- **Hours:** within opening hours.
- **Driver deadline:** finishes before the driver's latest finish.

Two cases make an option *needs approval* (I6) instead of infeasible:
- a start after 21:00 (RULE005)
- a finish after closing at 22:00 (our assumption)

A standard load may use a reefer or heavy dock. Such options are marked `scarce`, and decision 7
protects them. "After 21:00" means strictly later than 21:00 (the A17 basis note).

**Reason.** Many rules apply at once (brief p. 8), and an empty row isn't proof of fit (A14).
**Evidence.** [domain/feasibility.py](../src/setuhaul/domain/feasibility.py).
- [tests/unit/test_feasibility.py](../tests/unit/test_feasibility.py): one test per `Reason`,
  the timing rule, `report_by`, I5 spans and the turnover setting.
- [tests/integration/test_feasibility_seed.py](../tests/integration/test_feasibility_seed.py):
  the written check on three shipments (ladder L3):
  - SHP1010 gets only D5.
  - SHP1015 has nothing feasible at 16:30, so it escalates.
  - SHP1016 gets only D6, with D6 11:00 taken.

  Plus RULE005 cases that need approval, and oracle tests that flag exactly the rows audit
  queries A10, A13 and A15 return. A17 matches too, apart from SLOT-JAI-079 (D6 20:00–21:30):
  A17 counts any slot running past 21:00 as at risk, but a 90-min heavy unload that starts by
  the 20:30 no-show limit finishes by 22:00 and needs no approval.

**Status:** decided.

### 5. What does "available" mean while another driver is deciding?
**Answer.** Every needed slot is OPEN, has no outage, and has **no ACTIVE claim**. A slot another
driver has *held* is not available. One that was only *shown* to them still is.
**Reason.** Two readers can see one slot (brief p. 4). Only a claim reserves it.
**Evidence.** `ux_active_claim_per_slot`; [repo.load_facility_snapshot](../src/setuhaul/repo.py)
(claims and outages, never `v_slot_availability`); `test_second_shipment_on_held_slot_is_taken_by_other`
in [tests/integration/test_capacity.py](../tests/integration/test_capacity.py); the races in
[tests/concurrency/test_integrity.py](../tests/concurrency/test_integrity.py).
**Status:** decided.

### 6. When does an option become a hold, a request, a reservation or a confirmed booking?
**Answer.**
- **Shown:** no state change.
- **Hold:** the driver picks an option. Every slot gets an ACTIVE claim for **5 minutes** (TTL, U4).
- **Booking:** the driver says yes while the hold is active. The appointment row is written as
  CONFIRMED, `booking_source = DRIVER_CHAT`, and the claims become BOOKING. The old appointment
  is cancelled and its slot freed, all in one transaction.

We don't use a separate "request to the warehouse" state: A23 shows requests that were never
answered. Changes that need a person go to escalation instead.
**Reason.** "Showing is not reserving. Reserving is not confirming" (brief p. 8).
**Evidence.** [state-model.md](state-model.md) §1–2; [capacity.py](../src/setuhaul/capacity.py);
[tests/integration/test_capacity.py](../tests/integration/test_capacity.py) tests every transition:
- hold → confirm: SHP1006 moves from APT1006 (D4 10:00) to D4 12:00, and the old slot is freed
- a multi-slot booking (SHP1009)
- expiry → EXPIRED, with the slot freed
- release
- switching options
- an A20 resend keeps the same hold
- an IN_PROGRESS truck (SHP1002) is never moved
- L5: an outage between showing and confirming → NO_LONGER_FEASIBLE (SHP1005)

**Status:** decided. Working assumption: TTL (U4).

### 7. How do you order simultaneous requests when capacity runs short?
**Answer.**
- **Booking:** first confirm wins. The database enforces it, and every loser hears why.
- **Offers:** a scarce reefer or heavy slot is **not offered** to a truck that has a feasible
  standard option, so trucks with no alternative keep their only choices.
- **Ranking:** options are ranked earliest first, and at most 3 are shown.
- **Override:** the planner can always override.

**Reason.** It's simple to defend, and it doesn't hide a ranking from drivers. The written
priority policy is unknown (U2).
**Evidence.** [domain/priority.py](../src/setuhaul/domain/priority.py);
[tests/unit/test_priority.py](../tests/unit/test_priority.py) (scarce docks withheld, and offered
only when nothing else fits); [tests/integration/test_priority_seed.py](../tests/integration/test_priority_seed.py)
covers L4 (SHP1006, SHP1009, SHP1012, SHP1013, SHP1014):
- every truck gets 1–3 feasible standard offers
- SHP1014 is never offered a 20 t dock (A15)
- the 75-min trucks get two-slot spans
- at least four of the five are offered D2 or D4 12:00

First-confirm-wins is shown by the races in decision 13. The scenario-level policy check in
`eval/` is still *pending evidence*.
**Status:** decided (code). Working assumption (U2).

### 8. When does the facility schedule recalculate, what is fixed, and what is the objective? (optional)
**Answer.**
- **When:** on demand, never on a timer. The agent may call `propose_sequence` once a shipment is
  identified, and every capacity escalation (no feasible slot, approval only, perishable) runs it
  automatically. Each run reads the latest ETAs and gate-ins, so an ETA update or a check-in is
  picked up by the next run.
- **Fixed:** trucks already unloading (IN_DOCK, or appointment IN_PROGRESS: SHP1002) keep their
  claims and are never moved, and so do trucks outside the planned set. Confirmed slots are not
  hard-fixed: the scored rule keeps every promise that is still FEASIBLE, and any change costs 30
  in the score.
- **Objective, in plain words:** less waiting, fewer missed appointments, fewer changes to slots
  already promised to drivers:
  `total = waiting_min + 60 × missed + 30 × changed + 240 × unassigned`.
  The weights are **our assumption**, not a client rule: a missed appointment costs as much as an
  hour of waiting, a broken promise half an hour, and a truck left with no answer four hours.
  They are a question for the planner (U1, U2). We did not tune them to win the comparison.
- **Method:** two greedy rules on the warehouse's own slot grid. Every assignment is a FEASIBLE
  option from `feasibility.evaluate_options`, and each one claims its slots before the next truck
  is placed.
  - `FCFS` (baseline): trucks in order of release, and each takes its earliest feasible slot.
  - `SCORED_DISPATCH`: promises that are still feasible go first and are kept, then fewest
    compatible docks, then least slack weighted by priority (`(d − r − p) − 30 × prio`), then
    release.
- **Limit:** the tool only proposes. It never holds or books. Its proposal goes into the hand-off
  record's recommended action for a person to approve.

**Result at 10:15** (`make schedule`; waiting in minutes, then missed / changed / unassigned):

| Case | FCFS | SCORED_DISPATCH | Lower total |
|---|---|---|---|
| Jaipur, all 17 live trucks (SHP1002 fixed, 16 placed) | 510 min · 13 / 11 / 1 → **1860** | 1005 min · 11 / 8 / 1 → **2145** | FCFS, by 285 |
| L7: SHP1002 (fixed), SHP1003, SHP1004, SHP1006 | 270 min · 3 / 3 / 0 → **540** | 270 min · 3 / 3 / 0 → **540** | tie |
| L4: SHP1006, SHP1009, SHP1012, SHP1013, SHP1014 | 165 min · 4 / 4 / 0 → **525** | 205 min · 4 / 3 / 0 → **535** | FCFS, by 10 |

**What it shows, honestly.**
- **FCFS has the lower total in two of three cases.** Waiting dominates the score. The scored rule
  seats late trucks with the least slack ahead of trucks already in the yard, so SHP1003 waits
  225 min and SHP1004 waits 165 min (FCFS: 10 min each).
- **The scored rule keeps more promises:** 2 fewer missed appointments and 3 fewer changed slots at
  Jaipur. FCFS seats standard SHP1007 on the only reefer dock (D5 11:00), so reefer SHP1010
  loses its promised slot. It also moves CRITICAL SHP1009 off D4 11:00. The scored rule keeps
  both.
- **The two rules treat a truck that has already arrived differently.** Should a truck waiting in
  the yard come before a late truck's slack? That is the planner's call, and it changes the
  answer more than the method does.
- SHP1015 (reefer, gate 18:30) is unassigned under both rules: D5 is under maintenance from 18:00
  (DEVT002), and no slot can even be approved. It becomes the L6 escalation.
- SHP1002's only claim is on D2 08:00, which is already past, so fixing it changes nothing at 10:15.
- **No CP-SAT.** We can't state its gain over these rules in one sentence until the planner
  settles the weights and the yard-first question, so we didn't build it (brief p. 10).

**Evidence.** [scheduling/\_\_init\_\_.py](../src/setuhaul/scheduling/__init__.py),
[scheduling/run.py](../src/setuhaul/scheduling/run.py) →
[eval/results/scheduling.json](../eval/results/scheduling.json);
[tests/unit/test_scheduling.py](../tests/unit/test_scheduling.py) (score checked by hand on 3
trucks, fixed truck, unassigned with approval options, deterministic);
[tests/integration/test_scheduling_seed.py](../tests/integration/test_scheduling_seed.py) (no
shared or foreign slots, every assignment re-checked FEASIBLE, SHP1002 never moved, the table
above asserted as computed); the hand-off wiring is in
[tests/conversation/test_tools.py](../tests/conversation/test_tools.py) and
[test_loop.py](../tests/conversation/test_loop.py).
**Status:** decided (code). The weights and the yard-first question are open for the planner (U1, U2).

### 9. How do you handle stale options, cancellations, duplicate messages and retries?
**Answer.**
- **Stale options:** re-checked inside the commit transaction (rule 3). A changed option gets a
  plain reason and new options.
- **Retries:** every inbound message and tool call has an idempotency key. A replay returns the
  stored result.
- **Duplicates under a new ID** (A20): the same driver sending the same normalised text within
  10 min counts as a duplicate.
- **Expired holds:** reported, then the driver gets a fresh search.

**Evidence.** For duplicates and retries:
- `agent/loop.py`: inbound key `msg:<external_message_id>`, plus a driver + normalised-text
  fingerprint within 10 min, across threads.
- Tests: `test_same_external_id_replays_without_llm`,
  `test_a20_resend_under_new_id_in_new_thread_is_a_duplicate` (THR001 → THR009, marked
  `is_duplicate`), `test_duplicate_window_expires`.
- Tool calls are stored under `tool:<name>:<key>` (`test_tool_calls_are_idempotent_by_key`).
- Stale options and expired holds: scenario L5 (`scenarios/L5/world_changes.yaml`: an outage
  between showing and holding, then a confirm after 6 min), plus `test_hold_taken_by_other_shows_fresh_options`
  and `test_expired_hold_on_confirm_is_explained`. The capacity re-check side is Track A's
  concurrency tests *(pending evidence)*.
**Status:** decided for duplicates and retries. Re-check at commit is pending Track A.

### 10. What happens when no feasible slot exists?
**Answer.** Escalate with a complete hand-off record (state-model §5):
- the summary and facts
- the options tried, and those that need approval
- a recommended action, such as "approve D2 21:00 or first slot 08:00 tomorrow"
- the urgency: perishable loads are URGENT

The record goes to an active facility contact who can be reached. If there isn't one (A30: none
after hours at Jaipur), it goes to the ops queue, flagged. **We don't book the next day
automatically:** the snapshot has no slots for 5 Aug, and inventing capacity breaks rule 6.
**Evidence.** `escalation.escalate()`, with records in `handoffs`, idempotent by key. Routing
goes to an on-duty named contact with a phone or email: day roles before 18:00, night roles
after (assumed, U3). Otherwise the case goes to the ops queue, flagged. Tests in
`tests/conversation/test_escalation.py`:
- the L6 record at 16:30 is URGENT and goes to a Jaipur contact, never OM004's `night.shift@`
- at 19:00 it goes to the ops queue with A30 named
- the vacant Gurugram night post is unreachable
- idempotent by key

Scenario: `scenarios/L6/no_feasible_slot.yaml`.
**Status:** decided. The end-to-end transcript is pending the Track A merge.

### 11. What do you say when the preferred slot is not granted?
**Answer.** The reason in plain words, then the next options. For example:
- "D4 12:00 was just booked by another truck. Next free: 1) D1 13:00 …"
- "D5 at 18:00 is closed for refrigeration maintenance, so your reefer load can't unload there tonight."

**Evidence.** `agent/replies.py` template `taken`:
- "Sorry, Dock D4 at 12:00 is no longer available: another truck just took it. Next free: …"
- the same with "your hold ran out" or "it no longer works for your truck"

Scenarios: L4 (THR001 loses THR003's slot) and L5 (outage, expired hold).
**Status:** decided. The transcripts are pending the Track A merge.

### 12. Which decisions need human approval or takeover?
**Answer.** Each trigger, with how it's handled:

| Trigger | Handled by |
|---|---|
| Only options left need approval: start after 21:00 (RULE005), or finish after 22:00 | person approves |
| No feasible slot | coordinator |
| Perishable or reefer load with no slot today | urgent escalation |
| Contradictory data: status conflicts (A28), a thread with no shipment that the DB can't resolve (A19) | coordinator |
| Shipment still unresolved after 2 questions (A18) | coordinator (a known shipment is searched from the backend ETA instead, D27) |
| Safety words: accident, injury, unsafe | coordinator, urgent |
| Driver asks for a person | coordinator |
| The LLM fails after one retry | coordinator |
| Penalties, compensation, customer commitments | out of scope, always a person (brief p. 9) |

**Evidence.** Code-owned triggers in `agent/loop.py` (`handle_message`, `_execute`):
- safety (`test_safety_escalates_urgently`)
- talk to a person (`test_talk_to_person_escalates`)
- only needs-approval options (`test_only_approval_options_escalates_needs_approval`)
- perishable with no slot (`test_l6_reefer_with_no_slot_is_perishable_urgent`)
- LLM failure after one retry (`test_llm_failure_escalates`,
  `test_refusal_is_retried_once_then_llm_failure`)
- a third unanswered question (`test_third_unanswered_question_escalates`): SHIPMENT_UNRESOLVED
  when no shipment is known. **Amended 2026-12-06 (D27):** it no longer escalates as LLM_FAILURE
  when the shipment is known. If the driver reported a delay, code searches from the backend ETA
  (latest update or plan, never before now, LOW) and shows the options with a line saying they
  are based on the planned arrival; nothing found → NO_FEASIBLE_SLOT, which is then true. An
  unfixed breakdown is still asked about
  (`test_driver_vague_three_times_gets_slots_from_the_backend_eta`,
  `test_question_limit_search_with_nothing_escalates_no_feasible_slot`,
  `test_question_limit_never_searches_an_unfixed_breakdown`, all in `test_loop_handback.py`)
- the turn cap (`test_turn_cap`)

**Who starts a hand-off (D27, 2026-12-06).** Code. The model may call `escalate` only as
DRIVER_REQUEST, SAFETY or CONTRADICTORY_DATA (the tool's enum offers only these, and
`loop._guard` refuses any other reason and logs it). NO_FEASIBLE_SLOT, NEEDS_APPROVAL and
PERISHABLE_URGENT come only from a real search; SHIPMENT_UNRESOLVED from identification or the
question limit; LLM_FAILURE from a failed model call. **Takeover is not forever:** an escalated
thread can come back to the agent when the driver sends new details (state-model §3, D27).

**Status:** decided.

### 13. How will you prove the system did not double-book capacity?
**Answer.** `make integrity` runs concurrent races on a working copy. Each run uses a fresh
copy, and the threads are released together, each with its own connection:

| Race | Runs |
|---|---|
| 10 drivers on one slot | 100 |
| 50 drivers on one slot | 10 |
| multi-slot vs single-slot overlap | 100 |
| 20 concurrent retries of one key, plus an A20 resend under a new key, then 20 concurrent confirms with one key | 25 |
| a hold expiring during a confirm | 100 |

The 50-driver and retry races run fewer times. Their losers queue on SQLite's write lock, and
the busy back-off makes each run take 1–3 s.

The outage between showing and confirming is in the capacity integration tests (decision 6).

After every run, `capacity.integrity_violations()` checks seven invariants, including:
- at most one ACTIVE claim per slot
- every ACTIVE booking claim has a live appointment, and every live appointment claims its slot
- the seed's two unique indexes hold
- at most one ACTIVE hold per shipment

**Evidence.** [tests/concurrency/test_integrity.py](../tests/concurrency/test_integrity.py) →
[eval/results/integrity.json](../eval/results/integrity.json): **335 runs, 0 conflicts**.
- Every one-slot race had exactly one CONFIRMED, and every other truck got TAKEN_BY_OTHER.
- Every retry run created one hold and one booking.
- Multi vs single: the multi-slot truck won 10 times and the singles 90, never both.
- Expiry: only the two valid serial orders appeared (16 CONFIRMED/TAKEN, 84 EXPIRED/HELD).

**Status:** decided.

---

## Our design decisions

| # | Decision | Reason | Evidence |
|---|---|---|---|
| D0 | Scenario "now" is **10:15 on 4 Aug**. The L6 evening case runs at **16:30** | The audit found no single snapshot time (A01). 10:15 ends the main cluster and is where the audit judges staleness | `clock.SNAPSHOT_TS`, `EVENING_TS`; `tests/unit/test_clock.py` |
| D1 | Our own conversation loop on the Messages API, not Managed Agents | Tools need local SQLite transactions. The state machine must guard every call. Tests need a fake LLM for deterministic replay | `agent/llm.py` (FakeLLM), `agent/anthropic_llm.py`: `claude-opus-5-5` through `beta.messages`, server-side refusal fallback, structured outputs for extraction, strict tools with `tool_choice` auto (`tests/conversation/test_anthropic_llm.py`) |
| D2 | Default model `claude-opus-5-5`, effort `medium` (a setting) | The most capable model for extracting messy text and choosing tools. Cost is the user's call | `config.py`, `tests/unit/test_config.py` |
| D3 | Per-slot claims with a partial unique index (I5) | One guard covers single-slot, multi-slot, holds and seed bookings. SHP1005, SHP1009 and SHP1014 need 75 min on 60-min slots | `001_capacity.sql`, `test_migrations.py`, `test_multi_slot_hold_claims_both_slots` / `test_confirm_multi_slot_books_both` (`test_capacity.py`), race `multi_slot_vs_single_slots` (0 conflicts in 100) |
| D4 | Dock turnover **0 min** by default (I4, U14) | D6 has 90-min slots for 90-min heavy unloads. At +10 min, every heavy load and 13 of 21 shipments stop fitting. We ask the planner for the real value | `.env.example`, `test_turnover_setting_extends_the_span` (`test_feasibility.py`: at +10, a 60-min unload and a D6 heavy unload both overrun into the next slot), a readout question |
| D5 | Gate-to-dock **10 min**, and every confirmation says "reach the gate by" (I7) | Drivers need a gate time, not just a slot time. No data contradicts 10 min | `config.py` |
| D6 | Hold TTL **5 min** | Long enough to read and reply. Short enough not to block capacity during a spike | `config.DEFAULT_HOLD_TTL_SECONDS` |
| D7 | Code owns the thread state machine. The LLM picks a tool only from the set allowed in the current state | Brief p. 3: workflow vs agent, choose the simplest that works. The LLM can't skip a step | state-model §3; `agent/state.py`; `test_state_table_matches_state_model`, `test_disallowed_tool_is_refused`, `test_l1_model_cannot_hold_without_a_pick`, `test_no_booking_without_a_clear_yes` |
| D8 | Code supplies every time and dock in a reply, and a check rejects any that code didn't supply | The LLM's worst failure becomes bad wording, never a wrong promise | `agent/replies.py` `check()`: missing fact, or a dock or time code didn't supply. One re-word, then the template. **P9 rules (Hindi/Hinglish):** (1) times are compared exactly in 24h minutes, so `6:30` no longer passes for `18:30` (L6 SHP1015 "ETA 6:30"); (2) any time not written as ASCII `HH:MM` is rejected even when it means a supplied time: non-ASCII (Devanagari) digits anywhere, Hindi/Hinglish number-word times (`saade gyarah`, `dedh baje`, `ग्यारह बजे`, `11 baje`), AM/PM and English word times (`11 am`, `noon`, `one o'clock`). `WORD_SYSTEM` tells the model the same. `test_reply_check_*`, `test_reply_check_falls_back_to_template`, [test_replies_p9.py](../tests/conversation/test_replies_p9.py). Times the driver stated are allowed as said and as code resolved them (06:30 said at 16:30 → 18:30): `test_driver_times_include_the_resolved_24h_reading`. Every value code put in the reply content counts as supplied, not only the required facts (live run 2, L5: a hold reply stating its code-supplied report_by 12:50 was rejected): `test_held_reply_may_state_the_code_supplied_gate_time` |
| D9 | We never read availability from `v_slot_availability`, and never read ETAs from `v_latest_eta` | A14 (17 unusable slots shown as available), A07 (misreports) | [repo.py](../src/setuhaul/repo.py): reads `appointment_slots` + `slot_claims` + `dock_status_events` and `eta_updates` directly; `test_latest_eta_update_is_newest_row`, `test_facility_snapshot_jaipur` (`test_repo.py`) |
| D10 | CAPACITY_REDUCTION events don't block a slot | What a reduction removes is unknown (U6, A11). Blocking would hide capacity the warehouse may have | `repo.BLOCKING_DOCK_EVENTS`; `test_outages_exclude_capacity_reduction` (DEVT003 on D2 is not an outage) |
| D11 | Seed bookings claim their booked slot, **and the next slot on the same dock when their unload overruns into it and that slot is free** (`002_seed_overrun_claims.sql`). Where the next slot already belongs to another booking, nothing is claimed and the conflict stays flagged | Track A found a real gap: an unclaimed overrun slot (D4 12:00, after SHP1009's 75-min APT1009 at 11:00) could be offered to another truck, which would be one slot promised twice in practice. Claiming the overrun closes it. SHP1014 → D1 12:00 (SHP1017's) can't be claimed: that's the planner's A13 conflict, reported by feasibility | `002_seed_overrun_claims.sql`; `test_seed_overrun_claims_next_free_slot`, `test_backfill_does_not_claim_overrun_slots`; `test_oracle_a13_unload_longer_than_slot` |
| D12 | The hosted demo: FastAPI driver chat and live dock board, a passcode, a turn cap, `SimulatedClock` from the snapshot | The mentors can try it themselves. API spend stays bounded | `web/` *(pending evidence)* |
| D13 | The LLM goes through **OpenRouter** (`SETUHAUL_LLM_PROVIDER=openrouter`, model `anthropic/claude-opus-5.5`), still with the Anthropic SDK pointed at OpenRouter's Anthropic-compatible endpoint (`ANTHROPIC_BASE_URL=https://openrouter.ai/api`). In that mode we call `messages.create` without the server-side refusal fallback. The provider is inferred from the base URL when unset | Team decision (Aakash and Rishi, 2026-11-24) to use an OpenRouter key. Keeping the SDK means D1's loop, prompts, structured extraction and FakeLLM tests don't change. OpenRouter rejects `fallbacks="default"` (400: "expected array"), so we drop it. Refusals are still covered: one retry, then `LLMFailure` → escalate (decision 12) | Probe 2026-11-24 ([orchestration-log](orchestration-log.md#findings-so-far-2026-11-24-aakashs-shift)): with the fallback, 400; without it, SHP1006 extracted correctly with effort + JSON-schema output (1,848 in / 152 out tokens). `test_openrouter_drops_anthropic_only_params`, `test_openrouter_choose_and_word_use_plain_endpoint`, `test_provider_*` (`tests/conversation/test_anthropic_llm.py`) |
| D14 | Every handled message stores a **per-turn trace**, and `/api/chat` returns it: `{at, input_mode:"text"\|"voice", state_before, state_after, facts, steps[{tool, picked_by:"model", decided_by:"code", verdict:"ran"\|"refused", why?, result}], outcome{result, slot_id?, dock?, start?, expires_at?, reason_code?, urgency?, options?}, lost{result, slot_id, dock, start, reason}?, reply_check{result:"passed"\|"reworded"\|"template"\|"not_worded", problems}}` | Makes "code decides capacity, the LLM only reads and writes words" visible in the UI: the "why" panel and the race view (brief p. 3, rubric: conversation design, capacity integrity). Display only: it is built after the fact from what the loop did, stored with the reply in the inbound idempotency row (no migration), so replays return the same trace. Approved by Aakash, 2026-11-24 | `loop._trace`, `loop.turn_trace`; `test_trace_separates_model_picks_from_code_decisions`, `test_trace_shows_code_refusing_a_model_pick`, `test_trace_shows_the_lost_race` (L4 shape: TAKEN_BY_OTHER on SLOT-D4-1200), `test_trace_reports_reply_check_fallback`, `test_trace_is_stored_with_the_reply_and_survives_replay` (`test_loop.py`); `test_chat_returns_the_turn_trace` (`test_web.py`); `input_mode` added by D18 (`test_web_voice.py`) |
| D15 | Before asking "which shipment?", code tells a driver's live shipments apart from DB facts: the driver's own words (load type, destination city, product, shipment id) and a stated ETA within **60 min** of exactly one shipment's current ETA. If they disagree, or neither is unique, it asks (A18). The model's hint, when given, still goes first | Rule 2: never ask the driver for a fact the DB holds. Live demo run 1 (real model): it passed no hint, so DRV006 ("Reaching around 11:20": SHP1006 Jaipur 11:20 vs SHP1021 Gurugram 14:00) and DRV007 ("Heavy trailer": SHP1016 is the only heavy load) were asked a needless question, which also broke L4 and L5. Code deciding from the DB is more reliable than the model remembering to pass a hint | `tools._narrow_from_db`; `test_identify_uses_the_drivers_own_words_when_the_model_gives_no_hint` (THR006/SHP1016), `test_identify_uses_a_unique_eta_match` (DRV006/SHP1006), `test_identify_still_asks_when_nothing_tells_them_apart` (DRV004), `test_identify_asks_when_the_eta_matches_neither`, `test_identify_asks_when_words_and_eta_disagree`, `test_l4_drv006_is_identified_from_eta_without_asking`; [demo run 1](../eval/results/demo-run1/) |
| D16 | Host the demo on **Fly.io**: one always-on machine in Singapore (`sin`; Fly has retired Mumbai `bom`), deployed from the repo's Dockerfile with `fly deploy --ha=false` (`fly.toml`). Not Vercel; Render kept as an alternative (`render.yaml`) | The integrity guarantee needs every request to lock **one** SQLite file, and the demo clock, holds and turn cap live in one process. Serverless hosts (Vercel) spread requests over instances with separate disks, so the two-tab race could show a double booking. Fly runs one container, deploys from the CLI (no access to the repo owner's GitHub needed), and Singapore is the nearest region to India it still offers. Aakash chose to move off Render, 2026-11-24 | `fly.toml`; local image check 2026-11-24 (runbook §3); live smoke tests 2026-11-24 on https://setuhaul-fde-demo.fly.dev: race DRV006/SHP1006 vs DRV013/SHP1013 on D2 12:00 (SLOT-JAI-019) → one booking (SHP1013), the loser got TAKEN_BY_OTHER + 3 new options; L6 DRV015/SHP1015 → PERISHABLE_URGENT hand-off, DELIVERED to the shift manager; `fly machines list` = 1 |
| D17 | **UI direction: E "X-Ray" on the board and stage, with D "Tower"'s clearance card on the phone.** Selecting a truck (on stage: whoever is speaking) re-colours every slot to that truck's feasibility verdict and prints the code's own `Reason` (exact enum names, no paraphrase; per-cell on hover, reason counts on the projector). The 3 offered options stay lit, numbered like the phone's buttons, and the docks and times in the reply link to those cells. Phone confirmations use the clearance card `DOCK D2 · GATE BY 11:50 · UNLOAD 12:00` in large digits. Keep round-1 B's warm (model words) / cold (code decides) split, slot states and failure screens. The idle stage plays an attract loop of the recorded L4 race from demo run 2, always badged "REPLAY · recorded run 2". Needs one new **read-only** endpoint, `GET /api/feasibility?shipment_id=…` → `[{slot_id, verdict, reasons[]}]` straight from `domain/feasibility.py`, plus the read-only additions in `docs/ui/handoff.md` §3 (`hold_expires_at` on `/api/board`, `/api/integrity`, `/api/thread/{id}`). `GET /api/handoff/{id}` stays optional (the collapsed card works without it) | Round-1 review ([research-2.md](ui/research-2.md) §1): all three round-1 directions were skins over one passive layout. The race, the strongest rubric item (capacity integrity), got the fewest pixels. The trace was unreadable on a projector, the screen was English-only, and the stage was dead until clicked. E shows *why these three options* in the code's own words before the model writes anything, which is the most direct picture of rule 1. It also reuses B's keyed board renderer, so it is cheaper than D's animated strips; the hours saved go to voice. Chosen by Rishi, 2026-11-24, taking the research recommendation; the read-only endpoint is approved with it (no state change) | [research-2.md](ui/research-2.md) §1, §3; round-1 stage screenshots at 1440×900 (headless Chrome, 2026-11-24) show empty phones and a 20 px race strip; `feasibility.py` already returns per-slot `reasons` (`Reason`, `APPROVAL_REASONS`); **built on branch `ui-build`**: `GET /api/feasibility` calls `evaluate_options` with the inputs `search_options` uses and writes nothing (`tests/integration/test_web_feasibility.py`: SHP1006 equals `evaluate_options` slot for slot; SHP1015 `REEFER_REQUIRED` off D5; SHP1016 `DOCK_TYPE_MISMATCH`+`OVERWEIGHT` off D6; DEVT001 `DOCK_UNAVAILABLE` on D3 11:00/12:00; row counts of holds, slot_claims, idempotency, chat_messages, thread_state, handoffs unchanged after 10 calls; `offered_rank` follows DRV006's `options_json` in the caller's session only). `/api/thread`, `/api/integrity`, `/api/replay/l4`, `hold_expires_at` in `tests/integration/test_web_ui.py`. Headless Chrome against a FakeLLM server: `docs/ui/build-screens/` (stage idle replay, lens with 3 numbered cells and wired reply, DRV006 vs DRV013 race on SLOT-JAI-019 with one HELD and one `TAKEN_BY_OTHER`, DRV015/SHP1015 hand-off, `/board` X-Ray, `/chat` clearance card at 360 px), no console errors. `/api/handoff/{id}` not built (collapsed card) |
| D18 | **Browser voice in the demo: voice in = text in, voice out = the checked reply, read aloud.** Hold-to-talk dictation (Web Speech API, `en-IN` and `hi-IN`) fills the composer; the driver sees and edits the transcript and presses Send, so it goes through `POST /api/chat` exactly like typed text, now labelled `input_mode:"voice"` (default `"text"`; anything else is a 422). The loop only copies `input_mode` into the D14 trace: same extraction, tools and replies. Booking still needs the explicit YES (D7). The 🔊 button speaks only replies whose `reply_check.result` is `passed`, `reworded` or `template` (D8), exactly as shown (digits and `HH:MM` kept; only emoji and `· → • * _` removed), and only in a voice whose `lang` matches the reply (full tag, then primary subtag); with no match it stays silent, never an English voice for Hindi. Hinglish is spoken with `HINGLISH_TTS = "hi-IN"`: the laptop check (Rishi, 2026-11-24) found the Google हिन्दी voice reads Latin-script Hinglish well. Any missing support, a blocked mic or a network error shows "Type instead". WhatsApp voice notes, server-side STT/TTS, Punjabi (needs a frozen `contracts.py` change) and a lower ETA confidence for voice stay roadmap. `/voice-check` is the demo-morning diagnostics page. **Amended 2026-11-29 (Rishi): the assistant's mic is tap or hold.** A tap starts listening and Chrome ends it at the pause (a second tap stops it sooner); a press held 450 ms or longer still stops on release. The button stays on until recognition ends and the composer says "Listening… speak now". Still never auto-sent. `/voice-check` stays hold-only | Drivers are driving, so typing is hard (I3, revised 2026-11-24 by Aakash and Rishi: browser voice in the demo, WhatsApp voice notes on the roadmap). Research ([research-2.md](ui/research-2.md) §4.1): recognition is not Baseline and may send audio to a server, so it must degrade to typing; synthesis voices depend on the device, and Android Chrome silently reads Hindi in an English voice, so code refuses a wrong-language voice. Voice adds no new decision path, so rule 1 (code decides capacity) holds unchanged. Amendment: hold-only looked dead in Chrome on the Fly site (Rishi, 2026-11-29). An ordinary click released the button and stopped recognition before any audio was captured, and `stop()` raises no error; the first press also ended when the driver let go to answer Chrome's mic prompt | `static/js/voice.js` (`window.SHVoice`), `static/voice-check.html`, `ChatIn.input_mode`, `loop._trace`; `test_input_mode_defaults_to_text_and_is_echoed_in_trace`, `test_voice_input_mode_is_echoed_in_trace`, `test_unknown_input_mode_is_rejected`, `test_same_words_same_outcome_by_voice_or_text` (DRV006/SHP1006, "Traffic hai, gyarah bees tak pahunchunga"), `test_replayed_voice_message_keeps_its_original_input_mode`, `test_no_booking_without_yes_by_voice_either` (DRV013/SHP1013, "haan theek hai"), `test_voice_check_page_is_behind_the_passcode` (`tests/integration/test_web_voice.py`); `test_loop_defaults_input_mode_to_text`, `test_loop_records_voice_input_mode` (`tests/conversation/test_loop_voice.py`); `tests/js/voice.test.mjs` (speakable, replyLang, pickVoice with no wrong-language fallback, cleanForSpeech, errorText) run by `tests/unit/test_voice_js.py`; headless Chrome 2026-11-24: `/voice-check` loads with no console errors, finds 19 voices (Google हिन्दी for hi-IN), and with recognition removed reports "Type instead". Real microphone, spoken output, Hinglish dictation quality, the hi-IN reading of `11:50`, pa-IN recognition and mic permission on the Fly origin: *laptop check done 2026-11-24 by Rishi in Chrome on the deployed site; reported result: the Hindi voice reads Hinglish well → `HINGLISH_TTS = "hi-IN"` (`tests/js/voice.test.mjs`). Punjabi not pursued (roadmap)*. Tap or hold (2026-11-29): `static/js/phone.js` `initVoice`; `make test` 1080 passed, lint clean; no automated test drives a real microphone, *real-mic check in Chrome on the deployed site: to do (Rishi)* |
| D19 | **Calm UI replaces the D17 X-Ray as the default look** ("Calm timeline", round 3 Track A): docks down the side, hours across, colour only for status, one indigo accent, a KPI row and a "Needs attention" queue on the board; a 3-column stage with AI / Code / Database trace rows; 56 px option buttons on the phone. The X-Ray stays behind `?lens=1` | Aakash (2026-11-25) found the D17 UI too complex for an operator. Research critique ([round3/ui/research.md](ui/round3/ui/research.md) on `research-3-ui`) listed 18 problems. No behaviour change, so rule 1 holds | Checkpoint 1 merged 2026-11-25 (`build-calm-ui`): calm tokens with the round-2 aliases, board KPI row and calm slot states (lens tools behind `?lens=1`), 56 px phone buttons, stage wires hidden, quiet top nav, board cells link to `/timeline`. No behaviour change: `test_web_ui.py` and `test_web_voice.py` unchanged and green. Tests: `test_web_calm_ui.py` (`test_board_shows_kpis_and_keeps_lens_tools_behind_lens_param`, `test_phone_option_buttons_are_56px`, `test_booked_and_held_cells_link_to_the_timeline_on_the_board_only`, `test_tokens_are_calm_and_keep_the_round2_aliases`, `test_stage_hides_wires_and_scales_its_root_font`). Headless-Chrome race DRV006 vs DRV013 on SLOT-JAI-019, before and after: `docs/ui/build-screens/round3/wp1/`. Checkpoint 2 (calm timeline, Needs-attention queue, 3-column stage) not built yet |
| D20 | **Two customer analytics screens: Overview and Integrity** (`/analytics`), from read-only SQL in one module, each number labelled with its source; recorded figures labelled "recorded run" | The customer needs to see what the service does for them; Integrity is the brief's core promise. The research's real-data finding: at 10:15, trucks waited 50–115 min at the Jaipur gate while 47 of 56 usable slots left today were free (matching, not capacity) | Merged 2026-11-25 (`build-analytics`). `analytics.py` (SELECT-only, every metric names its source; recorded figures labelled *recorded run*), `/analytics`. Tests: `test_analytics.py::test_three_trucks_stuck_in_yard_against_47_free_slots` (SHP1003/1004/1005), `::test_booking_moves_the_numbers_and_double_bookings_stay_0`, `::test_functions_write_nothing`, `::test_all_sql_is_select_only`, `test_web_analytics.py::test_read_only_ten_calls_change_no_rows`, `test_analytics_minutes.py` (SHP1017 30.0000x rounds to 30). Screens: `docs/ui/build-screens/round3/wp2/` |
| D21 | **"Break it yourself" lab** (`/lab`): fire 10–50 concurrent drivers or 20 duplicate messages at one slot on a **throwaway copy** of the live DB and show booked 1 / refused N / conflicts 0 with the 7 invariants. Optional control arm on a deliberately unguarded copy | Lets a judge test the integrity claim live instead of trusting a recorded number. No LLM, no write to the demo DB, one run at a time, capped at 50 | Merged 2026-11-25 (`build-lab`; guarded race only, control arm not built). `src/setuhaul/lab/`, `/lab`, `POST /api/lab/race`. The copy opens the demo DB `mode=ro` via the backup API into a temp dir that is deleted after each run. Tests (`test_lab.py`): `test_demo_db_row_counts_and_checksum_unchanged_after_every_mode`, `test_post_race_10_books_one_and_leaves_the_demo_db_and_board_unchanged`, `test_fingerprint_detects_a_write_to_the_demo_db` (negative control), `test_race_50_drivers_books_exactly_one` (SLOT-JAI-048), `test_duplicates_20_messages_create_one_hold_and_one_booking`, `test_a_second_concurrent_run_gets_409`, `test_driver_cap_and_mode_are_enforced`, `test_timeout_interrupts_stuck_drivers`, `test_scratch_copy_deleted_even_when_the_run_fails`. `make integrity` after the merge: 335 runs, 0 conflicts. Screens: `docs/ui/build-screens/round3/wp3/` (10 drivers → Booked 1 · Refused 9 · Conflicts 0) |
| D22 | **Booking timeline and ETA what-if**: a per-booking replay to the second (Driver / AI / Code / Database / Person) from the stored D14 traces and DB rows; and `/api/feasibility?eta=` re-running code's feasibility for a hypothetical ETA, with code's "earliest that works" line | Brief decision 2 asks for a message-to-rows trace; the audit (A25/A26) found the client's system can't replay a booking. The what-if shows rule 1 directly: moving the ETA changes code's verdicts, no LLM involved. Both read-only | Merged 2026-11-25 (`build-timeline-whatif`). `web/timeline.py`, `/timeline`, `/whatif`, `/api/feasibility?eta=`. Tests: `test_web_timeline.py::test_fresh_drv006_booking_lists_every_step_in_order_with_tags` (DRV006/SHP1006 → SLOT-JAI-019; AI only reads, picks and words, every decision is Code/Database), `::test_l6_shp1015_handoff_timeline`, `::test_seed_booking_apt1008_shows_seed_history_only`, `::test_timeline_is_read_only`; `test_web_whatif.py::test_no_eta_output_is_unchanged`, `::test_later_eta_removes_the_early_slots_with_domain_reasons` (SLOT_ALREADY_STARTED), `::test_earliest_for_shp1006_matches_the_domain` ("D2 12:00 fits if the truck reaches the gate by 12:20"), `::test_what_if_is_read_only`. Words from another demo session are hidden on the timeline (as `/api/thread`). Screens: `docs/ui/build-screens/round3/wp4/` |
| D23 | **Hosted demo runs on the real system clock; the working DB's dates are shifted to today** at startup and on Reset (whole-day offset, times of day kept; never the seed files). A `SETUHAUL_DEMO_TIME_MODE=snapshot` fallback keeps the old simulated 10:15 clock. Tests, scenarios and eval keep `FixedClock` at the snapshot | Aakash (2026-11-26, notes point 1): no demo or fake time. The seed is a 4 Aug 2026 snapshot, so without the shift every ETA would be months in the past | `demo_time.py` (column registry, whole-day shift in one BEGIN IMMEDIATE, guard against unknown date columns, `prepare_demo_db`, `demo_clock`); midnight rebuild via `/healthz`. Hour-rounded shift rejected: it puts slots outside facility hours from 11:15 and gives the L6 reefer slots it must not have (`scripts/time_of_day_risk.py`). Whole-day shift: 0 slots outside hours at every hour, race contested 08:00–19:00, L6 escalates all day. Tests: `test_guard_fails_on_an_unknown_date_column`, `test_shift_moves_every_date_column_by_the_same_offset`, `test_every_slot_stays_inside_its_facility_hours_on_the_target_day`, `test_feasibility_on_the_shifted_copy_equals_the_original`, `test_l6_reefer_still_escalates_at_any_hour`, `test_screens_on_the_shifted_day_match_the_snapshot`, `test_day_rollover_rebuilds_the_copy_without_a_reset`, `test_snapshot_mode_behaves_exactly_as_before`. Merged 2026-11-26: 906 tests, lint clean, scenarios 6/6. **Best demo window 10:00–19:00 IST**; DRV006 must name Jaipur after 12:00 (also drives SHP1021) |
| D24 | **Full portal redesign; Stage removed.** One app shell (sidebar of services, top tabs, per-app welcome banner, KPI tiles, cards) with Driver (web app + floating assistant widget), Docks, Shipments (read-only), Analytics, Timeline, What-if, Lab. Supersedes D19's look and D17's stage | Aakash (2026-11-26) still disliked the UI and gave reference screenshots (`docs/ui/round4/reference/`) and notes (points 2, 5, 6): a familiar role-based portal, a proper driver flow, no Stage tab. No behaviour change, so rule 1 holds | One shell (`static/portal.css`, `js/shell.js`) replacing calm/tokens/ui/xray CSS; `/driver` (trip card, appointment strip, read-only journey stepper, code's slot verdicts, floating assistant with Talk to a person via the normal DRIVER_REQUEST escalation, voice unchanged), `/docks`, `/shipments` + read-only `GET /api/shipments`, `/how-it-works`; `/chat`→`/driver` and `/board`→`/docks` 308 redirects; `/stage` and `/api/replay/l4` removed. Quick replies built from the clock and naming the city (D23). Tests: `test_web_portal.py` (`test_shell_lists_only_the_apps_that_exist`, `test_no_hard_coded_snapshot_date_in_static`, `test_driver_js_reads_only_and_books_only_through_the_chat`, `test_driver_suggestions_are_relative_to_the_clock_and_name_the_city`), `test_web_shipments.py` (`test_endpoint_never_writes`, `test_hold_from_the_chat_shows_with_its_expiry`), `test_stage_and_its_replay_are_gone`, `test_old_pages_redirect_into_the_portal`. Headless Chrome: real-clock race DRV006 vs DRV013 on SLOT-JAI-007 (one booking, loser refused with 3 options), SLOT-JAI-019 race in snapshot mode, DRV015/SHP1015 PERISHABLE_URGENT hand-off; screenshots `docs/ui/build-screens/round4/`. Merged 2026-11-26: 943 tests, lint clean, scenarios 6/6, integrity 0 conflicts |
| D25 | **Coordinators can create a shipment** (`/shipments` → Plan new shipment → `POST /api/shipments`): code validates driver, vehicle, weight, dock type and ETA against the DB, writes the row atomically with an idempotency key and an audit record, and never books or holds a dock (booking stays in the driver flow; **amended by D29**: code now books the planned ETA's first feasible slot right after the create). The new load's timeline starts with "Shipment created" | Aakash (2026-11-26, notes point 8): a live end-to-end flow that really adds records. Keeping booking out of creation leaves capacity integrity untouched | `planning.py` (`validate` pure, `create_shipment` the only writer: one BEGIN IMMEDIATE, next SHPnnnn / ORD-YYMMDD-NNN, status ASSIGNED like seed SHP1018/1020/1021), `003_shipment_events.sql` (audit row: actor, source, fields, unique idempotency key, request hash); `POST /api/shipments` 201/200 replay/409/422/400, `GET /api/shipments/form`. Driver app passes the open load as `shipment_id`; `identify` uses it only as a tie-break among the driver's own live loads (D15 unchanged otherwise). Tests: `test_each_rule_is_a_422_naming_its_field`, `test_retry_with_the_same_key_returns_the_same_shipment_and_one_row`, `test_two_concurrent_creates_with_different_keys_get_distinct_ids`, `test_full_live_flow_create_chat_hold_yes_booking_on_the_timeline`, `test_reset_demo_removes_created_shipments_and_the_guard_still_passes`, `test_driver_app_selection_resolves_the_load_for_a_driver_with_several`, `test_a_selection_that_is_not_the_drivers_load_is_ignored`. Headless Chrome on the real clock: create SHP1022 → timeline → driver app → hold → booking on SLOT-JAI-008 (`docs/ui/build-screens/round5/`). Merged 2026-11-26: 1019 tests, lint clean, scenarios 6/6, integrity 0 conflicts |
| D26 | **Human review page `/cases`**: a live queue of hand-offs; a reviewer takes a case (guarded UPDATE of `handoffs.taken_by`), sees code's ranked slots for that truck (FEASIBLE, then NEEDS_APPROVAL with reasons), books one through the same `hold_option`/`confirm_hold` path (re-check at commit, manager approval recorded for NEEDS_APPROVAL), messages the driver, and resolves with an outcome; every action audited and on the timeline | Aakash (2026-11-26, notes point 12): a person must be able to act live on escalations and give the driver a suitable slot. A person picks, code books, so capacity integrity is unchanged | Spec [round6-human-review-spec.md](specs/round6-human-review-spec.md). `004_case_actions.sql` (`case_actions`: actor, action, payload, result, unique idempotency key, request hash; `case_resolutions`: one per case; nullable `holds.approved_reasons`), `domain/review.py` (pure ranking: FEASIBLE by earliest start then dock-type match, then NEEDS_APPROVAL with code's reasons, INFEASIBLE last; never changes a verdict), `casework.py` (each action is one BEGIN IMMEDIATE with its audit row; Idempotency-Key replay / 409 on another body / 400 without), `web/cases.py` + `cases_routes.py` (GETs run `PRAGMA query_only`). **Take:** `UPDATE handoffs … WHERE taken_by IS NULL`, loser 409 "Already taken by X". **Sub-decision 1, manager approval:** `hold_option`/`confirm_hold` take optional `approved_reasons` (default None = the driver flow's FEASIBLE-only rule, unchanged). A NEEDS_APPROVAL slot is held only if the fresh re-check gives NEEDS_APPROVAL and every reason is in `APPROVAL_REASONS` and approved; the approval must be given at hold and again at commit; INFEASIBLE is never booked. **Sub-decision 2, source:** reviewer bookings write `booking_source = MANUAL_OVERRIDE` and cancel the old appointment as "Replaced by coordinator booking {id} ({reviewer})"; defaults keep DRIVER_CHAT. **Sub-decision 3, typed ETA:** a reviewer may book on a typed ETA; code re-checks at commit against it, and the same transaction records it as the agreed ETA (`eta_updates` OPERATIONS_OVERRIDE, HIGH, `shipments.latest_eta_ts`), shown on the timeline as Database. **Driver side:** code-built confirmation (D5 gate-by, D8 check), thread → CONFIRMED, `/driver` polls `GET /api/driver/messages` every 3 s. Tests: `test_review.py` (`test_feasible_first_then_needs_approval_then_infeasible`, `test_the_ranking_never_changes_a_verdict`, `test_queue_order_urgent_first_then_oldest`), `test_capacity_approval.py` (`test_without_approval_needs_approval_is_still_refused`, `test_partial_approval_is_refused`, `test_infeasible_is_refused_whatever_is_approved`, `test_the_approval_must_be_given_again_at_commit`, `test_driver_flow_defaults_are_unchanged`), `test_web_cases.py` (SHP1015 evening: no FEASIBLE, reason counts; SHP1006: SLOT-JAI-019 first; SHP1016: D6 only; ETA 21:00 → SLOT-JAI-014/028/042/056 NEEDS_APPROVAL; every GET leaves row counts unchanged), `test_web_case_actions.py` (`test_concurrent_takes_one_wins_the_rest_get_409`, `test_a_slot_a_driver_booked_a_moment_ago_is_taken_by_other_and_nothing_is_written`, `test_needs_approval_needs_the_flag_and_a_reason_then_books_and_audits`, `test_booking_on_a_typed_eta_records_it_as_the_agreed_eta`, live flows DRV006 book → BOOKED and DRV015 PERISHABLE_URGENT → NO_SLOT_TODAY). Headless Chrome, Driver DRV015 + Cases windows: `docs/ui/build-screens/round6/`. Merged 2026-11-26: 1080 tests, lint clean, scenarios 6/6, integrity 335 runs / 0 conflicts. 0 paid calls |
| D27 | **Hand-offs are started by code, and an escalated thread can return to the agent.** (1) The model may escalate only for a driver request, a safety issue or contradictory records; any other reason is refused and logged. (2) When an escalated thread gets new details (a time, a delay, a window, a shipment reference, a delay/options request), code reads its latest case: resolved on `/cases` with any outcome but CANCELLED_LOAD → back to the agent, which writes nothing to the case; untaken with NO_FEASIBLE_SLOT, SHIPMENT_UNRESOLVED or LLM_FAILURE → the agent closes it as `/cases` does (one BEGIN IMMEDIATE, guarded take, TAKE + RESOLVE audit rows, outcome OTHER, note "Driver sent new details…", actor `setuhaul-agent`) and takes the thread back; anything else (taken by a person, SAFETY, DRIVER_REQUEST, NEEDS_APPROVAL, PERISHABLE_URGENT, CONTRADICTORY_DATA) stays with a person. (3) The question limit searches from the backend ETA (LOW) when the shipment is known, instead of an LLM_FAILURE hand-off (D12 amended) | Live demo bug (Dec 2026): "I might be late" got "a person has your case" instead of slots, although the capacity layer returned options for every inbound Jaipur shipment in the day except SHP1015. Three causes in `agent/loop.py`: the model picked NO_FEASIBLE_SLOT without searching (the LLM deciding capacity, rule 1); a web thread (one per browser session per driver) stayed ESCALATED for the rest of the session, even after a coordinator closed the case on `/cases`; the third question escalated a known shipment as LLM_FAILURE (wrong label). Rule 6 still holds: only cases a new time can change go back, and a person's case stays theirs | `domain/review.handback` (pure), `AGENT_ACTOR`/`AGENT_NAME`; `casework.agent_close`; `loop._guard` (escalate reasons), `loop._reopen` (trace step `reopen`, picked and decided by code), `loop._question_limit`; `domain/eta.backend_estimate`, `SearchInput.backend_eta`; `replies.planned_arrival_note`; prompts: escalate enum = the three reasons, CHOOSE_SYSTEM "never escalate for capacity". `/cases` shows "resolved by the SetuHaul agent"; `web/cases.reviewer_names` never contains the agent; `analytics` excludes agent closures from "Cases resolved by a person", pickup and resolve minutes, and counts them as "Cases the agent took back"; `/timeline` tags the agent's case actions and the reopen as Code. Tests (written failing first): `tests/conversation/test_loop_handback.py` (THR003/DRV013/SHP1013): `test_model_escalating_no_feasible_slot_is_refused_and_search_shows_options`, `test_every_reason_the_model_may_not_use_is_refused` (7 cases), `test_no_slot_thread_reopens_on_a_new_time_with_audit_entries`, `test_safety_and_talk_to_a_person_stay_escalated`, `test_case_a_person_has_taken_stays_with_that_person` (CON003), `test_driver_will_call_returns_the_thread_and_the_agent_writes_nothing`, `test_cancelled_load_stays_closed`, `test_coordinator_cannot_take_a_case_the_agent_closed` (409 "resolved"), `test_nobody_can_act_as_the_agent_on_cases` (422), `test_driver_vague_three_times_gets_slots_from_the_backend_eta`; on the real seed: `test_drv013_vague_three_times_gets_real_slots_from_the_backend_eta` (ETA008 11:00, LOW), `test_drv015_reefer_escalates_perishable_and_stays_after_a_new_time` (L6), `test_timeline_shows_the_reopen_and_the_agents_close_as_code`; `test_review.py` hand-back table; `test_eta.py` backend ETA; `test_analytics.py::test_cases_the_agent_closes_are_not_counted_as_human_reviews`. 1132 tests, lint clean, scenarios 6/6, integrity 335 runs / 0 conflicts. **Known limit (not fixed):** in system time mode no slots are left for today after about 21:00 IST, so evening chats still escalate, correctly; use snapshot time mode for evening demos |
| D28 | **The Docks page shows one facility at a time, with a Jaipur / Gurugram switcher.** `/api/board` also returns `facilities` (active rows of `facilities`, by id). The switcher reloads `/docks?facility=<id>`; no parameter means Jaipur (`DEFAULT_FACILITY`), and an unknown id goes back to `/docks` | Mentor demo (2026-12-06): Docks showed only Jaipur, although Gurugram has 3 docks, including the reefer dock DOCK-GGN-D3. One facility per screen keeps the KPI tiles, Needs attention and the X-Ray lens scoped to that facility. Reloading, rather than swapping rows, means the keyed board never mixes two facilities' docks. Read-only, so capacity code is unchanged | `web/board.py` (`facilities`), `static/docks.html` (`#facs`, `?facility=`). Tests: `test_web.py::test_board_lists_every_active_facility`, `::test_board_for_gurugram_shows_its_own_docks_and_slots` (DOCK-GGN-D3 REEFER, SLOT-GGN-080…106, unknown id 404), `test_web_portal.py::test_docks_switches_facility_from_the_url`. Headless Chrome at the snapshot: Jaipur 6 docks, 47 of 79 free; Gurugram 3 docks, 21 of 27 free |
| D29 | **A shipment planned on the portal is booked by code at once** (amends D25). After the create commits, `plan_booking.book_new_shipment` runs the driver chat's own search for the planned ETA (`tools.search_options`: feasibility, then priority) and books the top-ranked FEASIBLE option through the guarded `hold_option` → `confirm_hold` path (re-check at commit, partial unique index), booking source PLANNER, no thread. A slot taken between search and hold → the next option; all tried options lost that way → a fresh search (at most 5). No FEASIBLE option → no booking and a hand-off case for a person with the chat's reason (PERISHABLE_URGENT for a temperature-controlled load, NEEDS_APPROVAL, else NO_FEASIBLE_SLOT). Two transactions after the create, each atomic, every key derived from the request's Idempotency-Key (`plan:<key>:…`), so a retry replays the same booking or case. A later delay still goes through the chat: new slots, and the booking moves only after the driver's YES (decision 5 unchanged; Rishi chose this over auto-rebooking, 2026-12-06). The form lists only drivers whose carrier has a refrigerated truck for the weight when the dock type is REEFER (`reefer_capacity_kg`); the server already refused a dry truck | Rishi (2026-12-06): a planned load showed "open chat to get a slot" instead of a dock, and a REEFER load offered drivers who can't carry it. A planner's load should arrive with an appointment, as the seed's 18 PLANNER bookings do. Code still decides capacity (rule 1): same search, same guarded path, same index; when no safe slot exists a person decides (rule 6). Two transactions instead of one: the create stays exactly as D25 wrote it, and a crash between them leaves a planned load with no booking, which a retry with the same key completes | `src/setuhaul/plan_booking.py`, `POST /api/shipments` → `booking`, `GET /api/shipments/form` drivers `reefer_capacity_kg`, `static/js/shipments.js` (`drivers()`, toast), `web/timeline.py` (`_plan_events`: Code step + rows, note). Tests (written failing first, `test_web_create_shipment.py`): `test_create_books_the_first_feasible_slot_for_the_planned_eta` (ETA 14:30 → SLOT-JAI-008, D1 15:00, PLANNER), `test_a_retry_returns_the_same_booking_and_books_once`, `test_reefer_load_is_booked_on_the_reefer_dock` (DRV011/VEH005, 15:30 → SLOT-JAI-065, D5 16:00), `test_reefer_load_with_no_slot_is_created_and_handed_to_a_person` (18:30, D5 down DEVT002 → PERISHABLE_URGENT URGENT case, no thread), `test_concurrent_creates_for_the_same_eta_book_different_slots` (6 threads, 6 distinct slots), `test_form_lists_each_drivers_reefer_capacity` (CAR003 17,500 kg, CAR002 18,000, CAR001/CAR004 0), `test_full_live_flow_create_chat_hold_yes_booking_on_the_timeline` (PLANNER booking untouched through options and hold, replaced at YES), timeline tests. 1144 tests, lint clean, scenarios 6/6, integrity 335 runs / 0 conflicts |
| D30 | **Liquid Glass look and one brand palette** (presentation only). A `glass.css` layer loaded after `portal.css` and a `js/glass.js` motion script on the nine portal pages: clear glass with no blur (shape drawn by a bright rim and inner highlights; layers that float over content get a plain tint for legibility), a glass capsule that glides between top tabs and hops directly between sidebar rows, a hover lens on the tabs, sidebar and segmented controls, a gentle hover zoom on every button, cross-document page fades (View Transitions; other browsers navigate as before). Colour: one brand, indigo `#4F46E5` with sky `#0EA5E9` only as glow, slate ink; every app uses it (no per-page hues). Status colours stay separate and only in pills, badges and slots: green booked, amber held, red urgent, sky info. Data surfaces (dock timeline grid, sticky gutters) stay solid | Aakash (2026-12-06): keep the structure but add an Apple-style Liquid Glass look with smooth motion, readable in light and dark mode; then cut the many page colours to a 2–3 colour palette with status colours kept apart. Indigo: white on it is 6.3:1 and no status colour shares its hue (research: Apple HIG, Radix, Material 3, Carbon, Linear, Vercel Geist, WCAG 1.4.1/1.4.3/1.4.11). SVG refraction was tried and dropped (Chromium-only, mis-paints with opacity and transforms). No behaviour change, so rule 1 holds | `static/glass.css`, `static/js/glass.js` (never changes data, routes, ARIA state or what a click does; honours `prefers-reduced-motion`, `prefers-reduced-transparency`, `forced-colors`), two lines in each portal page. `make test` 1144 passed (unchanged), lint clean. Headless Chrome, light and dark: page screenshots, sidebar hop, tab glide, sidebar hover sweep (one lens, no overlap), page crossfade; captures kept outside the repo (shared with Aakash on 2026-12-06) |
| D31 | **A public copy of the demo on Render, with no passcode; the Fly site stays as it is (amends D16).** https://setuhaul-fde-rrfh.onrender.com is a Render web service (Docker, `main`, Singapore, one instance) built from the same Dockerfile, with no `SETUHAUL_DEMO_PASSCODE`, so anyone with the link can use it. Env: `ANTHROPIC_API_KEY` = the FDE team's OpenRouter key, `ANTHROPIC_BASE_URL`, `SETUHAUL_LLM_PROVIDER=openrouter`, `SETUHAUL_LLM_MODEL`, `SETUHAUL_MAX_TURNS_PER_SESSION=30` (as in `render.yaml`, minus the passcode). Not Vercel: a serverless host runs many copies with separate disks, which breaks the one-SQLite-file guarantee (D16). The Fly site keeps its passcode for mentors | Rishi (2026-12-08) wants a portal without a passcode to link from a LinkedIn post. Opening the Fly site was blocked: the token on hand belongs to an organisation that can't see `setuhaul-fde-demo`. Render was already the documented alternative (D16, runbook), reads `PORT`, and runs one instance. **Known risks:** the 30-message cap is per browser cookie, so it isn't a spend cap; spend is bounded only by the key's credit, which the FDE team owns. A shared board: any visitor can Reset demo for everyone. A Free instance sleeps when idle and restarts with fresh data | Live checks 2026-12-08 ~15:17 IST on `afe9727`: `/healthz` 200 (`time_mode` system, `data_date` 2026-12-08, model `anthropic/claude-opus-5.5`); `/` → `/driver` with no login; `/driver`, `/docks`, `/shipments`, `/cases`, `/analytics`, `/timeline`, `/whatif`, `/lab`, `/how-it-works` all 200 with no passcode; `/api/board?facility_id=FAC-GGN-01` returns Gurugram (D28); `/static/glass.css` 200 (D30); Lab race 50 drivers → 1 booked, 49 refused, 0 conflicts; one chat message DRV006 ("Traffic after Shahpura. Reaching Jaipur in about 1 hour…") answered in ~24 s, state IDENTIFIED, turns_left 29 (2–3 paid calls). Two-tab race through the chat not run on Render (Lab race covers integrity) |
