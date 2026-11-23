# Track specs: the exact work orders for Track A and Track B

These are the instructions the orchestrator gave the two build agents on 2026-11-24. If a track's
branch isn't finished when you take over, check out that branch, compare it with the list below,
and continue from the first item that isn't done. Plan: [build-plan.md](build-plan.md). State
model: [state-model.md](state-model.md). Decisions: [decision-register.md](decision-register.md).

## Rules for both tracks
- Follow CLAUDE.md:
  - write tests first
  - keep `domain/` pure (`now` is passed in, no I/O)
  - take time only from `setuhaul.clock`
  - log via `log.get_logger` + `bind(...)`, never `print` in `src/`
  - cite seed IDs in tests
  - never touch `data/`
- **Frozen:** `src/setuhaul/contracts.py` and `src/setuhaul/migrations/001_capacity.sql`. A change
  needs both tracks to agree. Note it in STATUS.md.
- Committed evidence goes in `eval/results/` (`eval/out/` is git-ignored).
- Each track updates only its own decision-register entries. STATUS.md is updated at the end of
  each shift by whoever is on shift.
- Push your branch at every green checkpoint (`make test && make lint`).

---

## Track A · capacity and proof (branch `track-a-capacity`)
Don't touch: `tools/`, `agent/`, `escalation.py`, `scenarios/`, `web/`.

1. **`repo.py`:** implement the 4 readers. Timestamps become aware datetimes. The facility
   snapshot includes:
   - ACTIVE claims (`claimed_by_shipment`)
   - outages from `dock_status_events`: BREAKDOWN, MAINTENANCE and MANUAL_BLOCK block;
     CAPACITY_REDUCTION doesn't (D10)
   - RULE005 last start and the RULE002/006 no-show grace
   - opening hours

   Never use `v_slot_availability` or `v_latest_eta` (D9). Integration tests on `working_db`.
2. **`domain/eta.py` `estimate_eta`** (decision 3). Tests: SHP1013 LOW, SHP1017 range
   12:30–13:00, SHP1006 MEDIUM, gate-in overrides, buffers from settings.
3. **`domain/feasibility.py` `evaluate_options`:** the timing rule in the module docstring and
   decision 4. It covers:
   - I5 multi-slot spans
   - `report_by` = unload_start − gate_to_dock
   - NEEDS_APPROVAL for a start after 21:00 or a finish after 22:00
   - weight, and dock type and reefer derived from dock attributes (A16)
   - outages, blocked or claimed slots, no-show grace, opening hours, the driver's latest finish

   Every `Reason` gets a test. Oracle tests must agree with audit queries A10, A13, A15 and A17,
   and with L3 (SHP1010, SHP1015, SHP1016, RULE005).
4. **`domain/priority.py` `rank_options`:**
   - FEASIBLE options only
   - drop scarce reefer/heavy options when a feasible standard one exists
   - earliest first, at most 3, set `rank` and `scarce`

   L4 trucks: SHP1006, SHP1009, SHP1012, SHP1013, SHP1014.
5. **`capacity.py`:** `hold_option`, `confirm_hold`, `release_hold`, `expire_due_holds`.
   - **The transaction:** each call is one `db.transaction()` that expires due holds first and
     re-runs feasibility on fresh rows inside the transaction. Ignore the shipment's own claims
     when re-checking.
   - **Writes:**
     - go through `slot_claims` and `holds`; an `IntegrityError` becomes `TAKEN_BY_OTHER`
     - idempotency via the `idempotency` table (scope TOOL_CALL)
   - **Confirm** does all of this in the same transaction:
     - writes the appointment (CONFIRMED, DRIVER_CHAT, `is_current=1`)
     - turns HOLD claims into BOOKING ones
     - cancels the previous live appointment (`is_current=0`, CANCELLED, with the
       `replaced_appointment_id` link) and its claims
   - **Limits and retries:**
     - never move an IN_PROGRESS appointment
     - retry "database is locked" with a backoff, in this module only
   - **Tests:** every transition, plus L5 (an outage between showing and confirming →
     NO_LONGER_FEASIBLE; SHP1005, APT1008).
6. **`tests/concurrency/`** (marker `concurrency`) + `make integrity`. Each thread gets its own
   `db.connect()` on one file from `db.prepare_working_db`. Race types:
   - 10 and 50 drivers on one slot
   - multi-slot vs single-slot overlap
   - 20× the same key, plus an A20 duplicate
   - a hold expiring during a confirm (a shared FixedClock)

   After each run, an invariant SQL check. 100 runs per race type, under about 60 s total. Write
   `eval/results/integrity.json` (runs, conflicts = 0, outcomes).
