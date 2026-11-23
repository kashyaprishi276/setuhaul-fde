# Build plan: SetuHaul driver exception service

**Status:** APPROVED 2026-11-24. Deadline **Sat 28 Nov, evening**: the full agreed MVP, deployed.
Claude orchestrates: it builds each phase with parallel agents in git worktrees, then reviews,
integrates and gates it.
**Scope:** the agreed MVP in [STATUS.md](../STATUS.md#ideas-agreed-scope-decided-2026-11-24) (I1–I9),
and the six deliverables in the brief (p. 5).
**Rules:** [CLAUDE.md](../CLAUDE.md). Code decides capacity, the LLM never does. Write tests first,
cite seed IDs, and record every design choice in the decision register.

---

## 1. What "done" means

The product is done when each brief measure (p. 9) has a number from our own run, and each one
meets its target from the Problem Definition Sheet:

| Measure | Target | Proved by |
|---|---|---|
| Conflicting or duplicate allocations | **0** over 100+ concurrency runs, including retries, duplicates and multi-slot claims | `make integrity` |
| Options later found infeasible | **0** confirmed infeasible. 100% of shown options re-checked at commit | integrity tests and scenario metrics |
| No-slot escalations handled correctly | **100%** with a complete hand-off record and a recipient that exists | scenario L6 and escalation tests |
| Priority-policy violations | **0** against our written policy | scenario L4 and policy check in `eval/` |
| Driver clarification turns | **0** questions about facts the DB holds. Median ≤ 2 | scenario transcripts and `eval/` |
| Time to usable outcome | median ≤ 4 driver turns | `eval/` |
| Share resolved without takeover | 100% of eligible cases. The overall share is reported | `eval/` |
| Waiting after reschedule, slot utilisation | reported, compared with the original plan | `eval/` |

Plus the six hand-ins: the audit (done), the decision register, the prototype, the scenario run,
the integrity proof and the client readout.

---

## 2. Architecture

```
 Driver text ──► Conversation layer (LLM)                          ◄── extraction + wording only
                 • extract facts into a typed schema (structured outputs)
                 • choose ONE tool from those allowed in the thread's current state
                 • write the reply; code inserts times/docks as digits
                        │ typed tool call (pydantic in/out, idempotency key)
                        ▼
                 Tools layer  (src/setuhaul/tools/)                 ◄── thin, typed, logged
                        │
                        ▼
                 Domain (pure, no I/O)          Capacity layer (DB, atomic)
                 eta · feasibility · priority   holds · booking · expiry
                        │                                │ BEGIN IMMEDIATE + conditional writes
                        ▼                                ▼
                 SQLite working copy  (seed tables + our tables via migrations)
                        │
                        ▼
                 Escalation: hand-off record → ops queue (recipient must exist: A22)

 Web layer (src/setuhaul/web/): FastAPI driver chat + live dock board, passcode, SimulatedClock
```

Layering as built: `repo.py` (reads) · `domain/` (pure) · `capacity.py` (the only writer) ·
`escalation.py` · `tools/` · `agent/` · `scheduling/` · `web/`. Types are in `contracts.py`.

**The thread state machine is code.** Each thread has a state (`NEW → IDENTIFIED → OPTIONS_SHOWN →
HELD → CONFIRMED`, plus `ESCALATED` and `CLOSED`). Each state allows a fixed set of tools. If the
LLM asks for a tool its state doesn't allow, code refuses and logs it. So the LLM *picks* a tool,
but it can't skip a step (rule 1, brief p. 3: "workflow vs agent").

### Our own tables (migrations on the working copy only; the seed is never touched)

| Table | Purpose |
|---|---|
| `slot_claims` | **One row per slot** a hold or booking covers (I5). Partial unique index: one active claim per `slot_id`. A migration backfills a claim for every live seed appointment, so a single index guards every slot |
| `holds` | One hold: shipment, its claim rows, `expires_at` (TTL), idempotency key |
| `processed_messages` | Inbound idempotency: one row per `external_message_id`, plus a content fingerprint to catch A20 (the same text resent with a new ID) |
| `tool_calls` | Audit log: key, tool, input, output, result. A replayed key returns the stored result |
| `thread_state` | Conversation state per thread: state, extracted facts, options shown (with the version of each) |
| `handoffs` | Escalation records (decision 10) |

**Expiry is lazy, with no background job.** Every claim transaction first marks holds whose
`expires_at ≤ clock.now()` as expired, then tries to claim. The clock is injected, so tests can
"jump" time.

**Booking = appointment row plus claims, in one transaction.** We write the `appointments` row
(the system of record, guarded by the seed's own unique index), and in the same transaction we
convert the hold's claims to `BOOKING`. If either fails, both roll back.

### LLM integration (decision D-A and D-B below)

- **Our own loop on the Messages API** (Anthropic Python SDK, pinned), **not Managed Agents.**
  Reasons: the tools need our local SQLite transactions, and the thread state machine must guard
  every call. Tests and scenario replays must be **deterministic**, so we inject a fake LLM client
  and record real runs. Managed Agents would host the loop for us, but it is in beta, bills
  session runtime, and puts the loop outside our tests.
- **Extraction:** structured outputs into a pydantic schema (`DriverFacts`: shipment hints, ETA
  text, ETA range, confidence cues, delay reason, constraints like "leave by 13:30", option choice,
  language).
- **Tool choice:** `tool_choice: auto` with `strict: true` tools. Forced tool choice returns a 400
  on current models.
- **Replies:** the LLM words the message, but **code supplies every fact** (dock, times, "reach
  gate by"). A check fails the turn if the reply contains a time or dock that code didn't supply.
- **Failure handling:** refusal stop reason, timeout or invalid output → one retry, then escalate
  ("LLM unavailable"). The service never guesses.
- **Default model:** see D-B. Model, effort and timeouts are settings.

---

## 3. Schedule (approved)

| When | Work | Owner |
|---|---|---|
| Tue 24 eve | **P0+P1:** pins, settings, migrations and `transaction()`, `SimulatedClock`, `contracts.py` with signature stubs, FakeLLM, `state-model.md`, `decision-register.md` | orchestrator |
| Wed–Thu | **Track A:** `repo.py`, `domain/eta`, `feasibility`, `priority` → `capacity.py` → `tests/concurrency/` + `make integrity` | agent A (worktree) |
| Wed–Thu | **Track B:** `escalation.py`, `tools/`, `agent/` (extraction, state, loop, prompts, Anthropic client, reply check) → `scenarios/L1–L6` | agent B (worktree) |
| Thu eve | **Integrate:** real domain under the tools, `eval/` metrics, `make scenarios` | orchestrator |
| Fri | **P11** scheduling tool (Track A) · **web app + Render deploy** (Track B) | agents A and B |
| Sat | **P9** Hindi/Hinglish accuracy · `make demo` recordings · client readout · deck · final deploy. Code freeze 15:00 | agents and orchestrator |

**Order of priority each day:** integrity proof → escalation → scenarios and metrics → deployment
→ scheduler → P9. Nothing is cut without Rishi's OK.

## 4. Gates

Every phase ends with:
- `make test && make lint` green
- the decision register updated (evidence links filled in)
- STATUS.md updated
- merged to `main` and pushed

`contracts.py` is frozen. A change to it needs the orchestrator's review, because both tracks depend on it.

## 5. Risks

| Risk | Mitigation |
|---|---|
| SQLite lock errors in races | `busy_timeout` 5 s, `BEGIN IMMEDIATE`, a retry in `capacity.py` only |
| The LLM is non-deterministic | FakeLLM replay offline. Real runs are recorded |
| The LLM states a time or dock that code didn't supply | Reply check (D8) |
| Public URL → API spend | Passcode, turn cap, key in Render env vars only |
| Render cold start | A paid starter instance on demo day, warmed up, plus a recorded backup |
| Two agents edit the same file | Separate layers per track. Contracts frozen |
