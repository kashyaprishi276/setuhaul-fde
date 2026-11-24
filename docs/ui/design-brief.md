# UI design brief: the work order for the design agents

**Status:** open, 2026-11-24 (Aakash). **Owner of the result:** whoever is on shift reviews and picks.
**Goal:** a UI that makes our product look different from every other candidate's, even though
~80% of the backend logic is the same for everyone. We do **not** add features (decided
2026-11-24: no time). We make what the service *already does* visible, interactive and memorable.

**This phase produces designs only.** Nothing in `src/` changes now. When the build slot comes
(after Phase 3 deploy, see [build-plan §6](../build-plan.md)), an agent builds the chosen design
from the files in `docs/ui/`.

---

## 1. Who looks at it

| Viewer | Where | What they must feel in 10 seconds |
|---|---|---|
| **FDE mentors** (judges) | projector + their own laptop, live demo | "Code decides capacity, the AI only reads and writes words, and I can *see* that." Rubric (brief p. 9): framing, conversation design, capacity integrity, failure + escalation, decision defence |
| **Driver** | phone, WhatsApp-like, limited text literacy, Hindi/Hinglish/English | Simple, big numbered choices, digits for times, the dock and "reach the gate by" always visible |
| **Ops planner / coordinator** | desktop, all day | What's free, held (with TTL), booked, blocked; which trucks escalated and why; nothing surprising |

## 2. The surfaces (exist today as plain HTML + vanilla JS; redesign them)

1. **`/chat`**: driver chat. Today: driver picker (seed drivers + live shipments), message log, quick
   buttons `1 2 3 YES No`, thread state label.
2. **`/board`**: live dock board. Today: docks × hours timeline (Jaipur), slot states FREE / HELD /
   BOOKED / BLOCKED / OUTAGE / PAST, a red "now" line, escalation (hand-off) list, "Reset demo".
3. **`/login`**: passcode gate.
4. **Optional, strongly encouraged: a "demo stage" layout** for the live presentation: two driver
   phones side by side + the board, so the two-tab race (DRV006/SHP1006 vs DRV013/SHP1013 for one
   noon slot → exactly one booking, the loser gets a reason + new options) reads at a glance on a
   projector. It must be built from the same three surfaces, not a fake.

## 3. Data the UI can show (real, today)

Only what these return, or what is already in the DB and could be exposed **read-only** by a thin
endpoint. If a design needs a new read-only field, list it in `handoff.md` §API.

- `GET /api/board?facility_id=` → `{facility{facility_id,facility_name,open_time,close_time}, now,
  docks[{dock_id,dock_code,dock_type,max_vehicle_weight_kg,dock_status}],
  slots[{slot_id,dock_id,start,end,state,shipment_id,note}],
  handoffs[{handoff_id,shipment_id,reason_code,urgency,delivery_status,created_at}]}`
- `GET /api/drivers` → `[{driver_id,name,shipments[{shipment_id,facility,planned_eta,dock_type,status}]}]`
- `POST /api/chat {driver_id,text,client_msg_id}` → `{thread_id, reply, state, turns_left}`
  (`state` ∈ NEW, IDENTIFIED, OPTIONS_SHOWN, HELD, CONFIRMED, ESCALATED, CLOSED)
- `POST /api/reset` → `{ok, now}` · `GET /healthz` → `{ok, now}`
- In the DB, exposable read-only: `holds.expires_at` (hold TTL countdown), `thread_state`
  (`state`, `shipment_id`, latest `facts_json`, `options_json`, `language`, `clarification_count`,
  `turn_count`), `handoffs` (`reason_code`, `urgency`, `delivery_status`, full `record_json`),
  `eval/results/integrity.json` (335 races, 0 conflicts), `eval/results/metrics.json`.
- **Not stored today:** a per-turn log of which tool the LLM picked and what the check returned
  (`idempotency` keeps only keys + result JSON). A per-turn trace panel therefore needs a small
  read-only addition (e.g. `/api/chat` also returning `{facts, tool, check}` for that turn). Design
  for it if it's worth it, specify the exact shape in `handoff.md` §API, and make the screen still
  work without it.
- Polling is fine (the board polls today). SSE is allowed if a design really needs it; say so.

