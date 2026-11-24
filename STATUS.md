# STATUS

The shared progress log for this repo. Read it before you start, and update it before you push.

**Last updated:** 2026-11-24 by Aakash
**Repo:** https://github.com/kashyaprishi276/setuhaul-fde (private) · **Branch:** `main` · **Tests:** `make test` → 582 passed · `make integrity` → 335 races, 0 conflicts · `make scenarios` → 6/6 · **Lint:** run `make lint` before pushing

---

## 🔁 HAND-OFF: start here (shift change 2026-11-24 night, Rishi → Aakash)

We work in shifts: Rishi's Claude until his usage limit resets, then Aakash, and so on.
**Deadline: Sat 28 Nov evening**, with the full MVP deployed ([build-plan](docs/build-plan.md)).

**What's on GitHub right now**

| Branch | Contains | State |
|---|---|---|
| `main` | Everything: foundations, Track A (rules, booking, integrity proof), Track B (tools, escalation, chat loop, Anthropic client, scenarios), web app scaffold, metrics, docs | ✅ **integrated**: 582 tests, 335 races with 0 conflicts, scenarios 6/6 |
| `track-a-capacity`, `track-b-conversation` | the two tracks as their agents left them | merged into `main`; kept for reference |

**Live demo:** https://setuhaul-fde-demo.fly.dev (Fly.io, D16). The passcode is shared out of band, never committed.

**Live agent board and this shift's findings: [docs/orchestration-log.md](docs/orchestration-log.md)** (read it first).

