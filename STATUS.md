# STATUS

The shared progress log for this repo. Read it before you start, and update it before you push.

**Last updated:** 2026-12-08 by Rishi
**Repo:** https://github.com/kashyaprishi276/setuhaul-fde (public) · **Branch:** `main` · **Tests:** `make test` → 1144 passed · `make integrity` → 335 races, 0 conflicts · `make scenarios` → 6/6 · **Lint:** run `make lint` before pushing

---

## 🔴 HAND-OFF (Rishi, 2026-12-08): public demo on Render (D31); Fly still needs a deploy
**Public, no passcode:** https://setuhaul-fde-rrfh.onrender.com runs `main` at `afe9727` (D28 + D29 + D30), set up
by Rishi in his Render account (Docker, Singapore, one instance). It uses the **FDE team's OpenRouter key**, and it's
linked from a LinkedIn post. Live checks passed (see D31). **The Fly site is unchanged:** it still runs D27 with the
passcode, for mentors.
**Aakash, please:**
1. **Revoke the Fly token Rishi was given on 2026-12-08.** It was pasted into a chat. It is an organisation token for
   your *personal* org, which has no apps (`fly apps list` → none), so it can't deploy `setuhaul-fde-demo` anyway.
2. To update Fly, deploy `main` from the account that owns `setuhaul-fde-demo` (steps in the D28 + D29 hand-off
   below), or send a token from that account: `fly tokens create deploy -a setuhaul-fde-demo`.
**Watch:** spend on the public site is bounded only by the FDE key's credit (the 30-message cap is per cookie). If the key
stops working, the chat hands drivers to a person; the Lab and the read-only pages keep working. A chat turn takes
~24 s on Opus through OpenRouter.

## 🔁 Earlier (Rishi, 2026-12-06 night): please deploy `main` (D28 + D29) to Fly — still open
The live site runs D27 (`4a24bf3`, your 12:00 IST deploy). `main` at `5868d76` adds D28 (Docks: Jaipur / Gurugram
switcher) and D29 (Plan new shipment books a dock by code). Both are merged and green: 1144 tests, lint clean, scenarios
6/6, integrity 335 / 0. Rishi can't deploy because the repo deploy token (`var/fly-token`) is dead. Steps, logged in as you:
1. `git pull` on `main`, check `git log -1` shows `5868d76` (or later).
2. `fly deploy --ha=false` from the repo root (app `setuhaul-fde-demo`, region `sin`).
3. `fly scale count 1 -a setuhaul-fde-demo`, then `fly status`: **exactly 1 machine** (D16), started, check passing.
4. `/healthz` returns 200 and the pages load behind the passcode.
5. Live checks (daytime IST, system time), 0 paid calls on the reviewer side:
   - **D28:** `/docks` → Gurugram shows 3 docks (D3 reefer); Jaipur shows 6; Reset demo keeps the facility.
   - **D29:** on `/shipments`, Plan new shipment DRV008/VEH008 with a daytime ETA → toast "booked D… HH:MM" → it shows
     on `/docks`. A reefer load lists only CAR002/CAR003 drivers; a reefer with no slot → URGENT case on `/cases`.
   - **D27:** checks (1)–(5) in the 2026-12-06 D27 session log entry (still not run).
6. Write the deployed commit, time and check results in the session log. Optional: send Rishi a new token
   (`fly tokens create deploy -a setuhaul-fde-demo`) so he can deploy later fixes himself.

## 🔁 Earlier (Rishi, 2026-12-06 evening): planned shipments are booked by code (D29), merged; not deployed
**Plan new shipment** on `/shipments` now books a dock at once: code runs the chat's own search for the planned ETA
and books the first feasible slot through the guarded hold → confirm path (source PLANNER). No slot → the load is still
created and a hand-off case opens on `/cases` (PERISHABLE_URGENT for reefer). A later delay goes through the driver
chat and rebooks only after the driver's YES. A REEFER load lists only drivers whose carrier has a refrigerated truck
for the weight (CAR002, CAR003). 1144 tests, lint clean, scenarios 6/6, integrity 335/0. **Not live:** deploy `main`
together with D28. Demo: create DRV008/VEH008 ETA 14:30 → D1 15:00; DRV011/VEH005 reefer 18:30 → case on Cases.

