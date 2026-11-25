# Round 3, Track C: standout features, competitor scan, rubric fit

**Status:** research for Aakash and Rishi, 2026-11-25, written from the work order
[`docs/specs/round3-research-spec.md`](../../../specs/round3-research-spec.md). Docs and static mockups only. No code changes.
**Deadline context:** demo Sat 28 Nov, code freeze 15:00, scope frozen (STATUS). Every item below has an effort estimate
in build hours (one person who knows the repo, tests included) and a **demo-safe minimum**. Anything not built is
labelled *roadmap* (STATUS slide rule).
**Rubric shorthand** (brief p. 9): **FR** framing and data audit · **CD** conversation design · **CI** capacity
integrity · **FE** failure and escalation · **DD** decision defence. Brief *measures* (p. 9) are cited as **M:** plus the name.
**Source tags:** **[read]** = I opened the page · **[search]** = seen only in a search-result summary, a lead and not a
quote · **[repo]** = checked in this repo.

Mockups in this folder:
- [`mockup-proof-panel.html`](mockup-proof-panel.html) shows feature #1: break it yourself, with a live race and a control arm.
- [`mockup-whatif-timeline.html`](mockup-whatif-timeline.html) shows features #2 and #3: the booking timeline and the ETA what-if.

Both follow Track A's "calm" direction: white surfaces, one accent colour, plain words, no animation for its own sake.

---

## 0. The one-paragraph answer

Every competitor now claims AI agents that reschedule dock appointments by themselves: FourKites, project44, Uber
Freight and Oracle OTM. **None of them shows *why* an agent's booking is safe, and none of them proves the "one slot,
one truck" rule under concurrency** (§2). The brief rewards exactly that (CI, DD). So the winning features are not
more AI. They are **proof a judge can operate**:
1. A judge presses a button that fires 50 drivers at one slot on a throwaway copy. They see **1 booked, 49 refused,
   0 conflicts**, then the same race with the guard removed, which double-books.
2. A booking replays as a **message-to-rows timeline**, which the brief asks for by name in decision 2.
3. An **ETA slider** shows code re-deciding feasibility live, and names the *smallest change that would work*.
4. An **at-risk list** turns audit finding A27 into a live view: trucks whose own ETA already misses their slot,
   seen before they message.

All four are read-only or scratch-copy only, so none of them can hurt the demo DB. All four reuse functions that
already exist. The package is about 19 to 21 hours for two people (§5).

---

## 1. What already exists (so we don't re-propose it)

