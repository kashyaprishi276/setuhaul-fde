# STATUS

The shared progress log for this repo. Read it before you start, and update it before you push.

**Last updated:** 2026-11-24 by Rishi
**Repo:** https://github.com/kashyaprishi276/setuhaul-fde (private) · **Branch:** `main` · **Tests:** `make test` → 760 passed · `make integrity` → 335 races, 0 conflicts · `make scenarios` → 6/6 · **Lint:** run `make lint` before pushing

---

## 🔁 HAND-OFF: start here (shift change 2026-11-24, Aakash → Rishi)

**Deadline: Sat 28 Nov evening** ([build-plan §6](docs/build-plan.md#6-remaining-work-in-phases-re-planned-2026-11-24-night-aakashs-shift) has the phases).
**Live demo:** https://setuhaul-fde-demo.fly.dev (`/chat`, `/board`). Fly.io, Singapore, exactly 1 machine (D16).
Aakash shares the passcode out of band; it's never committed. **Read [docs/orchestration-log.md](docs/orchestration-log.md) next:**
it has the agent board, every finding, the paid-call ledger and file ownership.

**Done this shift (Aakash):** Phases 0–3 plus the P9 code.
- **LLM via OpenRouter** (D13). `make test-llm` 4/4 live. Extraction accuracy **98.9%** (raw 96.0%), `eval/results/multilingual.json`.
- **P9 reply check merged:** no Devanagari digits, no word times, exact 24h. Plus a follow-up fix for driver-stated times.
- **`make demo` built**, live run 2 **4/6 on outcomes** (L4 race passes live), 0 safety failures (`eval/results/demo-run2/`).
  L2 and L5 t5 are valid shorter paths, not bugs (orchestration log).
- **Fixes the live runs found:**
  - D15: code identifies the shipment from the driver's words or ETA before asking.
  - D8: code-supplied content counts as supplied.
  - Prompt wording: "reach the gate by", no pronouns.
- **P11 scheduler merged.** FCFS scores lower in 2 of 3 cases (honest result, in readout §8). A scheduler error can't block a hand-off.
- **Per-turn trace on `/api/chat`** (D14): model picks vs code decisions, for the UI.
- **Deployed on Fly.io** (D16). Live smoke tests passed: race → one booking; L6 → urgent hand-off.
- `main`: **715 tests**, lint clean, integrity 335 races / 0 conflicts, scenarios 6/6.

**Where things stopped:**
- **UI design is finished** on branch `ui-design` (`34b930f`; not merged, docs only). It has three
  click-through directions, **B "Two Desks" recommended** (the "Model · words only" / "Code · decides" seam
  maps the D14 trace), plus `final/` (board, chat, stage, login, tokens.css), `design-system.md` and
  `handoff.md`. They were checked in headless Chrome at 1440/1280/360px. `wip/ui-design` is an older rescue copy,
  superseded and safe to delete.
- **Open decision for Aakash:** the design asks for `GET /api/handoff/{id}` (the full hand-off record,
  read-only). It isn't on the approved list; the card works collapsed without it.

**Scope change agreed by Aakash and Rishi (2026-11-24, late):** voice IN and voice OUT in the driver chat
is now in scope (driving makes typing hard). Languages: English, Hindi, Hinglish; **Punjabi only if feasible**;
Bhojpuri and Marathi dropped. Not built yet, and no spec yet. **Research is DONE** on branch `ui-research-2`
(`aca91ac`, `docs/ui/research-2.md`; ignore `wip/ui-research-2`). It covers: a round-1 critique, new directions D "Tower" and
E "X-Ray" (recommended: E on the board/stage, D's clearance card on the phone), voice verdict (hi-IN/en-IN
read-aloud + dictation in Chrome is realistic; Punjabi speech unverified, a 10-minute check), and a 13 h package.
Open asks: approve read-only `GET /api/feasibility`; merge the D8 fix for Punjabi word times regardless.
Aakash also feels the round-1 UI designs aren't strong enough.

**Rishi's shift (2026-11-24 evening):** UI direction decided (D17: E "X-Ray" + D's clearance card; read-only
`GET /api/feasibility` approved). `ui-design` + `ui-research-2` merged (docs). **Voice merged** (D18, `voice` branch
`6bd1443`): `static/js/voice.js`, `input_mode` in the trace, `/voice-check`. Punjabi → roadmap. Readout filled
(98.9% now reproducible: `make rescore`). **Deck drafted** (12 slides): [docs/deck/](docs/deck/README.md).

**Next, in order (exact next step first):**
1. **UI build merged** (D17, `45fffe7`; 760 tests) and **deployed** 2026-11-24 from `969a62b` (`fly deploy --ha=false`,
   1 machine, healthz OK, passcode gate on all new routes). **Live smoke tests passed** (race → one booking; L6 → urgent hand-off; orchestration log).
   **Voice laptop check done** (Rishi): Hindi voice reads Hinglish well → `HINGLISH_TTS = "hi-IN"` (D18), redeployed.
   Readout and deck have no gaps left. (Fly token from Aakash, privately)
   and the smoke tests: race DRV006/SHP1006 vs DRV013/SHP1013, L6 DRV015/SHP1015, and voice.
   **Voice laptop check (10 min, on the deployed `/voice-check`):** Hinglish dictation, the hi-IN reading of 11:50,
   mic permission sticking on the Fly origin; flip `HINGLISH_TTS` to `hi-IN` only if the Hindi voice reads Latin text well.
2. **Readout and deck (Phase 5):** readout numbers done; add a voice line after the laptop check. Deck: fill the
   two placeholders (slide 7 screenshot, slide 11 voice) and refresh `docs/deck/`.
3. Optional, costs money: rerun `make accuracy` (36 calls) to report the new scorer natively.
   Rerun `make demo` (~85 calls) only if code changed.
4. Sat: code freeze 15:00, final `fly deploy --ha=false`, both smoke tests (runbook §3 step 4), warm-up.

**How to run things:**
- Live runs read `.env` (`ANTHROPIC_BASE_URL=https://openrouter.ai/api`, an OpenRouter `sk-or-` key, model
  `anthropic/claude-opus-5.5`).
- Paid targets: `make test-llm`, `make accuracy`, `make demo` (`ARGS=--dry-run` counts calls for free).
- Deploy: Aakash's Fly account owns `setuhaul-fde-demo`. Rishi deploys with an app-scoped **deploy token**
  that Aakash sends privately (runbook §3, "Deploying from another laptop"). Always `fly deploy --ha=false`.

**How we use agents (decided 2026-11-24)**
- Delegated build tasks go to **fresh agents on Opus**, not forks. Each one gets a written spec in the repo
  (files it owns, files it must not touch, seed IDs) and checkable done criteria, and it never merges to `main`.
  The person on shift reviews and merges. Specs live in `docs/specs/`, `docs/scheduler-spec.md` and `docs/ui/design-brief.md`.
- Integration, review, merges, small fixes and STATUS updates are done directly, without an agent.

**If a usage limit runs out mid-task:** `scripts/rescue_worktrees.sh --push` (commits agent worktrees to
`wip/<branch>`, never overwrites the agent's branch). Note it in the session log.

**Things to know**
- `contracts.py` and `migrations/001_capacity.sql` are **frozen**.
- The scenario clock is **10:15 on 4 Aug** (D0). Easy-to-get-wrong seed facts: SHP1009 is on **D4 11:00**,
  SHP1014 (APT1014A, pending) on **D1 11:00**, SHP1017 on **D1 12:00**; SHP1016's current ETA is **12:00** (declared), plan 10:30.
- **Never scale the Fly app above 1 machine:** the integrity guarantee needs one SQLite file.

## Where we are

| # | Deliverable | State | Where |
|---|---|---|---|
| 1a | Data audit | ✅ Done | [audit/findings.md](audit/findings.md): 30 findings (A01–A30), 13 clean checks (C01–C13), ladder L1–L7 |
| 1b | Problem Definition Sheet | ✅ Done | [docs/problem-definition.md](docs/problem-definition.md), plus [discovery-script.md](docs/discovery-script.md) and [mentor-qa.md](docs/mentor-qa.md) |
| 2 | Decision register | 🟡 Brief decisions answered; D0–D16 with evidence (D13 OpenRouter, D14 trace, D15 identification, D16 Fly) | [docs/decision-register.md](docs/decision-register.md) |
| — | State model doc | ✅ Done | [docs/state-model.md](docs/state-model.md): claims, holds, thread states, what the driver sees |
| 3 | Working prototype | ✅ Built, scheduler included, and **deployed** at https://setuhaul-fde-demo.fly.dev. New UI still to build | `src/setuhaul/`, `fly.toml` |
| 4 | Scenario run | ✅ Offline 6/6; live model run 2 4/6 on outcomes, 0 safety failures | `eval/results/metrics.json`, `eval/results/demo-run{1,2}/` |
| 5 | Integrity proof | ✅ 335 concurrent runs across 5 race types, 0 conflicts | `make integrity` → [eval/results/integrity.json](eval/results/integrity.json) |
| 6 | Client readout | 🟡 All numbers in from `eval/results` (98.9% from `make rescore` → `multilingual-rescored.json`, live run 2, scheduler 2-of-3 trade-off); voice to add after merge; then the deck | [docs/client-readout.md](docs/client-readout.md) |

Legend: ✅ done · 🟡 in progress · ⬜ not started · 🔒 blocked

## In progress right now

The plan and schedule: [docs/build-plan.md](docs/build-plan.md) (approved; deadline Sat 28 Nov evening).
Claude orchestrates, running parallel agents in git worktrees, one per track.

| Task | Who | Started | Notes |
|---|---|---|---|
| (nothing claimed: MVP deployed and smoke-tested; Sat runbook §4 remains) | | | |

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
| I3 | Voice notes | **Revised 2026-11-24 (Aakash and Rishi): browser voice in the demo, WhatsApp voice notes roadmap** | Voice IN (browser speech-to-text into an editable composer, never auto-sent, YES stays a tap) and voice OUT (read aloud only replies that passed D8). Languages en-IN / hi-IN (Hinglish uses hi-IN). **Punjabi dropped to roadmap (Rishi, 2026-11-24):** it needs the frozen `contracts.py` language enum changed, no browser read-aloud voice for Punjabi was found, and no native speaker is available to check a gold set. Desktop Chrome on the presenter laptop is the demo-safe path ([research-2.md](docs/ui/research-2.md) §4.1). Speech becomes text and runs the unchanged pipeline, so nothing new decides capacity. The earlier worry (untestable STT failure modes) is handled by showing the transcript before sending. Spec: `docs/specs/voice-spec.md` |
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

### 2026-11-24 · Claude (orchestrator, Aakash's shift) · OpenRouter, real-model runs, P9, P11, deploy
- Re-planned the remaining work in phases (build-plan §6). Parallel fresh Opus agents worked from specs:
  demo runner, P11 scheduler, P9 reply check, UI research, UI design. Each branch was reviewed before merge.
- **OpenRouter (D13):** OpenRouter rejects Anthropic's `fallbacks="default"`. Added a provider setting.
  `.env` was never loaded before, so `make test-llm` silently skipped; fixed with `LOAD_ENV`.
- **Fixes found in review:**
  - demo token tap didn't cover the OpenRouter path (it would have crashed)
  - a scheduler error could block an escalation (rule 6)
  - the reply check rejected the driver's ETA in 24h form
- **Real-model results:**
  - extraction 98.9% (the scorer now compares times as code resolves them; raw 96.0%)
  - demo run 1 2/6 → fixes (D15 identification, prompt wording) → run 2 4/6, 0 safety failures
- **Scheduler:** FCFS has the lower total at Jaipur and L4; scored dispatch keeps more promises. Reported as a trade-off for the planner.
- **Deploy:** Vercel rejected (serverless breaks the single-SQLite guarantee). Fly.io (Mumbai retired → Singapore).
  Live race and L6 smoke tests pass.
- **Paid calls this shift:** ~230 (ledger in the orchestration log).
- **Stopped at:** the UI design agent still running (see hand-off). Next: pick a UI direction, build it, readout + deck.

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