## 🔁 Earlier (Rishi, 2026-12-06 later): Docks page covers Gurugram too (D28), merged; not deployed
`/docks` now has a **Jaipur / Gurugram switcher** in the banner (`/docks?facility=FAC-GGN-01`). Before this it only
ever showed Jaipur. Each facility gets its own board, KPI tiles and Needs attention. `/api/board` now also returns
`facilities`. Read-only change; capacity code untouched. 1135 tests, lint clean. **Not live yet:** the site runs
D27 (Aakash deployed `4a24bf3` at 12:00 IST); Rishi deploys D28 from `main` with a new deploy token.

## 🔁 Earlier (Rishi, 2026-12-06): "I might be late" no longer hands off (D27), merged; **deployed by Aakash 12:00 IST**
**Bug (live demo):** a vague delay ("I might be late") got "a person has your case" instead of slots. The capacity
layer was fine (options for every inbound Jaipur shipment in the day except SHP1015, which is meant to escalate).
Three causes in `agent/loop.py`, each fixed test-first (`tests/conversation/test_loop_handback.py`):
1. **The model could escalate as NO_FEASIBLE_SLOT without searching.** Now it may escalate only as DRIVER_REQUEST,
   SAFETY or CONTRADICTORY_DATA; code refuses and logs any other reason (prompt and tool enum updated).
2. **An escalated web thread never went back to the agent.** Now new details from the driver (a time, a delay, a
   window, a shipment reference, a delay/options request) reopen it **when code says so** (`domain/review.handback`):
   a case resolved on `/cases` (any outcome but CANCELLED_LOAD) → back to the agent, nothing written to the case; an
   untaken NO_FEASIBLE_SLOT / SHIPMENT_UNRESOLVED / LLM_FAILURE case → the agent closes it like `/cases` does
   (`casework.agent_close`, guarded, TAKE + RESOLVE audit rows, outcome OTHER, actor `setuhaul-agent`, never a
   reviewer). Everything else stays with the person. Trace step `reopen`, picked and decided by code; `/analytics`
   doesn't count agent closures as human reviews (new tile "Cases the agent took back").
3. **The question limit escalated a known shipment as LLM_FAILURE.** Now code searches from the backend ETA (latest
   update or plan, never before now, LOW) and the reply says the slots are based on the planned arrival and asks for
   the driver's time. Nothing found → NO_FEASIBLE_SLOT. Unfixed breakdowns are still asked about.
Docs: D27 added, D12 amended, state model §3 (reopen: ESCALATED → IDENTIFIED/NEW). 0 paid calls.
**Known limit (not fixed):** in system time mode there are no slots left for today after about 21:00 IST, so evening
chats still escalate, correctly. Use snapshot time mode (`SETUHAUL_DEMO_TIME_MODE=snapshot`) for evening demos.
**Deploy: REFUSED, not live yet (action: Aakash).** `fly deploy --ha=false` from `e256614` stopped at the token
check: *"invalid token: all tokens missing third-party discharge tokens … token 409fe638…"*. `fly machine list`
fails the same way, so the app-scoped deploy token in `var/fly-token` is no longer accepted. The site itself is **up
again** (`/healthz` 200 at 11:00 IST, `time_mode` system, `data_date` 2026-12-06), so the card may already be on the
account, but it runs the **old code** (before D27). **Aakash:** if billing isn't fixed yet, add the card at
https://fly.io/trial; then either deploy from `main` yourself (`fly deploy --ha=false`, then
`fly scale count 1 -a setuhaul-fde-demo` and `fly status`) or send Rishi a new deploy token
(`fly tokens create deploy -a setuhaul-fde-demo`). **Exactly 1 machine** (D16). Then run the five live checks in
the 2026-12-06 session log entry. No other host was tried.

## 🔁 Earlier (Rishi, 2026-12-02): live site DOWN, Fly trial ended (action: Aakash)
https://setuhaul-fde-demo.fly.dev is unreachable: the TLS handshake is reset, and `/healthz` gets no response. The DNS
still resolves. `fly status` with the deploy token returns **"trial has ended, please add a credit card by visiting
https://fly.io/trial"**, so Fly has stopped the app. The code is not at fault. **Aakash** (the account owner) has to
add a card at https://fly.io/trial: the app-scoped deploy token cannot change billing. After that:
`fly status -a setuhaul-fde-demo`, then `fly machine start <id>` (or `fly deploy --ha=false` from `main`).
**Keep exactly 1 machine** (D16). Expect the demo state to be reset. Check `/healthz` returns 200 and the pages load
behind the passcode. Until then, demo locally with `make demo`.