**Next, in order** (phases and call counts in [build-plan §6](docs/build-plan.md#6-remaining-work-in-phases-re-planned-2026-11-24-night-aakashs-shift); steps in [docs/runbook.md](docs/runbook.md)).
The LLM now goes through **OpenRouter** (`.env`: `ANTHROPIC_BASE_URL=https://openrouter.ai/api`, an `sk-or-` key, model `anthropic/claude-opus-5.5`).
0. **OpenRouter compatibility:** one probe call, provider setting in `AnthropicLLM`, load `.env` for live runs, `render.yaml` update, decision-register entry.
1. **Real-model checks** (runbook §2): `make test-llm`, the extraction accuracy run (36 calls), build then run `make demo` (it was a placeholder).
2. **P11 scheduler** (in parallel with 1): a fresh Opus agent on branch `p11-scheduler` works from [docs/scheduler-spec.md](docs/scheduler-spec.md); review before merging.
3. **Render deploy** (runbook §3): local Docker check first, then the dashboard, then both smoke tests.
4. **P9 Hindi/Hinglish:** fix the reply-check gaps (session log below), then the accuracy run.
5. Readout ⏳ cells (multilingual, scheduler), the deck from [docs/deck-outline.md](docs/deck-outline.md), final redeploy (freeze Sat 15:00).

**Aakash, how to take over**
1. `git fetch --all && git checkout main && git pull`, then `make setup && make db && make test`
   (all green). Python 3.12 `.venv` in the repo root.
2. See how far each track got: `git log --oneline main..origin/track-a-capacity` (same for
   `track-b-conversation`), and the latest *Session log* entry below.
3. Continue a track: `git checkout track-a-capacity`, then open
   [docs/track-specs.md](docs/track-specs.md). It's the exact work order for each track. Carry on
   from the first item not done. Tell your Claude: *"Read CLAUDE.md, STATUS.md and
   docs/track-specs.md, then continue Track A from where the branch stops."*
4. When **both** tracks are done, follow **[docs/runbook.md](docs/runbook.md)**: integration → real-model checks → Render deploy → demo day. In short, integration (build-plan §3, Thu evening) is:
   - merge both into `main`
   - remove the fakes from Track B's tests, and make the scenario tests stop skipping
   - add `eval/` metrics and `make scenarios`
5. End of your shift: `make test && make lint`, push, then update this hand-off and the session log.

**If a usage limit runs out mid-task (no Claude needed)**
1. On the laptop whose limit ran out: `scripts/rescue_worktrees.sh` shows what the agents left
   unpushed, and `scripts/rescue_worktrees.sh --push` commits it and pushes it to
   `wip/<branch>` (it never overwrites the agent's own branch).
2. Note it in the session log below: which `wip/` branches exist.
3. The next shift: `git fetch --all`, start from the agent's branch (the last green checkpoint),
   then look at `wip/<branch>` for the unfinished part. That part may not pass tests yet.

**How we use agents (decided 2026-11-24)**
- Delegated build tasks go to **fresh agents on Opus** (`claude-opus-5-5`), not forks. Each one gets
  a written spec in the repo (files it owns, files it must not touch, seed IDs), checkable done
  criteria (tests, `make test && make lint`, the evidence file), and it never merges to `main`.
  The orchestrator, or whoever is on shift, reviews and merges.
- Integration, review, merges, small fixes and STATUS updates are done directly, without an agent.
- The test for a good spec: if a fresh agent can't work from it, a person taking over the shift can't either.

**Things to know**
- `contracts.py` and `migrations/001_capacity.sql` are **frozen**. Change them only if both tracks agree.
- Agent worktrees live in `.claude/worktrees/` (git-ignored, excluded from ruff). Don't commit them.
- The scenario clock is **10:15 on 4 Aug** (D0). Seed facts that are easy to get wrong: SHP1009
  is on **D4 11:00**, SHP1014 (APT1014A, pending) is on **D1 11:00**, SHP1017 is on **D1 12:00**.
- Real-LLM tests (`make test-llm`) and `make demo` need `ANTHROPIC_API_KEY` in `.env`, and cost money.
- Deploy needs a Render account: `render.yaml` + the dashboard secrets `ANTHROPIC_API_KEY` and
  `SETUHAUL_DEMO_PASSCODE`.
- Run locally: `make web` → http://localhost:8000/chat and /board. The chat needs Track B's
  `agent/loop.py` and `agent/anthropic_llm.py` merged.

## Where we are

| # | Deliverable | State | Where |
|---|---|---|---|
| 1a | Data audit | ✅ Done | [audit/findings.md](audit/findings.md): 30 findings (A01–A30), 13 clean checks (C01–C13), ladder L1–L7 |
| 1b | Problem Definition Sheet | ✅ Done | [docs/problem-definition.md](docs/problem-definition.md), plus [discovery-script.md](docs/discovery-script.md) and [mentor-qa.md](docs/mentor-qa.md) |
| 2 | Decision register | 🟡 Answers written, evidence landing per phase | [docs/decision-register.md](docs/decision-register.md): 13 brief decisions + D0–D12 |
| — | State model doc | ✅ Done | [docs/state-model.md](docs/state-model.md): claims, holds, thread states, what the driver sees |
| 3 | Working prototype | 🟡 Integrated and green offline; real-model run and deploy next | `src/setuhaul/`: repo, domain, capacity, tools, agent, escalation, web. Not yet: scheduler (P11), the live-model run |
| 4 | Scenario run | 🟡 Offline 6/6 (L1–L6, scripted LLM); the live-model recording is next | `make scenarios` → `eval/out/transcripts/`, `eval/results/metrics.json` |
| 5 | Integrity proof | ✅ 335 concurrent runs across 5 race types, 0 conflicts | `make integrity` → [eval/results/integrity.json](eval/results/integrity.json) |
| 6 | Client readout | 🟡 Integrity and scenario numbers in; multilingual and scheduler ⏳ | [docs/client-readout.md](docs/client-readout.md) |

Legend: ✅ done · 🟡 in progress · ⬜ not started · 🔒 blocked

## In progress right now

The plan and schedule: [docs/build-plan.md](docs/build-plan.md) (approved; deadline Sat 28 Nov evening).
Claude orchestrates, running parallel agents in git worktrees, one per track.

| Task | Who | Started | Notes |
|---|---|---|---|
| (nothing claimed: Tracks A and B are done and merged) | | | |

## Next up

Fri: integrate, `eval/` metrics, P11 scheduling tool, web app and Render deploy. Sat: P9
Hindi/Hinglish, demo recordings, readout, deck. See build-plan §3.

## Open questions (we can't decide these from the data)

The full list is U1–U15 in [docs/problem-definition.md](docs/problem-definition.md#unknowns-questions-for-setuhauls-head-of-operations).
These block code, so each gets a working assumption that is recorded in the decision register:

| ID | Question | Blocks | Working assumption until answered |
|---|---|---|---|
| U2 | Priority policy when two late trucks want one slot | `priority.py` | Booking: first confirm wins (DB-enforced). Offers: don't offer a scarce reefer or heavy slot to a truck that has a standard option. Planner can override |
| U4 | How long a hold lasts | `holds.py` TTL | _to choose in the decision register_ |
| U5 | RULE005: does 21:00 mean slot start or actual unload start? | `feasibility.py` | Actual unload start (the stricter reading) |
| U3 | After-hours owner at Jaipur (A22, A30) | `escalation.py` | None exists: escalate to the ops queue, flag it urgent, and name the gap in the readout |
| U14 | Dock turnover and gate-to-dock time | `feasibility.py` | Turnover **0**, gate-to-dock **10** (both settings, per facility) |
| U15 | Loads longer than one slot | `holds.py`, `booking.py` | Claim the consecutive slots on the same dock (I5) |

## Ideas: agreed scope (decided 2026-11-24)

The ideas from our discussion, with the final verdicts. Test question: *does it make the core
stronger, or pull time away from it?* Numbers marked *assumed* are settings that the planner must
confirm (U13–U15).

| # | Idea | Verdict | Final shape and why |
|---|---|---|---|
| I1 | "Are you on time?" check-in (WhatsApp buttons) | **Roadmap only** | It's a good product idea but isn't scored: brief scenarios start with the driver, and it adds a scheduler, non-reply handling and outbound repeat-message logic. "Yes" taps are weak data. Stretch goal: one scripted scenario with a `SYSTEM` message starting the thread, only if everything else is done |
| I2 | ETA confidence becomes a time range | **Core** | Answers decision 3. Code sets the level (an exact time with the cause fixed is HIGH, a vague time is LOW, an unfixed breakdown means we ask the driver). Feasibility uses the **late end**. Buffers *assumed* HIGH +0, MEDIUM +15, LOW +30. Scenario: SHP1013 "late by one hour" |
| I3 | Voice notes | **Roadmap only** | Speech-to-text is a separate service with untestable failure modes (Hindi number words). No unused `type=voice` stub: mentors see through stubs |
| I4 | Dock turnover buffer | **Core, as a setting, default 0** | The data argues against 10 min: heavy dock D6 has 90-min slots for 90-min heavy unloads, so +10 makes **every heavy load unbookable**, and 13 of 21 shipments stop fitting. In the readout we ask the planner for the real value (U14) instead of inventing it |
| I5 | Unloads longer than one slot | **Core, needs Aakash to agree** | Real even at turnover 0: SHP1005, SHP1009 and SHP1014 need 75 min on 60-min slots, and SHP1009 and SHP1014 are L4 trucks. Design: **one claim row per slot**, with a unique rule of one active claim per slot, all written in one transaction. If the next slot isn't free, we don't offer that start. The concurrency proof covers it |
| I6 | Late-evening approval | **Core, simplified** | A start after 21:00 (RULE005) or a finish after 22:00 (*assumed*) is **never offered as bookable**. If those are the only options, we escalate: the hand-off lists them as "needs approval" and recommends the earliest morning start. Reefer/perishable is **urgent** (SHP1015, L6). We do **not** book the next day automatically: the snapshot has no 5 Aug slots, so that would mean inventing capacity |
| I7 | Gate-to-dock time and "reach the gate by" | **Core** | `GATE_TO_DOCK_MIN` *assumed* 10, per facility. Every confirmation says *"Dock D4 booked. Reach the gate by 11:20. Unloading starts 11:30."* |
| I8 | English, Hindi and Hinglish | **Layer 2, after the integrity proof** | The value is the **measured number**: translate the 12 seed driver messages and report extraction accuracy (closes mentor weak point #11). Confirmations always give digits and the dock |
| I9 | Driver adoption, designed so drivers need no training | **Readout and slides, no code** | One slide tied to brief p. 1 (20–35 messages in 30 min, 5 coordinators): WhatsApp, numbered replies, the driver's language, a human always reachable, a Hindi explainer from the carrier, a cab sticker, and the chat-vs-call share measured in a pilot. No priority for chat users. Say "limited text literacy". U13 is now in the Problem Definition Sheet |

**Slide rule:** anything not built is labelled *roadmap*. Never let the demo hint at more than the code does.

**Timing rule (I2 + I4 + I6 + I7)**, to implement in `feasibility.py`:

```
arrival at gate = late end of the ETA range (I2)
unload starts   = max(first slot start, arrival at gate + GATE_TO_DOCK_MIN)     (I7, default 10)
unload finishes = unload starts + shipments.expected_unload_min + DOCK_TURNOVER_MIN  (I4, default 0)
claimed slots   = consecutive slots on one dock from the first slot until unload finishes (I5);
                  every one must be free, else that start is not offered
feasible only if  unload starts <= first slot start + no-show grace (RULE002: 30 min at Jaipur)
             and  unload starts <= 21:00 and finishes <= 22:00   (else needs approval, so escalate: I6)
             and  dock type, weight (A15), outages (A10), opening hours, the driver's latest finish …
```

## Session log

Newest first. One entry per working session: what you did, what's left half-done, and
anything the next person must know.

### 2026-11-24 · Claude (orchestrator) · Track A done, integration on `main`
- **Track A finished:** repo, eta, feasibility (every Reason tested; A10/A13/A15 oracles; A17 differs
  on one row, SLOT-JAI-079, documented), priority, capacity (idempotent, re-check at commit), and
  the integrity proof: **335 races, 0 conflicts** (50-driver and retry races run 10 and 25 times,
  because lock queueing makes each run slow).
- **Fixed a real gap Track A found** (D11, `002_seed_overrun_claims.sql`): a seed booking whose
  unload overran its slot didn't claim the next one, so D4 12:00 (SHP1009's overrun) could be
  offered to another truck. Track A's tests had used D4 12:00 as "free"; they now use D4 13:00/14:00.
- **Integrated** on `main`: one conflict, in the decision register, resolved by keeping both. Added
  the two domain measures (bookings breaking a rule, priority violations) and
  `eval/results/metrics.json` from `make scenarios`.
- **Scenario run (offline, scripted LLM):**
  - 0 conflicts, 0 rule breaks, 0 priority violations
  - escalations 1/1 correct
  - median 2 driver turns to an outcome, clarifications median 0 / max 2
  - 9 of 9 eligible cases resolved without a person
- The previous assistant's 2 proposals: 1 breaks rules (APT1014A: overweight plus overrun). It's
  in the readout as the comparison.
- Track A's open notes, still valid:
  - (a) tools must pass the shown `SlotOption` unchanged to `hold_option` (they do; L4 passes)
  - (b) a truck arriving late inside the grace may spill into a second slot. That's correct, but
    it costs capacity
  - (c) `make integrity` takes ~75 s

### 2026-11-24 · Claude (orchestrator) · Track B done + integration dry run
- **Track B finished** (branch `track-b-conversation`, last commit 89d6c04). It needed no contract
  changes. Its tests are in `tests/conversation/` with `trackb_fakes.py`, and those fakes stay as
  unit-test doubles.
- **Integration dry run** (main + Track A so far + Track B, merged in a throwaway worktree): it
  merges with **no conflicts**, **575 tests pass**, and **all 6 end-to-end scenarios L1–L6 pass
  against Track A's real code**. `make scenarios` → 6/6 with transcripts. L4 shows the race: the
  first driver holds D2 12:00, the second gets "another truck just took it" plus new options.
- **To fix in P9** (Hindi/Hinglish), in the reply check (`agent/replies.py`, D8):
  - Times in words ("saade gyarah", "11 baje") or Devanagari digits ("११:३०") aren't detected,
    so a Hindi reply could state a time code didn't supply. Reject Devanagari digits and
    number-word times, or require digits.
  - Times are compared on a 12-hour basis ("6:30" passes for 18:30). Require HH:MM 24h, or
    AM/PM, in replies.
- English replies (the demo) are not affected.

### 2026-11-24 · Claude (orchestrator) · scheduler spec
- `docs/scheduler-spec.md`: the full P11 work order for a fresh agent (after Track A merges).
  It covers the job model, the plain-words objective and weights (waiting + 60×missed +
  30×changed + 240×unassigned), FCFS vs SCORED_DISPATCH, the Jaipur 10:15 / L7 / L4 comparisons,
  tests, tool wiring.

### 2026-11-24 · Claude (orchestrator) · metrics harness + baseline
- `src/setuhaul/evaluation/metrics.py`: the brief's measures, computed from the DB after any
  run: allocation integrity, escalation quality, conversation turns/time/clarifications/automation
  share, yard waiting, slot utilisation. The two measures that need the domain (options later
  infeasible, priority violations) get added at integration.
- `eval/results/baseline.json` is the untouched seed at 10:15: 0 conflicts, but **all 3 yard trucks
  (SHP1003, SHP1004, SHP1005) have no usable booking** (waited 115/50/70 min), and only 8 of 56
  usable slots are booked. It's in the readout as the "before".

### 2026-11-24 · Claude (orchestrator) · extraction eval set + readout draft
- `eval/datasets/extraction_gold.json`: the 12 seed driver messages with gold `DriverFacts`
  labels, each in English (verbatim), Hindi and Hinglish (36 items). Indian time words included
  (dedh baje, pauna ghanta, paune ek, saade chhe).
- `src/setuhaul/evaluation/extraction.py`: per-field, per-language accuracy, with misses listed.
  `python -m setuhaul.evaluation.extraction` runs it against the real model once Track B's
  `AnthropicLLM` is merged (36 paid calls). That produces P9's number and closes mentor weak
  point #11.
- `docs/client-readout.md`: first draft for the head of ops and the planner. The ⏳ cells need the
  final integrity, scenario, extraction and scheduler numbers.

### 2026-11-24 · Claude (orchestrator) · web scaffold + hand-off
- Web scaffold on `main` (D12): `src/setuhaul/web/`, with the FastAPI app, `/chat` (driver picker,
  WhatsApp-style thread, retry-safe message IDs), `/board` (live dock × time grid, polled every
  2 s, escalations panel, reset), passcode gate, turn cap, `PORT` setting; `Dockerfile`,
  `render.yaml`, `scripts/build_db.py`, `make web`. 7 web tests.
- Fixed a wrong example in the docs: the A13 overrun case is SHP1014 on D1 **11:00** vs SHP1017
  on D1 **12:00**.
- Tracks A and B started as parallel Claude agents in worktrees, each pushing its branch at every
  green checkpoint. Their work orders: `docs/track-specs.md`.
- **Next shift:** check both track branches. Finish any track that's incomplete (track-specs),
  then integrate.

### 2026-11-24 · Claude (orchestrator) · P0 + P1
- Plan approved: full MVP plus a hosted web app (driver chat + live dock board) plus the scheduling
  tool, by **Sat 28 Nov evening**. Decisions: our own loop (D1), `claude-opus-5-5` (D2), turnover 0
  (D4), hold TTL 5 min (D6), I5 per-slot claims (D3). **Aakash:** please review D3 and the state
  model. If anything changes, it changes in `contracts.py` and `001_capacity.sql`.
- Built: pinned `anthropic`, `fastapi` and `uvicorn`; new settings; `migrations/001_capacity.sql`
  (claims, holds, idempotency, thread_state, handoffs, plus a backfill of 14 seed bookings);
  `db.transaction()` (BEGIN IMMEDIATE), WAL, busy timeout; scenario clock at 10:15 (D0);
  `SimulatedClock`; `contracts.py`; signature stubs; FakeLLM.
- Layering change from the plan: `domain/` stays pure (CLAUDE.md). The transactional writer is
  `capacity.py`, and reads are in `repo.py`.

### 2026-11-24 · Rishi (latest)
- Decided I1–I9 (see *Ideas: agreed scope*). Cut from the build: I1 check-in and I3 voice (both go
  to the roadmap). Changed: I4 turnover is a setting, default **0**, because the data contradicts 10 min.
  Simplified: I6 has no automatic next-day booking.
- Added U13 (driver channel, language, literacy), U14 (turnover, gate-to-dock) and U15 (loads longer
  than a slot) to `docs/problem-definition.md`, with probes in `docs/discovery-script.md`.
- **Aakash:** please review **I5 (per-slot claims for long unloads)** and reply yes or no before
  anyone writes `docs/state-model.md`. Everything else is agreed.

### 2026-11-24 · Rishi (later)
- Discussed product ideas and logged them as I1–I9.

### 2026-11-24 · Rishi
- Added this STATUS.md.
- State: audit and Problem Definition Sheet done (commits `d88eb39` … `edbd3df`). No prototype code yet.
- Created the private repo https://github.com/kashyaprishi276/setuhaul-fde and pushed `main`.
- Invited Aakash as a collaborator (write access). **Aakash:** accept the invite, then
  `git clone https://github.com/kashyaprishi276/setuhaul-fde.git && cd setuhaul-fde`,
  create `.venv` with Python 3.12, and run `make setup && make db && make test` (expect 296 passed).

---

## How we work together

1. **Start:** `git pull`, read this file, run `make db && make test`.
2. **Claim:** add your row to *In progress right now* and push it before you write code.
3. **Work:** follow [CLAUDE.md](CLAUDE.md). Write the test first, cite seed IDs, and log each
   design choice in the decision register.
4. **Finish:** `make test && make lint`, then update this file (the table, *Next up*, a session
   log entry, and clear your claim) **in the same commit as the work**, then push.
5. **Leaving something half-done?** Say exactly where it stopped in the session log: file,
   failing test, next step.

Never edit `data/setuhaul_schema_and_seed.sql` or `data/setuhaul.sqlite`.
