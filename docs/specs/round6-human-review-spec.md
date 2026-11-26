# Round 6 / WP8: Human review: a live case queue where a person resolves escalations and books the right slot

**Asked by Aakash, 2026-11-26** (his notes point 12, `docs/ui/round4/reference/08-*.jpg`). **Owner: Rishi**
(Aakash handed it over). Branch `build-human-review`. Decision D26 (Pending). Code freeze Sat 28 Nov 15:00.

> "I need a human review page where the human can see the list of cases which need review, act on them live,
> and give the driver a suitable slot."

## Today
- Escalations already create a `handoffs` row (`001_capacity.sql`: reason_code, urgency, recipient_contact_id,
  delivery_status, `record_json` = summary / facts / recommended_action, created_at). `taken_by` / `taken_at`
  exist but **nothing writes them**. `/docks` shows open hand-offs read-only under "Needs attention";
  `/api/handoff/{id}` was never built.
- Code already ranks slots per truck: `web/feasibility_view.lens()` / `domain/feasibility.py` give every slot a
  verdict (FEASIBLE / NEEDS_APPROVAL / INFEASIBLE) with reasons; `APPROVAL_REASONS` =
  `STARTS_AFTER_LAST_START`, `FINISHES_AFTER_CLOSE` (a manager may approve those).
- Booking goes through `capacity.hold_option` → `confirm_hold` (BEGIN IMMEDIATE, partial unique index,
  re-check at commit). The driver's chat thread is `chat_threads` / `chat_messages` / `thread_state`.

## What to build
**Page `/cases`** (new app "Cases" in the portal sidebar, its own colour, badge with the open count), in the
portal design (`static/portal.css`, `js/shell.js`), like the other apps: welcome banner, KPI tiles
(Open · Urgent · Taken by me · Resolved today · median minutes to pick up), then:
1. **Queue** (left/top): tabs Open · Mine · Resolved. Each row: urgency pill, reason in plain words
   (PERISHABLE_URGENT → "Perishable load, no slot fits", DRIVER_REQUEST → "Driver asked for a person", …),
   shipment + driver, facility, waiting time ("12 min"), taken by. Sorted URGENT first, then oldest.
2. **Case view** (right/detail) for the selected case:
   - trip card (driver, vehicle + type, cargo, ETA vs plan, dock type needed), the hand-off record
     (summary, what the bot tried, recommended action, who was notified);
   - the chat so far (read from the thread, same visibility rule as `/timeline`);
   - **Suggested slots, ranked by code**: FEASIBLE slots first (earliest start after the truck's gate time,
     then dock type match), then NEEDS_APPROVAL slots marked "needs manager approval" with code's reason;
     INFEASIBLE hidden behind "show all" with reasons. The ranking is a pure, tested domain function, never the LLM.
     An ETA field lets the reviewer re-run it for a new ETA (reuse the what-if `eta` path).
3. **Actions** (all code-validated, all audited, all idempotent with an `Idempotency-Key`):
   - **Take case** → writes `handoffs.taken_by` / `taken_at` with a guarded `UPDATE … WHERE taken_by IS NULL`
     (two reviewers → one wins, the other gets 409 "already taken by X").
   - **Book slot for the driver** → `hold_option` + `confirm_hold` through the **same capacity code** (re-check at
     commit; a slot taken a moment ago returns TAKEN_BY_OTHER and the list refreshes). NEEDS_APPROVAL slots need
     a "Manager approval" checkbox plus a reason, recorded in the audit. Cancels the old appointment exactly as
     the driver flow does.
   - **Message the driver** → appends a reviewer message to the driver's chat thread (shows in `/driver`'s
     assistant as "Coordinator (name)"); booking a slot also sends a code-built confirmation with dock, gate-by
     time and slot time (D5, D8 rules: 24h HH:MM digits only).
   - **Resolve** with an outcome (BOOKED / DRIVER_WILL_CALL / NO_SLOT_TODAY / CANCELLED_LOAD / OTHER) and a note.
   - **Release** (un-take) and **Re-escalate** (urgency → URGENT, with a note).
4. **Live:** the queue and the open case refresh every few seconds (poll, or SSE if simple), so a new
   escalation from a driver appears without reloading, and a booking shows on `/docks` and `/shipments`.
5. **Timeline + analytics:** every action appears on `/timeline?shipment_id=` tagged **Person**; `/analytics` gets
   human-review numbers (open, resolved, minutes to pick up, minutes to resolve, outcomes).

## Data
New migration `004_case_actions.sql` (never edit `001_capacity.sql`): `case_actions(action_id, handoff_id,
actor, action, payload_json, idempotency_key UNIQUE, request_hash, created_at)` and, if needed,
`handoffs`-side resolution columns via a new table `case_resolutions` (or columns added by ALTER in 004).
Register every new date column in `demo_time.py` (the guard test fails otherwise) and add new run-time tables to
its run-time list. Reset demo clears them. Reviewer identity: a name picker ("Anita Joshi, shift manager",
"Demo desk"…) from `facility_contacts`, no real auth (the passcode gate stays).

## Rules
- CLAUDE.md, rule 1 first: **code decides capacity**. A person can pick a slot, but only code books it, with the
  same guards. No LLM call on this page; no paid calls (FakeLLM in tests).
- Read-only endpoints prove it with row counts; write endpoints are atomic (BEGIN IMMEDIATE) and idempotent.
- Time only from the injected clock (real clock, D23); config from `Settings.from_env()`; log with `bind(...)`.
- Frozen: `contracts.py`, `001_capacity.sql`, `data/*`.

## Tests first (cite seed IDs)
- Ranking: SHP1015 (L6 reefer, evening) → no FEASIBLE, reefer slots after close shown as NEEDS_APPROVAL with
  `FINISHES_AFTER_CLOSE` / `STARTS_AFTER_LAST_START` if the data gives them, else empty with the reason counts;
  SHP1006 → earliest FEASIBLE first; dock type mismatch never FEASIBLE (SHP1016 heavy → D6 only).
- Take: two concurrent takes → one 200, one 409; idempotent retry → same result.
- Book: reviewer books a FEASIBLE slot for an escalated driver → appointment CONFIRMED, `integrity_violations()`
  empty; a slot booked by a driver a moment earlier → TAKEN_BY_OTHER, nothing written; NEEDS_APPROVAL without the
  approval flag → 422; with it → booked and audited.
- Message: appears in the driver's thread and `/api/thread/{id}`; booking confirmation passes the D8 check.
- Resolve / release / re-escalate state rules (can't resolve an untaken case; can't book a resolved case).
- Live flow with FakeLLM: DRV015 escalates (PERISHABLE_URGENT) → case appears in the queue → reviewer takes it →
  books a slot (or resolves NO_SLOT_TODAY) → driver sees the coordinator message → timeline lists every Person
  action → analytics counts move. `make integrity` still 0 conflicts.
- Headless Chrome against a local FakeLLM server: two windows (Driver DRV015 and Cases) showing the case
  arrive live and the booking reach the driver. Screenshots `docs/ui/build-screens/round6/`.

`make test`, `make lint`, `make scenarios` (6/6), `make integrity` (0; restore `eval/results/integrity.json`) before
every push. Checkpoint early (queue + case view read-only), then actions. Never merge to main without review.
Effort estimate: 6–8 h.