## 🔁 Earlier (Rishi, 2026-11-29): mic fixed, tap or hold (D18 amendment)
The assistant's 🎤 looked dead in Chrome on the Fly site: it was hold-only, so an ordinary click stopped recognition
before any audio was captured, and no error showed. Now a tap starts listening and Chrome ends it at the pause. A
press held 450 ms or longer still stops on release. Change is in `static/js/phone.js` only (`/driver` and `/chat`);
`/voice-check` stays hold-only. 1080 tests, lint clean, 0 paid calls. **To do (Rishi):** a real-mic check in Chrome on
the deployed site: tap 🎤, speak, pause, and the words should fill the message box.

## 🔁 Earlier hand-off (Rishi, 2026-11-26 evening): human review `/cases` merged and deployed
**`main` = round 6 merged** (WP8 `/cases`, D26 filled with evidence): 1080 tests, lint clean, scenarios 6/6,
integrity 335 runs / 0 conflicts, 0 paid calls. **Deployed 2026-11-26 17:15 IST from `a235179`, redeployed 17:25 from `6bdc7bc`** (docs only since; `fly deploy --ha=false`,
1 machine, health check 1/1, `/healthz` real clock, `data_date` 2026-11-26; `/cases` and `/api/cases` live behind the
passcode). Still to do by hand (needs the passcode, 0 paid calls for the reviewer side), a live check: escalate DRV015 on `/driver` → case appears on `/cases` → take → message →
resolve NO_SLOT_TODAY (or re-rank with a typed ETA and book) → driver sees the coordinator message.
- **What `/cases` does:** live queue (Open / Mine / Resolved, URGENT first), case view with code's ranked slots and an
  ETA re-run, actions take (guarded, 409 for the loser), book (same `hold_option` → `confirm_hold`, MANUAL_OVERRIDE,
  manager approval for NEEDS_APPROVAL), message, resolve, release, re-escalate. Every action is idempotent, audited in
  `case_actions`, Person on `/timeline`, counted on `/analytics`.
- **`capacity.py` changed** (optional args, defaults unchanged for the driver flow): `approved_reasons`, `source`,
  `replaced_by`/`replaced_note`. D26 sub-decisions 1–3.
- **Demo note:** SHP1015 has no FEASIBLE or NEEDS_APPROVAL slot in the data at its own ETA; the honest ending is
  NO_SLOT_TODAY. A typed ETA (e.g. 15:50) gives bookable slots and is recorded as the agreed ETA.
- **Roadmap / known gaps:** the coordinator confirmation is English only; a case with no identified shipment can only be
  messaged or resolved.
- **Local main checkout:** run `git pull` (the merge was pushed from a worktree).

## 🔁 Earlier hand-off (Aakash → Rishi, 2026-11-26 afternoon): build the human review page
**Live on Fly (1 machine), deployed from `main`:** round 4 (real clock D23, portal redesign D24, Stage removed) and
round 5 (create a shipment D25). 1019 tests, lint clean, scenarios 6/6, integrity 0. **Your task:** WP8 `/cases`,
spec [docs/specs/round6-human-review-spec.md](docs/specs/round6-human-review-spec.md), decision D26 (Pending).
Best demo window 10:00–19:00 IST. Later from Aakash's notes (`docs/ui/round4/reference/08`): live updates across
tabs, QR check-in, driver history, LangSmith.

## 🔁 Earlier hand-off (Aakash → Rishi, 2026-11-25 evening): round 3 build (done, merged)
Aakash approved a round 3 build after research (calm UI, analytics, standout features). Start with
[docs/specs/round3-handover.md](docs/specs/round3-handover.md): it says where each `build-*` branch stopped and
the order to finish. Spec: [round3-build-spec.md](docs/specs/round3-build-spec.md); decisions D19–D22 (Pending).
Research is on `research-3-ui`, `research-3-analytics`, `research-3-features` (docs only). `main` = deployed, green.
The Saturday runbook below still applies (freeze 15:00; anything unmerged by then goes in the deck as roadmap).

## 🔁 HAND-OFF: start here (previous) (end of Rishi's shift, 2026-11-24 evening)

**Deadline: Sat 28 Nov evening.** **The MVP is built, deployed and smoke-tested.** What's left is the Saturday runbook.
**Live demo:** https://setuhaul-fde-demo.fly.dev, Fly.io Singapore, **exactly 1 machine** (D16), deployed from `ca5ebc1`.
Pages: `/stage` (projector), `/board` (dock board + X-Ray + Reset demo), `/chat` (one driver), `/voice-check`.
The passcode is shared out of band, never committed. **Read next:** [docs/orchestration-log.md](docs/orchestration-log.md)
(agent board, findings, paid-call ledger).

