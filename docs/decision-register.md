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
**Evidence.** `domain/eta.py` tests on SHP1013 (LOW, "late by one hour"), SHP1017 (range 12:30–13:00)
and SHP1006 (MEDIUM) *(pending evidence)*. Buffers are settings (`SETUHAUL_ETA_BUFFER_*`).
**Status:** working assumption: the buffer sizes are ours.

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

**Reason.** Many rules apply at once (brief p. 8), and an empty row isn't proof of fit (A14).
**Evidence.** A written check on three shipments: SHP1010, SHP1015, SHP1016 (ladder L3)
*(pending evidence)*.
**Status:** pending evidence.

### 5. What does "available" mean while another driver is deciding?
**Answer.** Every needed slot is OPEN, has no outage, and has **no ACTIVE claim**. A slot another
driver has *held* is not available. One that was only *shown* to them still is.
**Reason.** Two readers can see one slot (brief p. 4). Only a claim reserves it.
**Evidence.** `ux_active_claim_per_slot`; `tests/integration/test_migrations.py`; concurrency
tests *(pending evidence)*.
**Status:** decided (schema), pending evidence (races).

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
**Evidence.** [state-model.md](state-model.md) §1–2; capacity tests *(pending evidence)*.
**Status:** working assumption: TTL (U4).

### 7. How do you order simultaneous requests when capacity runs short?
**Answer.**
- **Booking:** first confirm wins. The database enforces it, and every loser hears why.
- **Offers:** a scarce reefer or heavy slot is **not offered** to a truck that has a feasible
  standard option, so trucks with no alternative keep their only choices.
- **Ranking:** options are ranked earliest first, and at most 3 are shown.
- **Override:** the planner can always override.

**Reason.** It's simple to defend, and it doesn't hide a ranking from drivers. The written
priority policy is unknown (U2).
**Evidence.** Scenario L4 (SHP1006, SHP1009, SHP1012, SHP1013, SHP1014) and the policy check in
`eval/` *(pending evidence)*.
**Status:** working assumption (U2).

### 8. When does the facility schedule recalculate, what is fixed, and what is the objective? (optional)
**Answer.**
- **When:** it recalculates on an ETA update or a gate check-in, when the agent calls `propose_sequence`.
- **Fixed:** trucks already unloading (SHP1002), and confirmed slots unless a change gains enough.
- **Objective, in plain words:** less total waiting, fewer missed appointments, fewer changes to
  slots already promised to drivers.
- **Method:** a greedy dispatch with a transparent score, compared with first-come-first-served.
- **Limit:** the tool only proposes. It never books.

**Evidence.** `src/setuhaul/scheduling/`, with the comparison in `eval/out/scheduling.json` on L7
(SHP1002–SHP1006) *(pending evidence)*.
**Status:** pending evidence.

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
| Shipment still unresolved after 2 questions (A18) | coordinator |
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
  when no shipment is known, otherwise LLM_FAILURE
- the turn cap (`test_turn_cap`)

**Status:** decided.

### 13. How will you prove the system did not double-book capacity?
**Answer.** `make integrity` runs concurrent races on a working copy, each 100 times:
- 10 and 50 drivers on one slot
- multi-slot vs single-slot overlap
- 20 retries of one key, plus an A20 duplicate
- a hold expiring during a confirm
- an outage arriving between showing and confirming

After every run, an invariant query checks that no slot has more than one ACTIVE claim, every
booking has its appointment, and the seed's own indexes hold.
**Evidence.** `tests/concurrency/` and `eval/out/integrity.json` *(pending evidence)*.
**Status:** pending evidence.

---

## Our design decisions

| # | Decision | Reason | Evidence |
|---|---|---|---|
| D0 | Scenario "now" is **10:15 on 4 Aug**. The L6 evening case runs at **16:30** | The audit found no single snapshot time (A01). 10:15 ends the main cluster and is where the audit judges staleness | `clock.SNAPSHOT_TS`, `EVENING_TS`; `tests/unit/test_clock.py` |
| D1 | Our own conversation loop on the Messages API, not Managed Agents | Tools need local SQLite transactions. The state machine must guard every call. Tests need a fake LLM for deterministic replay | `agent/llm.py` (FakeLLM), `agent/anthropic_llm.py`: `claude-opus-5-5` through `beta.messages`, server-side refusal fallback, structured outputs for extraction, strict tools with `tool_choice` auto (`tests/conversation/test_anthropic_llm.py`) |
| D2 | Default model `claude-opus-5-5`, effort `medium` (a setting) | The most capable model for extracting messy text and choosing tools. Cost is the user's call | `config.py`, `tests/unit/test_config.py` |
| D3 | Per-slot claims with a partial unique index (I5) | One guard covers single-slot, multi-slot, holds and seed bookings. SHP1005, SHP1009 and SHP1014 need 75 min on 60-min slots | `001_capacity.sql`, `test_migrations.py` |
| D4 | Dock turnover **0 min** by default (I4, U14) | D6 has 90-min slots for 90-min heavy unloads. At +10 min, every heavy load and 13 of 21 shipments stop fitting. We ask the planner for the real value | `.env.example`, a readout question |
| D5 | Gate-to-dock **10 min**, and every confirmation says "reach the gate by" (I7) | Drivers need a gate time, not just a slot time. No data contradicts 10 min | `config.py` |
| D6 | Hold TTL **5 min** | Long enough to read and reply. Short enough not to block capacity during a spike | `config.DEFAULT_HOLD_TTL_SECONDS` |
| D7 | Code owns the thread state machine. The LLM picks a tool only from the set allowed in the current state | Brief p. 3: workflow vs agent, choose the simplest that works. The LLM can't skip a step | state-model §3; `agent/state.py`; `test_state_table_matches_state_model`, `test_disallowed_tool_is_refused`, `test_l1_model_cannot_hold_without_a_pick`, `test_no_booking_without_a_clear_yes` |
| D8 | Code supplies every time and dock in a reply, and a check rejects any that code didn't supply | The LLM's worst failure becomes bad wording, never a wrong promise | `agent/replies.py` `check()`: missing fact, or a dock or time code didn't supply (12h forms allowed). One re-word, then the template. `test_reply_check_*`, `test_reply_check_falls_back_to_template` |
| D9 | We never read availability from `v_slot_availability`, and never read ETAs from `v_latest_eta` | A14 (17 unusable slots shown as available), A07 (misreports) | `repo.py` docstrings |
| D10 | CAPACITY_REDUCTION events don't block a slot | What a reduction removes is unknown (U6, A11). Blocking would hide capacity the warehouse may have | state-model §1 |
| D11 | Seed bookings claim only their booked slot | Claiming overrun slots would collide with other seed bookings (A13). We report the conflict instead | `test_backfill_does_not_claim_overrun_slots` |
| D12 | The hosted demo: FastAPI driver chat and live dock board, a passcode, a turn cap, `SimulatedClock` from the snapshot | The mentors can try it themselves. API spend stays bounded | `web/` *(pending evidence)* |