**Strong differentiator candidates** (visualise, don't invent):
- A **"why" / trace panel** per driver turn: *driver text → facts extracted (LLM) → tool picked
  (LLM, from the allowed set) → feasibility + re-check at commit (code) → reply (LLM wording, code
  facts)*. Make the LLM/code boundary visually obvious.
- The **slot lifecycle** as motion: available → held (TTL ring counting down) → confirmed; held →
  expired/released. Showing an option is **not** a hold: the UI must never imply otherwise.
- The **race moment**: two claims hit one slot, one wins, the other bounces with a reason.
- **Integrity proof** as a live-feeling stat (from `integrity.json`, labelled as the test run).
- **Escalation hand-off card** that looks like a real, complete record, with urgency.
- Bilingual: Hindi/Hinglish text renders well (Devanagari font stack), times always in digits.

## 4. Hard constraints

- **No new product features.** Slide rule: never let the UI hint at more than the code does. No
  fake GPS maps, no check-in pop-ups (I1 is roadmap), no voice notes (I3).
- **Stack:** static HTML + CSS + vanilla JS served by FastAPI. No Node build step (Docker image stays
  simple). CDN libraries allowed only if pinned to an exact version (cdnjs / jsdelivr / unpkg), and
  only if they earn their place. Fonts: Google Fonts or system.
- Driver chat works at **360 px** wide. Board works at **1280 px** projector and 1440+ laptop.
- Light and dark themes via CSS custom properties. WCAG AA contrast. Slot states must not rely on
  colour alone (pattern, icon or label too).
- Every time shown is from the API; mock data in mockups must use real seed IDs (SHP1006, DRV013,
  DRV015/SHP1015, APT…, Jaipur docks D1–D6) and the 10:15 on 4 Aug 2026 demo clock.
- Performance: the board renders ~150 slots and re-polls every 2–3 s without jank.

## 5. Deliverables (all under `docs/ui/`)

| File | Who | Content |
|---|---|---|
| `research.md` | research agent | Current (2025–2026) UI patterns worth stealing, each with source URL, what it is, why it fits us, how we'd adapt it. Areas: ops/logistics dashboards, dock & yard scheduling timelines, live multiplayer/collab boards, chat-first products, **AI agent transparency UIs** (showing tool calls / reasoning steps), real-time contention visualisation, mobile chat for low-literacy users, motion design for state changes. Plus an anti-pattern list and what competing "AI dashboard" demos usually look like (so we avoid looking the same) |
| `directions.md` + `mockups/direction-{a,b,c}/*.html` | design agent | Three distinct visual directions, each with board + chat + demo stage. Static HTML that opens from `file://` with inline mock data (real seed IDs). Each with a one-paragraph rationale tied to the rubric |
| `design-system.md` | design agent | For the recommended direction: tokens (colour light/dark, type scale, spacing, radius, motion durations/easings), slot-state encodings, components list with states |
| `final/` | design agent | The recommended direction polished: `board.html`, `chat.html`, `stage.html`, `login.html`, `tokens.css` |
| `handoff.md` | design agent | Build notes for the later build agent: file-by-file mapping to `src/setuhaul/web/static/`, every API field each screen reads, any new **read-only** endpoint needed (with exact JSON shape), libraries + pinned versions, what to cut first if time runs short |

## 6. Rules for the agents

- Fresh agents, own branch `ui-design`. **Write only inside `docs/ui/`.** Do not touch `src/`,
  `tests/`, `data/`, `contracts.py`, migrations, STATUS.md or the decision register.
- Never merge to `main`. Commit on the branch; the person on shift reviews and merges.
- Cite every external pattern with a URL. Don't copy any product's branding or proprietary assets.
- Done = all §5 files exist, every mockup opens from `file://` with no console errors, and each
  direction is clearly different (not three colourways of one layout).

## 7. Orchestrator answers to the research gaps (2026-11-24, after `research.md` 7d2f592)

1. **Demo clock ticks.** The web app uses `SimulatedClock`: it starts at 10:15 on 4 Aug and moves
   with real time, and "Reset demo" restarts it. A hold's 5-minute TTL really counts down, so the
   **TTL ring is truthful**. Drive it from the server's `expires_at` and `now`, never a local timer.
2. **Allowed read-only additions** (list each in `handoff.md` §API with its exact JSON). They only
   display what the DB already holds, and they add no product behaviour:
   - `hold_expires_at` on HELD slots in `/api/board`
   - `GET /api/integrity`, serving `eval/results/integrity.json` with its run date (or inline it at build time)
   - `GET /api/thread/{thread_id}`: `state`, `options_json` (what was *shown*, not held), `facts_json`, `language`
   - the per-turn trace on `/api/chat`: `{facts, tool, check:{result, reason_code, slot_id, at}}`.
     **Aakash hasn't approved this yet.** Design the race and the trace panel to use it, and give
     every screen a no-trace fallback (the race shown from the two chat replies plus the board).
3. **Demo stage at 1280 px:** phones may shrink to 320 px, and the board on the stage may zoom to
   a time window (e.g. 11:00–14:00). Stage only, never on the real `/chat` and `/board`.
4. **Driver picker** is a presenter control, styled as demo tooling, not as part of the driver's product.
5. **Failure states are required** on every surface: API down, stale board (show its age), 401
   mid-demo, 429 turn cap, LLM unavailable (the service escalates; show that honestly).
6. **Board renderer:** our own lane renderer, updating only the slots that changed (keyed by
   `slot_id`). No FullCalendar Premium, no vis-timeline.
7. Use `research.md` as the evidence base. Build the three directions from its seeds (Control
   Room, Two Desks, Gate Pass), unless you can name a stronger direction and say why.