**State of `main` (`ca5ebc1`):** 760 tests, lint clean, integrity 335 races / 0 conflicts, scenarios 6/6.
All six hand-ins are done (table below). Decision register D0–D18.

**Done on Rishi's shift (2026-11-24 evening):**
- **UI direction D17:** E "X-Ray" on board/stage + D's clearance card on the phone (research: `docs/ui/research-2.md`).
  `ui-design` and `ui-research-2` merged (docs).
- **Voice D18** (agent #7): `static/js/voice.js` (`SHVoice`), `input_mode` in the trace, `/voice-check`. Speech becomes text
  and runs the unchanged pipeline. The transcript is editable and never auto-sent; YES is a tap. Only D8-checked replies are
  read aloud, never in a wrong-language voice. After Rishi's laptop check, Hinglish uses the hi-IN voice.
  **Punjabi dropped to roadmap** (frozen `contracts.py` enum, no Punjabi TTS voice, no native checker).
- **UI build D17** (agent #8): X-Ray lens + `GET /api/feasibility`, words wired to cells, clearance card, race caption,
  attract loop (`/api/replay/l4`, badged REPLAY), voice controls, `/api/thread/{id}`, `/api/integrity`, `hold_expires_at`.
  `/api/handoff/{id}` left on its fallback. Screenshots: `docs/ui/build-screens/`.
- **Readout filled** from `eval/results`. 98.9% is now reproducible offline: `make rescore` →
  `multilingual-rescored.json`. Voice is added.
- **Deck:** 12 slides, Claude Slides artifact (Rishi's, private): https://claude.ai/artifact/K7sVjKksc23UGdqYnv6tDV.
  Source copy in [docs/deck/](docs/deck/README.md). No placeholders left.
- **Deployed twice** (`fly deploy --ha=false`). **Live smoke tests passed:**
  - Race DRV006/SHP1006 vs DRV013/SHP1013: one booking (SHP1006 on D2 12:00, SLOT-JAI-019); the loser got TAKEN_BY_OTHER and 3 new options.
  - L6 DRV015/SHP1015: PERISHABLE_URGENT hand-off, DELIVERED.
  - About 15 paid calls (ledger).

**Where things stopped:** nothing in progress. No open branches to merge.
`wip/ui-design` and `wip/ui-research-2` are superseded and safe to delete.

**Next, in order (exact next step first):**
1. **Sat 28 Nov, morning:**
   - On a fresh pull, run `make test && make lint && make integrity && make scenarios`.
   - If code changed since `ca5ebc1`, run `fly deploy --ha=false`.
   - Code freeze is 15:00.
2. **Live smoke tests** (runbook §3 step 4): the two-tab race and L6, then Reset demo. About 15 paid calls; say so first.
3. **Warm-up (runbook §4):**
   - 10 min before: open `/healthz` and press Reset demo.
   - In Chrome, open `/voice-check` and allow the mic for the Fly origin.
   - Projector shows `/stage`; keep `/board` in a second tab.
4. **After the demo:**
   - Revoke the Fly deploy token (`fly tokens list` / `fly tokens revoke <id>`) and delete `var/fly-token`.
   - Change the demo passcode (`fly secrets set SETUHAUL_DEMO_PASSCODE=…`): it was pasted into a chat on 24 Nov.
5. **Optional, costs money (ask first):**
   - `make accuracy` (36 calls), to report the resolved-time scorer natively instead of via `make rescore`.
   - `make demo` (~85 calls), only if the conversation code changes.

**How to run things:**
- Live runs read `.env` (`ANTHROPIC_BASE_URL=https://openrouter.ai/api`, an OpenRouter `sk-or-` key, model
  `anthropic/claude-opus-5.5`).
- Paid targets: `make test-llm`, `make accuracy`, `make demo` (`ARGS=--dry-run` counts calls for free).
- Deploy: Aakash's Fly account owns `setuhaul-fde-demo`. Rishi deploys with an app-scoped **deploy token**
  that Aakash sends privately (runbook §3, "Deploying from another laptop"). Always `fly deploy --ha=false`.
  On Rishi's laptop: `flyctl` is installed (Homebrew); the token is in `var/fly-token` (git-ignored, mode 600), used as
  `FLY_API_TOKEN="$(cat var/fly-token)" fly …`. An `export` in another terminal does not reach Claude's shell.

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
| 2 | Decision register | ✅ D0–D31 with evidence (D27 hand-offs started by code; D28 Docks facility switcher; D29 planned shipments booked by code; D30 Liquid Glass look; D31 public demo on Render) | [docs/decision-register.md](docs/decision-register.md) |
| — | State model doc | ✅ Done | [docs/state-model.md](docs/state-model.md): claims, holds, thread states, what the driver sees |
| 3 | Working prototype | ✅ Public on Render with no passcode (D31, `afe9727`, checks passed 2026-12-08). Fly (passcode, mentors) is up on D27; D28–D30 not deployed there yet | `src/setuhaul/`, https://setuhaul-fde-rrfh.onrender.com, https://setuhaul-fde-demo.fly.dev |
| 4 | Scenario run | ✅ Offline 6/6; live model run 2 4/6 on outcomes, 0 safety failures | `eval/results/metrics.json`, `eval/results/demo-run{1,2}/` |
| 5 | Integrity proof | ✅ 335 concurrent runs across 5 race types, 0 conflicts | `make integrity` → [eval/results/integrity.json](eval/results/integrity.json) |
| 6 | Client readout | ✅ Every number from `eval/results` (98.9% via `make rescore`), voice added. Deck: 16 slides (D27 lesson, D28 Docks, D29 portal row, dated 6 Dec 2026), also as PowerPoint | [docs/client-readout.md](docs/client-readout.md), [docs/deck/](docs/deck/README.md), [setuhaul-mentor-deck.pptx](docs/deck/setuhaul-mentor-deck.pptx) |

Legend: ✅ done · 🟡 in progress · ⬜ not started · 🔒 blocked

## In progress right now

The plan and schedule: [docs/build-plan.md](docs/build-plan.md) (approved; deadline Sat 28 Nov evening).
Claude orchestrates, running parallel agents in git worktrees, one per track.

| Task | Who | Started | Notes |
|---|---|---|---|
| Round 3 build ([spec](docs/specs/round3-build-spec.md), D19–D22) | **Rishi** (Claude orchestrating) | 2026-11-25 | **Merged to main 2026-11-25:** WP2 `/analytics`, WP4 `/timeline` + `/whatif`, WP3 `/lab` (guarded), WP1 checkpoint 1, plus the sh_sid page-load fix. 840 tests, lint clean, scenarios 6/6, integrity 335/0. **Deployed 2026-11-25 from `c9cfb01`** (`fly deploy --ha=false`, 1 machine): all new pages 200; live `/lab` 10 drivers → Booked 1 · Refused 9 · Conflicts 0, 7/7 invariants, `/api/board` unchanged; 0 paid calls. Rishi: keep other sessions' words hidden on `/timeline`. **Running now:** WP1 checkpoint 2 (`build-calm-ui`), WP3 control arm (`build-lab`). Don't push to those branches |
| Round 4: WP5 real clock (D23) + WP6 portal redesign, Stage removed (D24) | Claude (orchestrator, Aakash's shift) | 2026-11-26 | **Both merged to main 2026-11-26** (943 tests, lint clean, scenarios 6/6, integrity 0 conflicts). **Deployed 2026-11-26 13:08 IST** (`fly deploy --ha=false`, 1 machine): `/healthz` real clock, `data_date` 2026-11-26; all 8 pages and the APIs 200 behind the passcode, `/stage` 404, `/chat` 308; 0 paid calls. Pages: `/driver`, `/docks`, `/shipments`, `/analytics`, `/timeline`, `/whatif`, `/lab`, `/how-it-works`. Best demo window 10:00–19:00 IST (evening: `SETUHAUL_DEMO_TIME_MODE=snapshot`). DRV006 must name Jaipur. `build-calm-ui` WP1 cp2 is superseded; don't merge it. Next (Aakash's notes, `docs/ui/round4/reference/08`): TMS create/cancel/slot change, live updates across tabs, QR check-in, driver history, human review, LangSmith |
| Round 5: WP7 create a shipment (D25) | Claude (orchestrator, Aakash's shift) | 2026-11-26 | **Merged to main** (1019 tests, lint clean, scenarios 6/6, integrity 0). **Deployed 2026-11-26 13:49 IST** (1 machine; pages and `/api/shipments/form` 200; 0 paid calls). `/shipments` → Plan new shipment → timeline → driver app. Reset demo removes created shipments |
| Round 6: WP8 human review page `/cases` (D26) | Rishi (Claude orchestrating) | 2026-11-26 | **Merged to main 2026-11-26** (1080 tests, lint clean, scenarios 6/6, integrity 335/0, 0 paid calls). **Deployed 2026-11-26 17:15 IST** from `a235179`, redeployed 17:25 from `6bdc7bc` (1 machine); live browser check of the DRV015 flow still to do. Spec [round6-human-review-spec.md](docs/specs/round6-human-review-spec.md) |

## Next up

**First (Aakash):** deploy `main` for D28 + D29 (D27 is live since 12:00 IST, deployed by Aakash) with exactly 1 machine; then the D28, D29 and five D27 live checks. Steps: the hand-off at the top.

Sat 28 Nov: code freeze 15:00, final checks, live smoke tests, warm-up, demo. Then revoke the token and change the passcode.
The exact order is in the hand-off at the top.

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

### 2026-12-08 · Claude (Rishi's shift) · LinkedIn video + public demo on Render (D31)
- LinkedIn video (77 s, 4:5, captions + an original synthesised track) and post text, kept outside the repo. The demo footage:
  a Lab race recorded on a local server (snapshot clock, 0 paid calls) and the 2026-11-26 real-model race screenshots.
- Fly: the token Rishi was given is an org token for Aakash's personal org, which can't see `setuhaul-fde-demo`;
  nothing was deployed or changed there. Ask Aakash to revoke it (it was pasted into a chat).
- Render: public copy with no passcode, D31. Pre-flight on `afe9727`: `make test` 1144 passed, lint clean. Live checks:
  every page 200 with no login, Lab 50 → 1 booked / 49 refused / 0 conflicts, one chat message (2–3 paid calls on the
  FDE key, ~24 s). No code change.

### 2026-12-06 · Claude (Aakash's shift) · Liquid Glass look + one brand palette (D30)
Presentation only: `static/glass.css` + `static/js/glass.js`, linked from the nine portal pages (not login or
voice-check). Clear glass with no blur, gliding tab capsule, direct sidebar hop, hover lens and zoom, page cross-fades;
one indigo brand with status colours kept separate. No Python or API change: `make test` 1144 passed, lint clean.

### 2026-12-06 · Claude (Rishi's shift) · deck: D29 portal row, 6 Dec cover
- PowerPoint rebuilt (validated; cover, portal, lesson checked in a Keynote render). Cover dated 6 Dec 2026; portal
  updated for D29 (three apps can book, Shipments books its dock); lesson footer 1144 tests. **The public Slides
  artifact still has the old text on those three slides.** No code change.

### 2026-12-06 · Claude (Rishi's shift) · hand-off to Aakash: deploy D28 + D29
- No code change. Hand-off at the top asks Aakash to deploy `main` (`5868d76`) and run the D27/D28/D29 live checks;
  the repo deploy token is still dead, so Rishi can't deploy. Nothing claimed in *In progress right now*.

### 2026-12-06 · Claude (Rishi's shift) · D29: planned shipments booked by code, reefer driver filter
- Rishi's call (asked first): no slot → create + hand-off case; a delay → offer slots, driver says YES.
- Tests first (10 failing), then `plan_booking.py` (new), `POST /api/shipments` → `booking`, form `reefer_capacity_kg`,
  `shipments.js` driver filter + toast, `timeline.py` Code step and note, form copy. D25 tests updated where D29
  changes them (creating now books one slot; the live flow rebooks at YES). 1144 passed, lint clean, scenarios 6/6,
  integrity re-run 335 / 0 (recorded `eval/results/integrity.json` kept). Checked in headless Chrome: both timelines.
- **Not deployed.** Live check after the deploy: create on `/shipments` → toast "booked D… HH:MM" → Docks shows it;
  reefer at 18:30 → Cases has an URGENT case; reefer form lists only CAR002/CAR003 drivers.

### 2026-12-06 · Claude (Rishi's shift) · deck: D27 + D28, PowerPoint export
- Slides artifact (public) updated: new slide 14 `lesson` (“I might be late” got a person: 3 causes, 3 fixes, D27);
  `portal` Docks row Jaipur + Gurugram (D28), notes 1135 tests; `decides` and `architecture` say code starts hand-offs;
  `cases` adds “Hand back”; `demo` notes the vague-message answer. Repo copy in `docs/deck/` refreshed.
- `docs/deck/setuhaul-mentor-deck.pptx`: 16 editable slides with notes, built by `docs/deck/export/build-pptx.js`;
  validated, checked slide by slide in a Keynote render. The cover still says 28 Nov 2026: change it if the date moved.

### 2026-12-06 · Claude (Rishi's shift) · D28: Docks facility switcher (Jaipur / Gurugram)
- Tests first (3 failing), then `web/board.py` (`facilities` in `/api/board`) and `static/docks.html` (banner
  switcher `#facs`, `?facility=`, an unknown id goes back to `/docks`). 1135 passed, lint clean. 0 paid calls.
- Checked in headless Chrome at the snapshot: Gurugram shows D1, D2 and D3 (reefer), 21 of 27 slots free; Jaipur unchanged.
- **Live check after the deploy:** `/docks` → Gurugram → 3 docks; Jaipur → 6 docks; Reset demo keeps the facility.

### 2026-12-06 · Claude (Rishi's shift) · D27: hand-offs started by code, escalated threads return to the agent
- Branch `fix/agent-handback`, merged to `main`. Tests written failing first (38 failed before the fix), then fixed:
  1132 passed (was 1080; incl. web tests), lint clean, scenarios 6/6, integrity 335 runs / 0 conflicts (re-run
  today; the recorded `eval/results/integrity.json` from 24 Nov is kept, since the readout cites it). 0 paid calls.
- Code: `agent/loop.py` (`_guard` escalate reasons, `_reopen`, `_question_limit`, `_search`), `domain/review.py`
  (`handback`, `AGENT_ACTOR`), `casework.agent_close`, `domain/eta.backend_estimate`, `SearchInput.backend_eta`,
  `replies.planned_arrival_note`, prompts, `analytics.py`, `web/cases.py` (display names; the agent is never a
  reviewer), `web/timeline.py` + `trace.js` + `lens.js` (code steps shown as code).
- Real-seed tests added: DRV013 vague ×3 → slots from ETA008 (LOW); DRV015 reefer escalates PERISHABLE_URGENT and
  stays after a new time; timeline shows the reopen and the agent's close as Code.
- ~~Deploy refused~~ (deploy token rejected). **Deployed 2026-12-06 12:00 IST by Aakash from `4a24bf3`** (`fly deploy --ha=false`,
  logged in as Aakash; 1 machine, started, health check passing): `/healthz` real clock, `data_date` 2026-12-06; `/driver`,
  `/docks`, `/shipments`, `/cases`, `/analytics`, `/timeline`, `/whatif`, `/lab` 200 behind the passcode; 0 paid calls.
  Live checks (1)–(5) below **still to run**. The repo `var/fly-token` is dead: create a new one if Rishi needs to deploy.
- **Live checks to run after a deploy (daytime IST, system time):** (1) DRV013 "I might be late" → one question →
  vague twice → slots "based on your planned arrival"; (2) DRV015/SHP1015 escalates PERISHABLE_URGENT and stays
  escalated after a new time; (3) a no-slot case becomes "resolved by the SetuHaul agent" on `/cases` after the
  driver sends a daytime time, and the driver gets options; (4) a case a coordinator has taken stays with them;
  (5) `/analytics` "Cases resolved by a person" doesn't count the agent's closures.

### 2026-12-02 · Claude (Rishi's shift) · live site down: Fly trial ended
- Rishi couldn't open the site. `curl` to `/` and `/healthz` was reset during the TLS handshake; DNS resolves to 66.241.125.52.
  `fly status` returned "trial has ended, please add a credit card". Nothing changed in the code. Noted at the top for Aakash.

### 2026-11-29 · Claude (Rishi's shift) · mic fix: tap or hold (D18 amendment)
- Rishi reported the mic does nothing in Chrome on the Fly site (no error shown). Not a server issue: there is no
  Permissions-Policy header, and the voice tests pass. Cause: the mic was hold-only, so release stopped recognition.
- `static/js/phone.js` `initVoice`: tap starts listening, a second tap stops it, and a hold of 450 ms or more stops on
  release. The button stays on until recognition ends, with a "Listening… speak now" placeholder. Also fixed a stale
  `this.rec` when `startListening` ends synchronously. D18 amended. 1080 tests, lint clean, 0 paid calls.

### 2026-11-29 · Claude (Rishi's shift) · deck updated with rounds 3–6
- Deck artifact (https://claude.ai/artifact/K7sVjKksc23UGdqYnv6tDV) now 15 slides: new `portal` (eight apps, which can
  book; D20–D25), `lab` (/lab, D21), `cases` (/cases, D26); `demo` rewritten for the portal (Stage was removed in D24),
  hand-off slide points to /cases, roadmap gains the known gaps. `docs/deck/` refreshed. No code change, 0 paid calls.
- Not previewed in a browser here (no Playwright outside a project); heights checked by hand. Page through it once.

### 2026-11-26 · Claude (orchestrator, Rishi's shift) · round 6 human review `/cases` built and merged
- WP8 run by a fresh Opus agent on `build-human-review` in two checkpoints (read-only queue + case view, then actions),
  reviewed after each. Rishi decided the four open questions: manager approval via optional `approved_reasons` in
  `capacity.py`, MANUAL_OVERRIDE as the booking source, booking on a typed ETA allowed and audited, driver side gets a
  code-built confirmation + CONFIRMED + a 3 s poll.
- Follow-up fix (`a08a2f0`): a booking on a typed ETA records it as the agreed ETA (`eta_updates` OPERATIONS_OVERRIDE),
  so the Driver app no longer warns that the ETA is after the slot.
- Merged (`eeb92d2`); checks on the merge: 1080 tests, lint clean, scenarios 6/6, integrity 335/0
  (`integrity.json` restored). D26 evidence filled. 0 paid calls. Deployed from `a235179` (`--ha=false`, 1 machine).
- Round 6 DRV015 screenshots 01–13 re-shot after the typed-ETA fix (08: no stale ETA warning; 10: the agreed-ETA
  event); local FakeLLM server, snapshot clock, 0 paid calls.

### 2026-11-26 · Claude (orchestrator, Aakash's shift) · rounds 4–5 shipped, round 6 specified
- Round 4: WP5 real clock with the seed moved to today (D23), WP6 portal redesign from Aakash's reference screens with
  Stage removed (D24). Round 5: WP7 create a shipment with audit, timeline and driver hand-over (D25).
  All merged after review, deployed three times (`--ha=false`, 1 machine), free live checks pass, 0 paid calls.
- Round 6 (human review `/cases`, D26) specified and handed to Rishi.

### 2026-11-25 · Claude (orchestrator, Aakash's shift) · round 3 research + build start
- Verified Rishi's 24 Nov work: 760 tests, lint, scenarios 6/6, live site healthy on 1 machine.
- Research, 3 parallel agents (docs + static mockups only): `research-3-ui` (calm "timeline" design system,
  4 mockups, ≈4 h safe port), `research-3-analytics` (7 customer screens, every metric from real SQL;
  build Overview + Integrity first), `research-3-features` (22 ideas, top 5: break-it lab, booking timeline,
  ETA what-if, at-risk list, /proof).
- Aakash approved WP1–WP4: spec, D19–D22 (Pending), `calm.css` on main. 4 build agents started, then stopped
  at hand-off (token limit); WIP pushed to `build-calm-ui`, `build-analytics`, `build-lab`. No paid calls.

Newest first. One entry per working session: what you did, what's left half-done, and
anything the next person must know.

### 2026-11-24 · Claude (orchestrator, Rishi's shift) · UI round 2, voice, deploy, readout, deck
- **Start:** 715 tests green. The research agent had already finished (`ui-research-2`), so no new agent was needed.
- **Decisions:**
  - D17 UI: Rishi picked E + D's phone card.
  - D18 voice: I3 revised.
  - Punjabi to roadmap: frozen enum, no TTS voice, no native checker.
- **Merges:** `ui-design` + `ui-research-2` (docs; lint fixes in `docs/ui/tools/assemble.py`).
- **Specs → fresh Opus agents** in parallel, each branch reviewed before merge: `docs/specs/voice-spec.md` → `voice`;
  `docs/specs/ui-build-spec.md` → `ui-build`.
  - Read-only checks: the feasibility view only calls `repo` reads and pure domain code; the row-count test passes.
  - Local smoke of every route passed.
- **Readout fix:** 98.9% wasn't in any results file (only in the log). Added a tested `rescore()` and `make rescore` (free).
- **Slip:** one commit was pushed with an import-order lint error, because `make lint | tail` hid the exit code. Fixed in
  the next commit. Check exit codes, not tails.
- **Deploy:** installed `flyctl`; the token is in a git-ignored file. Deployed twice, still 1 machine.
  - Live smoke passed: race → one booking; L6 → urgent hand-off. About 15 paid calls.
  - Rishi's voice laptop check passed → `HINGLISH_TTS = "hi-IN"`.
- **Stopped at:** nothing in progress; MVP complete. Next: Saturday runbook (hand-off "Next" above).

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
