# CLAUDE.md — SetuHaul Driver Exception Service (FDE Challenge)

## What this project is
A conversational service that drivers message when they run late. It reschedules dock
appointments at SetuHaul facilities and **proves it never double-books a slot** when many
drivers compete for the same capacity. The client brief is in `docs/brief.pdf`. The seed data is
`data/setuhaul_schema_and_seed.sql` (source of truth, committed). It builds `data/setuhaul.sqlite`
(generated, git-ignored): a snapshot from 4 Aug 2026, Asia/Kolkata, with 18 tables.

## Non-negotiable design rules
1. **Code decides capacity. The LLM never does.** Feasibility, holds, bookings and priority
   are deterministic Python and SQL. The LLM only does three things: (a) pull facts out of
   messy driver text, (b) pick a tool from a fixed set, (c) word replies.
2. **Never trust the driver over the backend.** If the DB holds a fact, look it up. Never ask
   the driver for it. Only ask for what the DB cannot know.
3. **Re-check at commit.** Any option shown to a driver is checked again inside the
   transaction that confirms it.
4. **Every state change is atomic.** Use `BEGIN IMMEDIATE` plus conditional writes and rely
   on the partial unique indexes. No read-then-write without a guard.
5. **Idempotent by default.** Every inbound message and tool call has an idempotency key, so
   duplicates and retries are safe.
6. **When no safe outcome exists, escalate.** Never invent an answer. An escalation creates a
   complete hand-off record.
7. **Never modify `data/setuhaul_schema_and_seed.sql` or `data/setuhaul.sqlite`.** Build the DB from
   the .sql, then copy it to `var/working.sqlite` for each run or test.

## Slot lifecycle (the state model — keep in sync with docs/state-model.md)
`available → held (TTL) → confirmed` · `held → expired | released` · `confirmed → cancelled`
Showing an option is NOT a hold. A hold is NOT a booking.

## Repo layout
```
docs/        brief, problem-definition.md, decision-register.md, state-model.md, client-readout.md
audit/       numbered SQL queries proving each data issue (A01_*.sql …) + findings.md
src/setuhaul/
  db.py            connection, transactions, working-copy setup
  domain/          feasibility.py, eta.py, priority.py, holds.py, booking.py  (pure + tested)
  tools/           tool functions the agent may call (typed inputs/outputs)
  agent/           conversation loop, state per thread, prompts, extraction schema
  escalation.py    hand-off record builder
tests/       unit/, integration/, concurrency/ (integrity proof), scenarios/
scenarios/   scripted driver conversations mapped to the ladder (L1–L6) + recorded transcripts
eval/        metrics harness, one function per rubric measure
```

## Commands
- `make setup`: install pinned deps into the existing `.venv`
- `make db`: rebuild `data/setuhaul.sqlite` from `data/setuhaul_schema_and_seed.sql`
- `make test`: all tests except `llm`-marked ones. `make test-llm` runs only those.
  `make integrity` runs the concurrency proof only
- `make lint`: `ruff check` + `ruff format --check`
- `make scenarios`: replay every scripted scenario and write transcripts plus metrics to `eval/out/`
- `make demo`: the end-to-end scenario run shown to mentors

## How to work in this repo (for Claude)
- Plan before you code. Propose the approach, list the files, and wait for approval on anything
  that touches the state model or the decision register.
- Write the test first for every domain rule. Keep domain functions pure: no LLM, no I/O.
- Do one feature per session. Run `make test` before you call anything done.
- Two people share this repo. Read `STATUS.md` at the start of a session. At the end, update it
  (deliverable table, next up, session log, clear the claim) in the same commit as the work.
- When you make a design choice, add or update its entry in `docs/decision-register.md`
  with the decision, the reason and the evidence (query, test or transcript).
- Cite seed IDs (SHP1015, THR005, APT1008 …) in tests and scenarios so every claim can be traced.
- Time comes only from `setuhaul.clock` (inject a `Clock`). Never call `datetime.now()`/`utcnow()`
  outside `clock.py`; tests use the `clock` fixture (`FixedClock` at the snapshot time).
- Config comes only from `setuhaul.config.Settings.from_env()`. New settings get a default and an
  entry in `.env.example`. No secrets in code. Log via `setuhaul.log.get_logger` and wrap
  per-message work in `bind(thread_id=…, shipment_id=…, request_id=…)`; no `print` in `src/`.
- Python 3.12, type hints, `sqlite3` stdlib, `pytest`. Pin every library version in
  `requirements.txt` and list them in the README.