7. **Decision register:** evidence for decisions 3, 4, 5, 6, 7 and 13 and D3, D4, D9, D10, D11.

**Fri:** P11 scheduler. The full work order is [scheduler-spec.md](scheduler-spec.md). In short:
- FCFS vs a scored greedy dispatch
- the objective: less waiting, fewer missed appointments, fewer changed promises
- in-progress trucks fixed (SHP1002)
- compared on L7 (SHP1002–SHP1006) and L4, written to `eval/results/scheduling.json`
- decision 8 in the register

## Track B · tools, escalation, chat (branch `track-b-conversation`)
Don't touch: `repo.py`, `domain/`, `capacity.py`, `scheduling/`, `tests/concurrency/`. Call
Track A's code through module attributes (`from setuhaul import repo, capacity`) so tests can
monkeypatch fakes, and the real code drops in at integration.

1. **`escalation.py` `escalate()`:**
   - writes `handoffs`, idempotent by key
   - routes to an active facility contact with a phone or email (prefer SHIFT_MANAGER or
     WAREHOUSE_COORDINATOR). "Vacant Position" counts as unreachable. After 18:00 at Jaipur
     there's no night contact (A30), so the case goes to OPS_QUEUE
   - URGENT for perishable loads (SHP1015) and SAFETY

   Tests: L6 (SHP1015, THR005, OM004 at `EVENING_TS`), A22/A30 routing, idempotency.
2. **`tools/`:** one function per `contracts.ToolName`; `propose_sequence` is a stub until Fri.
   - Each tool has pydantic input/output models, a `key`, and a `ToolContext` (conn, clock,
     settings, thread_id), and writes an audit log line.
   - `identify_shipment` uses the driver's live shipments. With two (A18), it returns both.
   - `search_options` = snapshot → eta → feasibility → priority, and also returns the
     NEEDS_APPROVAL options separately.
3. **`agent/`:**
   - **`state.py`:** the allowed tools per state, from state-model §3.
   - **`extraction.py`:** the prompt, and "HH:MM" converted to an aware datetime (the next
     occurrence after now).
   - **`prompts.py`.**
   - **`anthropic_llm.py`:** `AnthropicLLM` on SDK 2.13.0.
     - Model and effort come from Settings; never send thinking disabled or budget_tokens.
     - `extract` uses structured outputs into `DriverFacts`.
     - `choose` uses `tool_choice` auto with `strict` tools (forced choice returns a 400 on
       this model).
     - Server-side refusal fallback (`server-side-fallback-2026-07-01`, `fallbacks="default"`).
     - One retry, then `LLMFailure`.
   - **`loop.py`:** `handle_message(conn, *, thread_id, driver_id, text, external_message_id,
     llm, clock, settings) -> str`. **This exact signature is used by `web/app.py`.**
     - Creates the `chat_threads` and `thread_state` rows when they're missing.
     - Inbound idempotency: by message id, plus the A20 fingerprint (same driver + text within
       10 min).
     - Extract → choose (allowed tools only, at most 4 steps) → word.
     - Reply check (D8).
     - Escalation triggers (decision 12). Turn cap.

   Tests with FakeLLM cover: L1 (THR011, SHP1017), L2 (THR003, SHP1013, THR010, DRV004), the
   disallowed-tool refusal, the reply check, duplicates, LLM failure. `llm`-marked tests are
   written but **not run** without a key and an OK to spend.
4. **`scenarios/L1…L6/`** (YAML; pin `pyyaml`): the turns, the FakeLLM script, the clock and the
   expected outcomes, covering brief p. 5 items 1–6. Items 4 and 5 are interleaved threads.
   - The runner is `src/setuhaul/scenarios.py`, with `make scenarios` writing `eval/out/`.
   - End-to-end scenario tests skip with a clear reason until Track A merges.
5. **Decision register:** evidence for decisions 1, 2, 9 (duplicates), 10, 11 and 12 and D1, D7, D8.

**Fri:** the web app is already scaffolded on `main` (`src/setuhaul/web/`). Still to do:
- deploy to Render (`render.yaml`; set `ANTHROPIC_API_KEY` and `SETUHAUL_DEMO_PASSCODE` in the
  dashboard)
- smoke-test the two-tab race

**Sat:** P9 Hindi/Hinglish: the 12 seed driver messages translated, per-field extraction accuracy
in `eval/results/multilingual.json`.