| Area | What is built and live | Where [repo] |
|---|---|---|
| Conversation | Extraction (EN/HI/Hinglish, 98.9%), state machine, code-supplied facts in replies (D8), one clarifying question at most (D15) | `agent/loop.py`, `agent/replies.py`, `tools/__init__.py` `_narrow_from_db` |
| Capacity | Per-slot claims, `BEGIN IMMEDIATE`, partial unique indexes, re-check at commit, idempotency keys | `capacity.py` (`hold_option`, `confirm_hold`, `_recheck`, `integrity_violations`), `migrations/001_capacity.sql` |
| Proof | 335 races, 0 conflicts (10 and 50 drivers, multi-slot, retries, expiry) | `tests/concurrency/*`, `eval/results/integrity.json` |
| Escalation | Hand-off record, routing to an on-duty contact, ops-queue fallback, urgent for reefer | `escalation.py` `escalate()`, `handoffs` table |
| Scheduler | FCFS vs scored dispatch proposal; never books | `scheduling/__init__.py` `plan()`, `propose_sequence()` |
| UI (D17) | X-Ray lens (`GET /api/feasibility`), clearance card, race caption, attract loop replay, `/api/integrity` (reads the recorded file) | `web/app.py`, `web/feasibility_view.py` `lens()`, `static/js/lens.js` |
| Voice (D18) | Browser dictation in, checked reply read aloud | `static/js/voice.js` |
| Round-2 ideas **not** built | "Pull the plug" LLM fault toggle, live 10-truck race button, `/api/handoff/{id}` expanded card | [research-2.md](../../research-2.md) §4 (#8, #9, #10) |
| Roadmap already declared | I1 "are you on time?" check-in, WhatsApp voice notes, Punjabi | STATUS *Ideas* table |

**Gaps in the code that the features below fill:**
- `handoffs.taken_by` and `handoffs.taken_at` exist in `001_capacity.sql` but **nothing writes them** (grep finds no
  use in `src/`). A supervisor "take case" needs no migration.
- `SimulatedClock` has `reset()` but no `advance()`, so a hold's 5-minute TTL can't be shown expiring on stage
  without waiting 5 real minutes.
- `/api/integrity` only reads the *recorded* `integrity.json`. Nothing on the live site runs a race.
- `lens()` always uses the ETA code would use now. It can't answer "what if they arrive at 12:40?".

---

## 2. Competitor and market scan: what they lack that we can show

| Player | What they claim (source) | What they don't show, which we can |
|---|---|---|
| **FourKites** (Loft agents, "Alan", "Tracy") | Agents do "ETA-driven appointment creation and rescheduling" and "automatic reslotting on disruption events". One agent "reschedules the appointment automatically, then notifies the relevant teams". Outreach over "email, WhatsApp, voice, and SMS". Agents "log why it happened and what rules were applied" [read fourkites.ai blog] | No public word on **concurrency** or on how two agents are stopped from promising one door. The audit log is a claim, not a screen. Its WhatsApp outreach is carrier communication, not a driver conversation |
| **project44** (Movement, Yard / Appointment Management) | Self-scheduling, auto booking, "rescheduling to match projected ETAs". Yard automation can "rebook the slot — all without a human in the loop on routine cases" [read project44 appointment page]. AI voice and messaging agents contact carriers [search, FreightWaves] | No driver chat, explainability, audit or double-booking guarantee on the product page (the page doesn't mention them) [read] |
| **Oracle OTM 26C**, "Dock Scheduling Assistant" AI agent | Natural-language requests: "request appointment options, schedule new appointments, reschedule…". It "prioritizes feasible and optimal appointment options" and "can automatically confirm bookings when sufficient information is provided". Review before confirming is only *advice*. It asks **one clarification request**, then returns an error [read Oracle docs] | This is the closest analogue to us, and it is built for the planner, not the driver. It has no enforced approval gate and no published concurrency story. Vague times ("may not produce a confirmed booking") fail, where we resolve "saade gyarah" to 11:30 |
| **Uber Freight** (Insights AI, 30+ agents) | "More than 30 AI agents automating execution across the shipment lifecycle" [read newsroom]. Scheduling agents handle "thousands of scheduling actions each day" and pull times from carrier emails [read Digital Commerce 360] | Company claims only, with no evidence published. Scheduling works from carrier email, not a driver's own words |
| **Samsara** + HappyRobot | Agents can "automatically call drivers or customers to notify them of shift details or order status" [read press release]. Trade press describes a voice bot calling a store to reschedule a late delivery [search, FleetOwner] | No capacity check or approval is described [read] |
| **HappyRobot** | Voice agents for check calls and appointment scheduling, with Uber Freight, Flexport and others as customers [search] | Scheduling claims are thinner than its carrier-sales claims [search]. No integrity story |
| **Opendock** (Loadsmart) | Carriers self-schedule. "The platform enforces your rules"; "Times that are closed or fully booked are not shown"; rescheduling is "subject to the rules your facility sets" [read Opendock blog]. Features include "Two-Way Communication", "Audit Evidence" and carrier scorecards [read features nav]. Its rule set reportedly includes an **overbooking** option [search] | A form, not a conversation: the carrier must know what they want. A late truck uses "Provide ETA" and a human reassigns doors [search] |
| **C3 Reservations** | Self-serve portal. Carriers "request an amendment" with a reason code. No-shows are marked automatically "after a configurable delay". Capacity is validated against shift rules [read C3 FAQ] | Rescheduling is a *request* for a human to approve by email. The FAQ does not address double-booking [read] |
| **Descartes** | Shippers, carriers and consignees schedule dock appointments. It does "automatic door assignments" [read]. An audit trail of edits is claimed [search] | No late-truck handling described [read] |
| **FreightTiger** (India) | "AI-native freight operating system". SIM, GPS and FASTag tracking with consent [read homepage; search on wiki]. A Share Trip link carries the ETA [search] | No dock or appointment scheduling, no driver chat, no agents on the homepage [read]. Its strength, tracking, is exactly what our data lacks (brief: "0 live GPS feeds") |
| **BlackBuck / Porter / LetsTransport** | Marketplace and fleet apps: GPS, payments, booking a truck [search] | Nothing on warehouse appointments or a WhatsApp driver bot was found [search] |
| **Indian WhatsApp reality** | Lobb runs each job as a WhatsApp group: "all you need to do is create a group" [read]. TruckSuvidha: drivers "respond quickly and easily" on WhatsApp, where SMS and email "were not effective" [read] | This proves the channel, but in these stories every booking decision is still a human in a group chat. Nobody automates the *safe* part |
| **Convoy** (shut down 2023) | Co-founder: automating pricing was "an expensive thing to teach a system"; "it was the whole system" [read FreightWaves] | Lesson for our pitch: don't sell "AI replaces coordinators". Sell "code guards capacity, the AI handles the words, and people keep the hard cases". That is the brief's own split (p. 3) |

**What the scan tells us:**
1. **Autonomous rescheduling is table stakes in marketing copy** (FourKites, project44, Oracle, Uber Freight). Saying
   "our agent reschedules" wins nothing.
2. **No vendor page I opened shows a concurrency guarantee or a reason per refused slot.** Two vendors claim audit logs,
   and nobody shows one. **Proof and explanation are the open ground**, and they are the rubric's heaviest lines (CI, DD).
3. **The driver-side conversation in Indian languages is absent everywhere**, and Indian freight already runs on
   WhatsApp. We have it, and it's measured (98.9%).
4. **Human approval is advice, not a gate**, at Oracle and project44 [read]. Our D7 (no booking without YES) and I6 (after
   21:00 always goes to a person) are enforced in code and tested. Say so.

---

## 3. What wins hackathon and FDE demos (evidence)

| # | Pattern | Source | What we take |
|---|---|---|---|
| W1 | A working live demo is "the single largest score differentiator". Polish beyond legibility "did not move the score". "Teams that say nothing breaks lose credibility instantly" [read] | dev.to, *What judges actually score* | Judges *operating* the proof beats any animation. Name our limits on screen |
| W2 | Agents should prioritise "transparency… explicitly showing the agent's planning steps", and "pause for human feedback at checkpoints" [read] | Anthropic, *Building effective agents* (brief further-reading #1) | The timeline (#2) *is* the planning steps. Take-case (#7) is the checkpoint |
| W3 | Counterfactual explanations "describe the smallest change to the world that can be made to obtain a desirable outcome" [read] | Wachter, Mittelstadt and Russell 2017, arXiv 1711.00399 | "Earliest that works" (#3): *reach the gate by 12:20 and D2 12:00 fits*. Code computes it, no model |
| W4 | Chaos engineering: measure the "measurable output", inject "real-world events", keep the blast radius "minimized and contained" [read] | principlesofchaos.org | #1 runs on a **throwaway copy** (contained blast radius). The output is "double bookings = 0" |
| W5 | Concurrency histories drawn as one horizontal line per client. Overlap means concurrency, order runs left to right [read] | M. Whittaker, *Visualizing linearizability*; Knossos/Porcupine render the same as SVG [search] | The race timeline in #1: one line per driver, the commit point marked, one green and the rest refused |
| W6 | A demo has to read in 2–5 minutes, with the problem made "concrete and human" [search: hackathon guides] | JetBrains judges' notes (403 when fetched, so not quoted), AngelHack | Seed IDs and real driver words, not abstractions |
| W7 | Detention: drivers were detained at "39.3 percent of all stops", reefer at "56.2%"; "$3.6 billion in direct expenses and $11.5 billion in lost productivity" (2023, US) [read] | ATRI, Sept 2024 | Context only, as the brief itself says. **Never a SetuHaul rupee figure** unless the planner gives us a rate |

---

## 4. Long list (22 ideas)

Effort: S ≤ 2 h · M 2–5 h · L > 5 h. ✅ = shortlisted (§5).

| # | Idea | Rubric | Effort | Verdict |
|---|---|---|---|---|
| 1 | **Break it yourself**: live N-driver race on a scratch copy, plus a **control arm** with the guard removed | CI, DD, M: conflicting allocations | M–L, 5 h (+2 h control) | ✅ #1 |
| 2 | **Booking timeline / decision replay**: message-to-rows audit per booking or hand-off | DD, CI, FE, brief decision 2 | M, 4 h | ✅ #2 |
| 3 | **What-if ETA slider + "earliest that works"** counterfactual on the X-Ray lens | DD, CI, FR, decision 3, 4, 11 | M, 3.5 h | ✅ #3 |
| 4 | **At-risk list**: A27 made live; trucks whose own latest ETA misses their current slot | FR, FE, M: options later infeasible | S–M, 2.5 h | ✅ #4 |
| 5 | **Rubric evidence wall** `/proof`: each rubric line → the live endpoint, test name, result file | DD, all | S, 2 h | ✅ #5 |
| 6 | **Dock-outage what-if cascade**: "if D4 fails 10:30–13:00", who loses their slot, what code would offer each, and the scheduler's re-sequence | FE, CI, optional scenario item 7, brief scenario item 5 | M, 4 h | ✅ #6 |
| 7 | **Supervisor take-case with reason** (writes the unused `handoffs.taken_by/taken_at`) | FE, decision 12 | S, 2 h | ✅ #7 |
| 8 | **Presenter fault switches**: LLM outage for the next turn (template + `LLM_FAILURE` hand-off) and **skip 5 min** (hold expires live) | FE, CI, decision 9 | S–M, 2.5 h | ✅ #8 |
| 9 | Disruption-wave replay: 25 scripted driver messages in 30 simulated minutes (brief p. 1 spike) with `TemplateLLM`, showing automation share and 0 conflicts | FR, CI, M: automation share | L, 5–6 h | Roadmap or stretch. `make scenarios` already proves most of it |
| 10 | Proactive outreach: send the at-risk driver a code-worded message with 3 options before they write | CD, FE | M, 4 h + I1 risk | **Roadmap.** WhatsApp only allows templates outside a customer-service window [read Meta]. STATUS I1 already says roadmap |
| 11 | Supervisor **approve** a NEEDS_APPROVAL option (after 21:00) → booking with `approved_by` | FE, decision 12 | L, 6 h | Roadmap: it is a new booking path into `capacity.py` three days before the demo. And L6 SHP1015's evening reefer slots are INFEASIBLE (D5 maintenance DEVT002), not NEEDS_APPROVAL, so it wouldn't even show in L6 |
| 12 | Cost-of-delay meter in rupees | FR | S | **Only as minutes** (`metrics.yard_waiting`: SHP1003 115, SHP1004 50, SHP1005 70 min waited, `eval/results/baseline.json`). A rupee figure only if the planner types a rate (a setting with no default). Belongs to Track B's analytics |
| 13 | Gate pass QR: the clearance card as a QR; a `/gate/{appointment_id}` page shows **live** status (CONFIRMED / moved / cancelled) | CD, CI | S–M, 2.5 h | Long list. Nice touch, low rubric weight. Good roadmap slide with `facility_checkins` |
| 14 | WhatsApp click-to-chat deep link / cab sticker QR (`https://wa.me/<number>?text=…`) [read WhatsApp FAQ] | CD (I9 adoption) | S, 0.5 h | Deck prop only: it opens WhatsApp, not our bot. Roadmap |
| 15 | FCFS vs scored toggle on the board: both plans' scores side by side, live | DD, decision 7, 8 | S–M, 2.5 h | Long list. `scheduling.json` and the readout already show the trade-off |
| 16 | Live audit explorer: click A14/A27 and run the committed audit SQL read-only | FR | M, 3 h | Long list. Strong FR, but FR is judged mostly on the documents |
| 17 | Duplicate-message storm: resend one driver message 20× and show one reply, one hold | CI, decision 9 | S | Folded into #1 (race type `retries_and_duplicates`) |
| 18 | Consignee/customer revised-ETA notice (brief p. 2 party) | FR | M | Roadmap |
| 19 | Carrier/dispatcher view of their trucks' exceptions (brief p. 2 party) | FR | M | Roadmap, or Track B |
| 20 | Voice-source ETA confidence one step lower (research-2 §4.1.3) | CD, CI | S | Roadmap. It touches `eta.py` rules |
| 21 | "Reply receipts": every digit in a reply links to the row it came from | CD, DD | S | Already in D17 (reply → lit cell wiring). Mention, don't rebuild |
| 22 | Multi-facility switch (Gurugram, RULE006 20-min grace) | FR | S–M | Long list. The board takes `facility_id` already |

---

## 5. Ranked shortlist (8)

Ranked by **value against effort, for this tournament**: rubric weight lifted, wow per hour, and risk to the
Saturday demo.

| Rank | Feature | Wow in one line | Rubric lifted | Hours | Risk | Demo-safe minimum |
|---|---|---|---|---|---|---|
| 1 | Break it yourself (live race + control arm) | A judge presses **Fire 50**: "1 booked · 49 refused · 0 double bookings". Then **Remove the guard**: "7 double bookings" | **CI**, DD, M: conflicts | 5 (+2) | Medium: CPU on a shared Fly VM | Live N=10 only; fall back to the recorded `integrity.json` with a "recorded" badge |
| 2 | Booking timeline (message → rows) | Click DRV006's booking: every step, who decided it (model or code), the rows written, times to the second | **DD**, CI, FE, decision 2 | 4 | Low: read-only | Timeline for web threads only (D14 traces), without the seed history |
| 3 | What-if ETA slider + earliest that works | Drag SHP1006 from 11:20 to 12:40: cells re-grey with code reasons. A line reads "Reach the gate by 12:20 → D2 12:00 fits" | **DD**, CI, FR, decisions 3, 4, 11 | 3.5 | Low: read-only | Slider in 15-min steps; counterfactual only for the selected slot |
| 4 | At-risk list (A27 live) | At 10:15, before anyone messages: "4 trucks can't make their slot on their own ETA" | **FR**, FE, M: options later infeasible | 2.5 | Low: read-only | Static list computed on load, no refresh |
| 5 | Rubric evidence wall `/proof` | One page, five rubric rows, each with a live link, a test name and a number from `eval/results` | **DD** (all) | 2 | Very low | A static HTML page in the build |
| 6 | Dock-outage what-if cascade | "If D4 fails 10:30–13:00: 2 bookings lose their slot. Code would offer SHP1009 → … and SHP1006 → …; 0 hand-offs" | FE, CI, scenario item 5, optional item 7 | 4 | Low: hypothetical, read-only | One preset outage (D4 10:30–13:00), no free input |
| 7 | Supervisor take-case with reason | Hand-off card → **Take case** → name + reason → the record shows "Taken by Meena (shift manager) 10:42: calling driver" | FE, decision 12 | 2 | Low: one conditional UPDATE | Button on the existing collapsed hand-off card |
| 8 | Presenter fault switches | "Pull the plug": the next turn's LLM fails → the template reply + an `LLM_FAILURE` hand-off. "Skip 5 min": the hold expires on screen | FE, CI, decision 9 | 2.5 | Medium: demo-only settings must default off | Only "skip 5 min"; the LLM fault shown from a recorded test transcript |

**Top-5 hours:** 5 (+2) · 4 · 3.5 · 2.5 · 2 = **17 h (19 h with the control arm)**.

### 5.1 #1 Break it yourself: live race with a control arm

**What it is.** A presenter- or judge-operated panel on `/board` (or a `/proof` tab). It has three buttons:
- **Fire 10** and **Fire 50** run `one_slot_N_drivers` once.
- **Resend ×20** runs the `retries_and_duplicates` race.

Each run happens on a **fresh scratch copy** (`var/race-<uuid>.sqlite`), never on `working.sqlite`. The result shows:
- the outcome counts
- `capacity.integrity_violations()` (the 7 invariants, by name)
- elapsed time
- a **swim-lane timeline**: one thin line per driver from barrier release to result, the winner's commit marked, losers
  ending in `TAKEN_BY_OTHER` (pattern W5)

**The control arm** is a fourth button, **Same race, guard removed**. On another scratch copy it drops
`ux_active_claim_per_slot` and the appointments partial index. Each driver then does exactly the brief's p. 4 sequence:
read "free", wait a few ms, write. There is no `BEGIN IMMEDIATE` and no conditional insert. `integrity_violations()`
then lists "slot with more than one ACTIVE claim: SLOT-JAI-048". The two results sit side by side:
**guarded 0 · unguarded n**.

**Wow moment.** A mentor presses it, not us. "Fifty drivers, one slot, right now, on the live server: one booking."
Then the control: "Here's what the brief's diagram does without our guard: seven trucks promised one door." That
answers p. 4's question ("What does your service do, and what does each driver hear?") in front of them. Tie it to
the client's own data: A26 shows one slot held by two confirmed bookings for almost three days.

**Rubric.** CI ("competing requests cannot create a double booking"). DD (evidence, not a claim). The brief measure
"conflicting or duplicate allocations". Brief decision 13 ("a concurrency test and its result"), now runnable live
instead of only as a file.

**Code decides, AI words.** No LLM anywhere in the path. It calls `capacity.hold_option` and `capacity.confirm_hold`
directly, the same functions the agent's tools call (`tools/__init__.py` `hold_option`, `confirm_hold`).

**Reuses.** `tests/concurrency/race_kit.py` `race()` (barrier + one connection per thread) and `option_for()`.
`conftest.py` `template_db` (look-alike SHPR001–SHPR060 copied from SHP1012). `test_integrity.py` `book()`.
`capacity.integrity_violations()`. `db.prepare_working_db` and `db.make_working_copy`. The move: lift `race()`, the
look-alike insert and `book()` into `src/setuhaul/proof.py` (tests can keep their own copies; `tests/` is untouched
by this research, the build decides). New endpoint `POST /api/proof/race {kind: "n10"|"n50"|"dupes"|"control"}`
behind the passcode, with a process lock so two presses never overlap. The scratch file is deleted after the run.

**Effort.** proof.py + endpoint + tests (scratch copy is used, demo DB row counts unchanged, control produces > 0
violations, guarded produces 0): 3 h. Panel UI + swim lanes: 2 h. Control arm: +2 h.

**Risks.**
- Fly `shared-cpu-1x`, 512 MB (`fly.toml`). The recorded 50-driver run averages 1.5 s locally (`integrity.json`: 15.23
  s / 10 runs). Expect 2–5 s on Fly, so show a spinner with "50 threads queued on one SQLite write lock".
- A judge pressing it 10 times means 10 disk copies: rate-limit to 1 at a time, and the turn cap already exists.
- The control arm could look like a straw man. Frame it honestly: "this is the brief's p. 4 diagram, executed",
  labelled *deliberately broken, throwaway copy*.
- It must never be wired to the demo DB. A test should assert that `working.sqlite` row counts are unchanged.

**Demo-safe minimum.** Fire 10 only, with the result as counts plus the invariant list (no swim lanes). If the
endpoint errors, show the recorded `integrity.json` row with a **RECORDED** badge (the `/api/integrity` path that
already exists).

### 5.2 #2 Booking timeline (decision replay, message → rows)

**What it is.** Click any booked cell or hand-off on the board to get a vertical timeline for that shipment. Each step
is one line: time (HH:MM:SS) · actor (**driver** / **model** / **code** / **database** / **person**) · what happened
in plain words · the row it left (id).

Example for DRV006 / SHP1006:

```
10:15:02  driver    "Traffic hai, gyarah bees tak pahunchunga" (voice)
10:15:04  model     read: ETA 11:20, cause traffic, fixed            — facts, not a decision
10:15:04  code      identified SHP1006 from the ETA (D15), not asked
10:15:05  code      checked 79 slots: 3 fit · 61 refused · 15 past  — reasons on hover
10:15:06  code      showed 3 options (not held)
10:15:31  driver    picked 1 → D2 12:00
10:15:31  code      HOLD H-… on SLOT-JAI-019, expires 10:20:31      — slot_claims row C-…
10:15:48  driver    YES
10:15:48  code      re-checked at commit: still feasible → BOOKED APT-…  — claim HOLD→BOOKING
10:15:49  code      reply check passed: 3/3 facts supplied by code (D8)
```

The model's lines are visibly *reads* and *picks*. Every decision line says **code** or **database**.

**Wow moment.** "Your system can't replay what happened to a booking: audit A25 and A26, no status history. Ours can,
for every booking, to the second." Then click the **loser** of the race and see `TAKEN_BY_OTHER`, re-checked at commit,
with 3 new options.

**Rubric.** DD (claims backed by evidence). CI (the state model made visible: shown ≠ held ≠ booked, the slot
lifecycle in CLAUDE.md). FE (hand-off timelines). **Brief decision 2's evidence is literally "a message-to-rows trace
for an unclear case"** (p. 8).

**Code decides, AI words.** The display is built after the fact from stored rows (D14 rule: faithful by construction).
The model's lines show only its extraction and tool pick.

**Reuses.**
- `loop.turn_trace()` (the D14 trace stored in `idempotency`) and `chat_messages`
- `holds` (`created_at`, `expires_at`, `hold_status`, `updated_at`)
- `slot_claims` (`claim_kind`, `claim_status`, `created_at`, `updated_at`)
- `appointments`, `handoffs.record_json`
- `feasibility_view.thread_view()`

New read-only endpoint: `GET /api/timeline?shipment_id=…`, scoped to the caller's session for web threads, like
`/api/thread`.

**Effort.** Endpoint + query + tests (DRV006 race winner, DRV013 loser, DRV015 hand-off): 2.5 h. Drawer UI: 1.5 h.

**Risks.** Seed bookings have no trace (they show "booked before the snapshot: APT1006 confirmed 2026-08-0x"; there's
no history to show, which is A26's point). Timestamps from `SimulatedClock` must be shown as scenario time, not
wall time.

**Demo-safe minimum.** Timelines only for web-thread shipments, drawn from the D14 traces plus `holds` and
`slot_claims`. No seed history.

### 5.3 #3 What-if ETA slider + "earliest that works"

**What it is.** On the X-Ray lens, a slider under the selected truck: **"If SHP1006 reaches the gate at [11:20 ▸]"**.
Moving it calls the lens with an ETA override and re-colours all 79 cells with code's verdicts and `Reason` names. That
covers `SLOT_ALREADY_STARTED` as the ETA slides past a slot's grace, `STARTS_AFTER_LAST_START → needs approval` after
21:00, and `AFTER_DRIVER_DEADLINE` against the driver's stated latest finish.

Under it, **one counterfactual line** (W3), computed by code: for each refused slot the driver cares about, the
**latest gate time that would make it feasible**, found by stepping `evaluate_options` back in 5-minute steps. Example:
*"D2 12:00 refused (SLOT_ALREADY_STARTED). It would fit if you reach the gate by 12:20."* For timing-independent reasons
(OVERWEIGHT, REEFER_REQUIRED) it says *"no arrival time fixes this: dock D1 max 25,000 kg"*.

**Wow moment.** A judge asks "what if he's later?" We drag, and the board answers in the code's words before anyone
speaks. It's the most direct picture of "code decides, deterministically, from rules", and it's the planner's real
question.

**Rubric.**
- DD and FR: assumptions made visible. The gate-to-dock 10 min (D5) and the 30-min grace (RULE002) show as the slider
  moves.
- CI: code decides feasibility.
- Decision 3 (ETA and how sure it is), decision 4 (feasibility, "a written check run on three shipments": run the
  slider on SHP1006, SHP1015, SHP1016), decision 11 (a refusal with a reason).

**Code decides, AI words.** Pure `domain/feasibility.py`. No LLM call. Nothing is written.

**Reuses.** `feasibility_view.lens()`: add an optional `eta=HH:MM` that replaces `est` with
`EtaEstimate(earliest=latest=…, confidence=HIGH, source=…, basis="what-if")`, like `capacity._recheck` already builds.
`domain.eta.anchor_hhmm()` for parsing. `lens.js` renderer unchanged. The counterfactual is a small pure function
`earliest_gate_for(slot_id)` in `feasibility_view.py`, at most 48 calls of 5 minutes each.

**Effort.** API param + counterfactual + tests (SHP1006 at 11:20 vs 12:40 changes D2 12:00 to `SLOT_ALREADY_STARTED`;
SHP1016 never fits D1, `OVERWEIGHT`/`DOCK_TYPE_MISMATCH`): 2 h. Slider UI: 1.5 h.

**Risks.** It must be labelled **WHAT-IF · nothing booked** so nobody reads it as a hold. The slider must not change
the driver's real thread.

**Demo-safe minimum.** Slider with four presets (11:20, 12:00, 12:40, 20:50) and the counterfactual for the
top-ranked refused slot only.

### 5.4 #4 At-risk list (A27, live)

**What it is.** A short list at the top of the board: **"Can't make their slot on their own latest ETA"**. One row per
truck, with shipment, current slot, latest ETA (and its `eta_update_id`), and the code `Reason`. Computed by running
`_recheck`-style feasibility of each live appointment's own slot against the truck's latest ETA.

At the 10:15 snapshot the seed suggests these rows (verify with a test before showing; numbers come from code, not
from this table):

| Shipment | Current slot (seed) | Latest ETA (eta_updates) | Likely reason |
|---|---|---|---|
| SHP1006 | APT1006 D4 10:00 | 11:20 HIGH (ETA006) | SLOT_ALREADY_STARTED |
| SHP1013 | APT1013A D2 11:00, pending | 11:00 LOW (ETA008) → late end 11:30 | SLOT_ALREADY_STARTED (11:30 + 10 > 11:30 grace) |
| SHP1014 | APT1014A D1 11:00, pending | 11:25 HIGH (ETA009) | SLOT_ALREADY_STARTED, and A13/A15 overweight on D1 |
| SHP1017 | APT1017 D1 12:00 | 12:45 LOW (ETA012) | SLOT_ALREADY_STARTED |

Audit A27 counts 9 such live appointments at 10:15 (including yard trucks SHP1003–1005). The list should match A27's
query, or explain the difference.

**Wow moment.** "Before a single driver messages, code already knows four promises are broken, from the ETAs they've
told us. Today nobody looks." That's the brief's p. 1 problem ("one delay breaks several promises"), seen live.

**Rubric.** FR (an audit finding turned into an operating view). FE (detects broken promises instead of letting them
lapse; A24: "never end silently"). The brief measure "options later found infeasible".

**Code decides, AI words.** Pure feasibility, read-only. **No outreach is sent.** Sending is roadmap (#10: WhatsApp
needs an approved template outside a customer-service window [read Meta templates]).

**Reuses.** `repo.live_shipments_for_facility()`, `repo.latest_eta_update()`, `domain.eta.estimate_eta()`,
`domain.feasibility.evaluate_options()`, `audit/A27_live_appointment_unmakeable.sql` as the test oracle. New read-only
`GET /api/at-risk?facility_id=FAC-JAI-01`.

**Effort.** 1.5 h API + test against the A27 oracle; 1 h UI row.

**Risks.**
- It overlaps Track B's analytics. Agree on one owner.
- It must not hint that we message the driver.

**Demo-safe minimum.** The list, computed on page load. Each row links to that truck's X-Ray lens.

### 5.5 #5 Rubric evidence wall (`/proof`)

**What it is.** One calm static page, five rows, one per rubric dimension (FR, CD, CI, FE, DD). Each row has:
- "What strong work looks like" (the brief's words)
- **our evidence**: a number from `eval/results/*.json`, the test names, a link to the live feature (#1–#4), and the
  document

Plus the nine brief measures with our result and its source file.

**Wow moment.** It's the last slide, live: judges can click any claim and see it. It's the opposite of "blur reads as
hiding" (W1).

**Rubric.** DD directly, and it routes judges to every other dimension.

**Code decides, AI words.** It's a document. Numbers come from `metrics.json`, `integrity.json`, `multilingual-rescored.json`
and `scheduling.json`, read at page load through existing endpoints or a tiny `GET /api/results`.

**Effort.** 2 h (1.5 h page + 0.5 h wiring). **Risk** very low. **Demo-safe minimum:** static HTML with the numbers
copied from the result files and the file named next to each.

### 5.6 #6 Dock-outage what-if cascade

**What it is.** One preset button: **"What if D4 breaks down 10:30–13:00?"** Code adds a hypothetical outage to the
snapshot (`snap.model_copy(update={"outages": …})`, nothing written) and lists every live appointment or hold on D4
in that window. For each it shows what `evaluate_options` would offer now, or "→ hand-off (no feasible slot)". It also
runs `scheduling.plan()` on the changed snapshot for the facility-level re-sequence (proposal only, with its score
next to the current plan's).

**Wow moment.** "A dock fails. Who's hurt, what would each driver be offered, and does the whole day still work?", in
one click, from the same rules. The live L5 scenario already shows one driver's side (re-check at commit). This shows
the facility's side.

**Rubric.** FE (the world changes). CI (no promise on a dead dock: `DOCK_UNAVAILABLE`). Brief scenario item 5 (the
option changes or disappears). Optional scenario item 7 ("the scheduling tool… proposes a new sequence after an ETA
update"). Decision 8 (when the schedule recalculates).

**Code decides, AI words.** Pure: `feasibility.evaluate_options` + `scheduling.plan`, with no LLM and no write.
Contacting drivers is roadmap.

**Reuses.** `repo.load_facility_snapshot`, `contracts.OutageView` (the shape `snapshot.outages` already uses), the L5
outage insert shape in `scenarios._apply_event` as a reference, `scheduling.plan()`, `scheduling.recommendation()`.

**Effort.** 2.5 h API + tests (D4 outage removes APT1009's slots, and SHP1009 CRITICAL gets an alternative or a
hand-off), 1.5 h UI.

**Risks.** It must be clear this is hypothetical (**WHAT-IF** badge). Real outages enter via `dock_status_events`,
which the demo doesn't write live.

**Demo-safe minimum.** One preset outage, results as a plain table.

### 5.7 #7 Supervisor take-case with reason

**What it is.** On the hand-off card: **Take case**, then name (from `facility_contacts`) and a one-line reason, then
`UPDATE handoffs SET taken_by=?, taken_at=? WHERE handoff_id=? AND taken_by IS NULL` (a conditional write, rule 4, so
two supervisors can't both take it). The card then shows "Taken by … at …". It appears in the timeline (#2).

**Wow moment.** L6 SHP1015 escalates as urgent, and someone *visibly* owns it within seconds. It closes the loop on
A22/A30: "the old system escalated to an address that doesn't exist; ours shows who has it."

**Rubric.** FE ("hands a human a complete record"). Decision 12 (human takeover). Brief boundary: "a person approves
or takes over".

**Code decides, AI words.** A person's action, recorded. No LLM.

**Reuses.** The `handoffs` columns that already exist (`taken_by`, `taken_at`), `escalation.recipient_label()`,
`db.transaction()`. Idempotent by `handoff_id`.

**Effort.** 1.5 h endpoint + test (second take refused), 0.5 h button. **Risk** low.
**Demo-safe minimum.** The button and the stamp. The reason is free text, stored in `record_json`'s notes, or a reason
column if the build adds a migration (prefer no migration: keep it in a JSON field).

### 5.8 #8 Presenter fault switches

**What it is.** Two presenter-only controls, hidden behind `?presenter=1` and the passcode:
- **Skip 5 min** calls a new `SimulatedClock.advance(minutes)` and then `capacity.expire_due_holds()`. On screen,
  a HELD cell's ring runs out and turns back to free, and the driver's next YES gets "your hold expired" plus fresh
  options.
- **Pull the plug** (research-2 #8): a `SETUHAUL_DEMO_FAULTS` setting, default off, makes the *next* turn's LLM call
  raise `LLMFailure`. That gives the template reply plus an `LLM_FAILURE` hand-off.

**Wow moment.** We break our own system on stage, and it fails safe (W1: "teams that say nothing breaks lose
credibility"). The brief's step 4 is literally "Break".

**Rubric.** FE (stale options, LLM failure → escalation). CI (TTL release). Decision 9 (stale options).

**Code decides, AI words.** The fault proves the opposite: when the AI is gone, code still answers safely.

**Reuses.** `clock.SimulatedClock`, `capacity.expire_due_holds()`, `agent/errors.py` `LLMFailure`, the existing
`LLM_FAILURE` escalation path, `config.Settings.from_env()` + `.env.example` (CLAUDE.md rule for new settings).

**Effort.** Skip: 1 h. Fault: 1.5 h. **Risks.**
- A fault flag left on in production. Make it per-session and one-shot, default off, with a test.
- `advance()` shifts every session's clock on the one machine. Fine for the demo, and Reset demo restores it.

**Demo-safe minimum.** Skip 5 min only.

---

## 6. Recommended package (about 1–1.5 days, two people)

Scope is frozen, so this is a **proposal for Aakash and Rishi to accept or cut**. It touches no frozen file
(`contracts.py`, `001_capacity.sql`) and adds **no state change to the demo DB** except #7's conditional UPDATE on a
column that already exists.

| Order | Person A (backend-leaning) | h | Person B (UI-leaning) | h |
|---|---|---|---|---|
| 1 | #1 `proof.py` + `POST /api/proof/race` + tests (scratch-copy only) | 3 | #5 `/proof` evidence wall (static first) | 2 |
| 2 | #3 lens `eta=` override + `earliest_gate_for` + tests | 2 | #1 proof panel + swim lanes | 2 |
| 3 | #2 `GET /api/timeline` + tests (DRV006, DRV013, DRV015) | 2.5 | #3 slider on the lens | 1.5 |
| 4 | #4 `GET /api/at-risk` + A27 oracle test | 1.5 | #2 timeline drawer | 1.5 |
| 5 | #1 control arm (guard removed, scratch copy) | 2 | #4 at-risk row + link to lens | 1 |
| | **Subtotal** | **11** | | **8** |

**Total ≈ 19 h** (top 5 with the control arm). Then, only if time allows: #7 take-case (2 h), #8 skip 5 min (1 h).
**Cut order if late:** the control arm first, then the swim lanes (keep counts), then the timeline's seed history.
Never cut #1's scratch-copy test.

**How it changes the 5-minute demo** (no change to the existing race and L6 flow):
1. Open on the **at-risk list**: "four promises are already broken; nobody's been told" (FR, 20 s).
2. The live two-phone race as today, then **click the loser → timeline** (CI, DD, 60 s).
3. **Drag the ETA slider** on SHP1006: code re-decides, "reach the gate by 12:20 for D2 12:00" (DD, 30 s).
4. **Hand a mentor the Fire 50 button**, then the control arm (CI, 45 s).
5. L6 hand-off as today (FE). End on **`/proof`** (DD).

**Decision register:** if accepted, each built feature gets a D-row (D19+) with evidence, per CLAUDE.md. The control
arm especially needs its framing recorded ("a deliberately broken copy of the brief's p. 4 sequence, never the
demo DB").

---

## 7. Say it in the deck as roadmap (not built; label it)

- **Proactive outreach** to at-risk drivers via WhatsApp **utility templates** (needed outside the customer-service
  window [read Meta]), with numbered reply buttons. Builds on #4. This is STATUS I1, reframed: we *detect* today,
  and we'll *message* in the pilot.
- **Supervisor approval** of after-21:00 options (RULE005) as a recorded, re-checked booking path (#11).
- **Dock-outage cascade that re-offers** to every affected driver automatically (#6 made live), with the driver's
  YES still required (D7).
- **Gate pass QR** checked at the gate against live status, feeding `facility_checkins` (#13).
- **Cab-sticker click-to-chat QR** (`wa.me` with a prefilled "late" message) for adoption (I9, #14).
- **Disruption-wave replay** on 2–4 weeks of real data: the readout's "before going live" ask (#9).
- **Consignee revised-ETA notices** and a **carrier/dispatcher exception view**, for the brief's other parties (p. 2).
- **Rupee cost of delay**, once the planner gives a detention rate. Until then we report minutes only (ATRI is US
  context, never SetuHaul data).
- **SIM/FASTag ETA signals** (FreightTiger-style, with driver consent) to lift ETA confidence, since the brief has
  "0 live GPS feeds". It would feed `eta_updates`, and code still decides.
- Already declared: WhatsApp voice notes, Punjabi and Marathi, a lower ETA confidence for voice (D18).

**One deck line for differentiation** (from §2): *"Competitors' agents reschedule on their own. Ours can prove, live,
that it never promises one dock twice, and it shows why each slot was refused."*

---

## 8. Sources

**Opened [read]:**
- FourKites, *How AI agents automate supply chain workflows*: https://www.fourkites.ai/blogs/supply-chain-workflows-ai-agents-automate
- project44, Appointment Management: https://www.project44.com/platform/yard/appointment-management/
- Oracle OTM 26C, *AI Agent: Dock Scheduling Assistant*: https://docs.oracle.com/en/cloud/saas/readiness/logistics/26c/otm26c/26C-otm-wn-f46361.htm
- Uber Freight newsroom, AI logistics network: https://www.uberfreight.com/en-US/newsroom/uber-freight-launches-industry-first-ai-logistics-network-at-scale-ushering
- Digital Commerce 360, Uber Freight agentic AI: https://www.digitalcommerce360.com/2025/09/16/uber-freight-agentic-ai/
- Samsara Beyond 2025 press release: https://www.samsara.com/company/news/press-releases/samsara-beyond-2025
- Opendock blog, self-scheduling: https://blog.opendock.com/self-schedule
- Opendock features navigation (page 404; nav text only): https://opendock.com/features/
- Opendock home (title only returned): https://opendock.com/
- C3 Solutions, dock scheduling FAQ: https://www.c3solutions.com/dock-scheduling/faq/
- C3 Reservations case study: https://www.c3solutions.com/c3-reservations/
- C3 dock scheduling page (navigation only returned): https://www.c3solutions.com/dock-scheduling/
- Descartes, dock scheduling and yard management: https://www.descartes.com/solutions/transportation-management/dock-scheduling-and-yard-management
- FreightTiger home: https://freighttiger.com/
- WhatsApp Business story, Lobb: https://www.whatsapp.com/stories/business/India/lobb?lang=en
- WhatsApp Business story, TruckSuvidha: https://www.whatsapp.com/stories/business/India/truck-suvidha
- WhatsApp FAQ, click to chat: https://faq.whatsapp.com/5913398998672934
- Meta, WhatsApp template fundamentals: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview
- FreightWaves, Convoy co-founder reflects: https://www.freightwaves.com/news/convoy-co-founder-reflects-on-digital-brokerages-rise-and-fall
- ATRI, detention research (Sept 2024): https://truckingresearch.org/2024/09/new-research-documents-substantial-financial-and-safety-impacts-from-truck-driver-detention/
- Anthropic, *Building effective agents*: https://www.anthropic.com/engineering/building-effective-agents
- Wachter, Mittelstadt and Russell, counterfactual explanations: https://arxiv.org/abs/1711.00399v2
- Principles of Chaos Engineering: https://principlesofchaos.org/
- M. Whittaker, *Visualizing linearizability*: https://mwhittaker.github.io/blog/visualizing_linearizability
- dev.to, *What judges actually score*: https://dev.to/kurbaitaev/what-judges-actually-score-notes-from-a-year-of-hackathon-judging-3p4l

**Search summaries only [search]:**
- FourKites Appointment Manager (SDCExec): https://www.sdcexec.com/warehousing/automation/news/22877314/fourkites-automation-and-communication-to-streamline-deliveries
- project44 Movement (FreightWaves): https://www.freightwaves.com/news/project44-unveils-movement-a-revolutionary-decision-intelligence-platform-for-supply-chain-management
- HappyRobot (company blog): https://www.happyrobot.ai/blog/ai-workers-for-logistics
- FleetOwner on Samsara announcements: https://www.fleetowner.com/technology/article/55299204/samsara-rolls-out-biggest-set-of-new-product-announcements-ever
- Opendock appointment statuses and rules (Zendesk; "overbooking" rule mentioned in summary): https://opendock.zendesk.com/hc/en-us/articles/14478213377939-Appointment-Statuses
- FreightTiger SIM tracking (Confluence): https://freighttiger.atlassian.net/wiki/x/DYCaDg
- BlackBuck App Store listing: https://apps.apple.com/in/app/blackbuck/id6499570896
- Porter trucks: https://porter.in/trucks
- Knossos (Jepsen checker): https://github.com/jepsen-io/knossos
- JetBrains, *How to win a hackathon* (403 when fetched): https://blog.jetbrains.com/ai/2026/06/how-to-win-a-hackathon-notes-from-the-judging-table/
- AngelHack demo tips: https://angelhack.com/blog/10-tips-to-help-you-rock-your-next-hackathon-demo/

**Repo [repo]:** `docs/brief.pdf` pp. 1–10 · STATUS.md · `docs/decision-register.md` D0–D18 · `docs/ui/research-2.md` ·
`docs/client-readout.md` · `docs/deck/slides/*.html` · `src/setuhaul/{capacity,escalation,repo,clock}.py` ·
`domain/feasibility.py` · `scheduling/__init__.py` · `web/{app,feasibility_view}.py` · `tests/concurrency/*` ·
`migrations/001_capacity.sql` · `eval/results/{integrity,baseline}.json` · `audit/findings.md` (A13, A22, A24–A27, A30) ·
read-only query on `data/setuhaul.sqlite` (current appointments vs latest `eta_updates` at 10:15).
