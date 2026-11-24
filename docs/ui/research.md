# UI research: patterns worth adapting for SetuHaul

**Status:** research row of [design-brief.md §5](design-brief.md). Written 2026-11-24 by the research agent.
**Read this first if you are the design agent.** The shortlist and the three direction seeds are at the end.

## How to read this

- Each pattern has: **source(s)**, **what it is**, **why it fits SetuHaul** (the surface and the rubric
  measure it helps), **how we'd adapt it**, and **effort** (S = under half a day, M = about a day,
  L = more than a day). Effort assumes the brief's stack: static HTML + CSS + vanilla JS, pinned CDN
  libraries only, no build step.
- Rubric shorthand (brief p. 9): **FR** framing · **CD** conversation design · **CI** capacity
  integrity · **FE** failure + escalation · **DD** decision defence.
- Surfaces: **/chat**, **/board**, **/login**, **STAGE** (the demo-stage layout).
- Source tags: **[read]** means I opened the page and read it. **[search]** means I only saw it in
  a web search result summary. Treat [search] sources as leads to check, not quotes.
- "Real data" notes say which field from brief §3 drives the pattern. Where a pattern needs a field
  that `/api/board` or `/api/chat` does not return today, it says **needs read-only field** so the
  design agent can list it in `handoff.md` §API.

---

## A. Ops dashboards and dock/appointment timelines

### A1. Docks-as-rows resource timeline ("one lane per door")
- **Sources:** Infor WMS dock scheduling: a single-day timeline of which appointments fall on each
  dock door [read] https://docs.infor.com/wms/2022.x/en-us/useradminlib/sceapptug/rti1649875157517.html ·
  Opendock calendar grid, "dock status, available time slots, and scheduled appointments, all at once"
  (Aug 2025) [read] https://blog.opendock.com/delivery-appointment-schedule?hsLang=en ·
  vis-timeline groups (one row per group, range and background items, a current-time bar)
  [read] https://visjs.github.io/vis-timeline/docs/timeline/
- **What it is:** The standard dock-scheduling view. Each dock is a row, time runs left to right, and
  appointments are blocks. Vendors add filters (carrier or load type) and an audit trail for moves.
- **Why it fits:** It is what a real planner expects to see on /board, so it gives FR credibility.
  Our board already has this shape. The job is to make it read as **capacity**, not as a calendar.
- **Adapt:** Keep our hand-rolled lane renderer, which already draws ~150 slots fast. Don't adopt
  vis-timeline: it adds weight and fights our own state styling. Do **not** use FullCalendar
  resource timeline: it is a **Premium (paid) feature** [read] https://fullcalendar.io/docs/timeline-view.
  Add per-row dock metadata (type, max weight, `dock_status`) as a fixed left gutter, put the row
  label in tabular figures, and add an hour grid with half-hour ticks.
- **Effort:** S (restyle what exists).

### A2. Background bands for "can't book here" (outage, blocked, past)
- **Source:** vis-timeline `type: 'background'` items: non-editable shaded spans behind normal
  items [read] https://visjs.github.io/vis-timeline/docs/timeline/
- **What it is:** Unavailable time is drawn as a shaded band behind the lane, not as an appointment
  block, so it reads as a property of the dock rather than as a booking.
- **Why it fits:** /board. Our OUTAGE / BLOCKED / PAST states are currently drawn the same way as
  bookings. Turning them into texture under the lane makes FREE vs taken readable in one glance,
  which supports CI. It also helps FE: a dock outage visibly explains why options moved to another dock.
- **Adapt:** PAST becomes a grey wash left of the now-line. OUTAGE gets a diagonal hatch with an
  icon and the `note` text. BLOCKED gets a dotted hatch. Only FREE / HELD / BOOKED are "slots" with
  borders. Pattern plus label, so state never relies on colour alone (§4).
- **Effort:** S.

### A3. "Now" line plus a past wash (the airport-board clock)
- **Sources:** vis-timeline `showCurrentTime` bar [read] (as above) · Flighty: "There's something
  comforting about information always being there… you don't have to check" [read]
  https://developer.apple.com/news/?id=970ncww4
- **What it is:** One strong vertical "now" marker, with the clock time printed on it, and
  everything left of it visibly spent.
- **Why it fits:** /board and STAGE. The demo clock (10:15, 4 Aug 2026, from `now`) is the anchor
  for every ETA argument ("reach the gate by 11:40"). Printing the time on the line, from the API,
  stops judges asking "what time is it in the demo?" (FR, DD).
- **Adapt:** Label the line `10:15 IST · demo clock` using `now`. Never use the browser clock. Use
  the same time in the chat header so the phone and the board visibly share one clock.
- **Effort:** S.

### A4. TV / wall mode for the floor
- **Source:** Opendock "TV mode" shows live dashboards on large screens for warehouse floor teams
  [read] https://blog.opendock.com/delivery-appointment-schedule?hsLang=en
- **What it is:** A read-only, big-type, no-chrome variant of the scheduler for a wall screen.
- **Why it fits:** It is the honest real-world reason our board needs a projector mode, so it isn't
  a demo trick (FR). It also doubles as the STAGE board panel.
- **Adapt:** `?tv=1` (or a class on `<body>`) hides controls, raises the base font to 18–20 px,
  thickens slot borders and hides PAST hours before 08:00. No new data.
- **Effort:** S.

### A5. Capacity strip per dock (utilisation at a glance)
- **Sources:** Data-dense utilitarian UI: sparklines, small status glyphs, "saturated hues reserved
  for state and threshold exceptions", "metrics are never encoded by color alone" [read]
  https://trends.daisyui.com/trend/data-dense-utilitarian-ui/ · INFORM YMSlite pairs a live yard
  overview with a compact KPI view (Apr 2026) [search]
  https://www.sdcexec.com/software-technology/software-solutions/news/22962392/inform-software-inform-launches-yard-dock-gate-management-solution
- **What it is:** A thin bar or count next to each dock row, such as `free 3 · held 1 · booked 7`.
- **Why it fits:** /board. The coordinator asks "what's free?" first (brief §1). Counts computed in
  the browser from `slots[]` are honest and cost nothing (CI).
- **Adapt:** Show counts for the remaining day only (after `now`). Use digits with a small
  state glyph each, not a donut chart (see anti-patterns).
- **Effort:** S.

### A6. Cross-highlight: hover one thing, light it up everywhere
- **Source:** Kraken Pro highlights the same price level across the chart, depth chart and order
  book on hover (summarised in Vega's community thread) [search]
  https://community.vega.xyz/t/how-do-you-want-to-see-your-order-book/330
- **What it is:** Linked views. Hovering an entity in one panel highlights it in every other panel.
- **Why it fits:** /board and STAGE. Hovering a hand-off card highlights that shipment's slot (if
  any) on the timeline, and hovering a slot highlights its shipment in the hand-off list or in the
  stage phone. It ties "the chat said X" to "the board shows X" (DD).
- **Adapt:** Use `data-shipment="SHP1006"` on every element and toggle a single CSS class on hover.
  No library.
- **Effort:** S.

---

## B. Live boards: presence, optimistic updates, conflict feedback

### B1. Presence as "who is touching what" (not cursors)
- **Sources:** Liveblocks presence: avatar stacks, selections in each user's colour, typing flags,
  and **AI agents publishing presence like a user** with a TTL so a crashed agent disappears on its
  own [read] https://liveblocks.io/docs/use-cases/presence
- **What it is:** Ephemeral "who is here, and what are they on" state, kept apart from durable
  data, with expiry.
- **Why it fits:** STAGE and /board. The two drivers in the race are, in effect, two "users" on one
  slot. A small driver tag (`DRV006`, `DRV013`) on the slot they are looking at makes the contention
  visible **before** anyone commits (CI). The TTL idea matches our hold TTL.
- **Adapt:** We have no presence channel and won't add one. Derive it on STAGE only, from each
  phone's latest `/api/chat` response (`state`, plus the trace fields if built). Show it as a
  dashed outline labelled **"shown to DRV006, not held"**. That label is mandatory so the UI never
  implies that showing an option is a hold (CLAUDE.md slot lifecycle).
- **Effort:** M (needs the optional trace field to know which slot was offered).

### B2. Smooth remote updates without jank
- **Source:** Liveblocks on animating multiplayer cursors: updates arrive throttled and jittery;
  use **linear** CSS transitions (easing looks choppy per update), springs for momentum, splines
  for accuracy [read] https://liveblocks.io/blog/how-to-animate-multiplayer-cursors
- **What it is:** Rendering techniques for state that arrives in polled batches.
- **Why it fits:** /board polls every 2 s, and today it rebuilds the whole DOM on each poll, which
  is what causes flicker. Brief §4 asks for 150 slots every 2–3 s without jank.
- **Adapt:** Key each slot element by `slot_id`, diff on each poll, and only touch elements whose
  `state` or `shipment_id` changed. Animate only those (see F1). The rest of the DOM stays put.
- **Effort:** M (refactor of the renderer, the biggest technical win on the board).

### B3. "This changed since you last looked" flash
- **Sources:** Split-flap boards that flip only the characters that changed and are
  reduced-motion aware [search] https://github.com/baspete/Split-Flap ·
  https://21st.dev/@f0rextasy/components/split-flap/custom-departures-board
- **What it is:** Changed cells get a brief, local animation, and unchanged cells stay still, so the
  eye goes straight to the change.
- **Why it fits:** /board and STAGE. In a live demo, judges need to see **where** the booking
  landed the instant it lands (CI).
- **Adapt:** No flip skeuomorphism (cliché). Use a 600 ms outline pulse plus a tiny
  "just now · DRV013" caption that fades after about 8 s. Under `prefers-reduced-motion`, keep the
  caption and drop the pulse.
- **Effort:** S once B2 exists.

### B4. Rollback with a reason, never silently
- **Source:** Optimistic UI guide: "Rollback without error message → Right: Always show a
  non-blocking toast explaining the failure" [search]
  https://camoa.github.io/dev-guides/js/interaction-craft/optimistic-ui
- **What it is:** If the client showed something as done and the server says no, the UI must say
  why, in place.
- **Why it fits:** Our design is the opposite of optimistic. **The UI must never show a booking
  before the server confirms it**, and that difference is our story (CI, DD). The useful half of
  the pattern is "a rejection always carries a reason".
- **Adapt:** No optimistic slot changes anywhere. On the losing phone, the bot's reply already
  carries the reason. On the board, the loser gets a short-lived **"claim refused · slot taken by
  SHP1006 at commit"** line under the slot, sourced from the trace's commit check (needs read-only
  field, see C3).
- **Effort:** S (copy plus styling); depends on C3 for the board line.

### B5. Spotlight / follow mode for the presenter
- **Source:** Figma Spotlight: the presenter's view is followed by others, the followed canvas gets
  a border in the presenter's colour, and a banner says whom you are following [read]
  https://help.figma.com/hc/en-us/articles/360040322673
- **What it is:** A visible "you are watching X" frame around a shared view.
- **Why it fits:** STAGE. When the presenter types on phone A, that phone's frame and its slot on
  the board share one accent colour. The audience always knows which driver is "speaking".
- **Adapt:** Give each stage phone a colour token (A = one hue, B = another), use it for the phone
  bezel, that driver's tags on the board, and their trace rows. Add a pattern or initials, not only
  colour.
- **Effort:** S.

---

## C. AI agent transparency: who decided what

This section matters most. Our message is **"code decides capacity; the LLM only reads and writes
words."** Every current agent UI shows *what the agent did*. Almost none shows *which parts were
not the agent's decision at all*. That gap is our differentiator.

### C1. Stream of Thought as explicit step states
- **Source:** Shape of AI, *Stream of Thought*: "Separate plan, execution, and evidence"; "Make
  steps into states (queued, running, waiting for approval, error, retried, completed)"; examples
  include Perplexity, V0 and Lovable [read] https://www.shapeof.ai/patterns/stream-of-thought ·
  governors index [read] https://shapeof.ai/pattern-types/governors
- **What it is:** A bounded, collapsible panel listing each step from input to answer, each with a
  state.
- **Why it fits:** /chat (ops view) and STAGE. Our turn has exactly five fixed steps: **driver text
  → facts extracted → tool picked → feasibility and re-check at commit → reply worded**. A fixed
  pipeline is easier to read than a free-form agent trace, which works in our favour (DD).
- **Adapt:** Show the five steps as a fixed vertical rail under each bot reply on the ops/stage
  view, collapsed by default to a one-line summary (`facts ✓ · tool: hold_slot · check: PASS at
  commit`). The driver's own phone never shows it.
- **Effort:** M (UI); needs the read-only `{facts, tool, check}` per turn from brief §3.

### C2. Two-lane trace: "LLM" lane vs "Code" lane  *(our own synthesis)*
- **Sources:** Langfuse responsive timeline: colour indicates observation type, so you can tell
  generations from other spans at a glance (28 Aug 2026) [read]
  https://langfuse.com/changelog/2026-08-28-responsive-timeline · linearizability diagrams that put
  each process on its own horizontal axis [read]
  https://mwhittaker.github.io/blog/visualizing_linearizability
- **What it is:** Observability tools tell span types apart (LLM generation vs tool vs custom code)
  by colour. We push this further: two **physical lanes**, one for what the model did and one for
  what deterministic code did.
- **Why it fits:** This is the single most direct visual of our core claim (FR, DD). It turns
  "code decides capacity" from a sentence on a slide into a layout. LLM lane: *extract facts*,
  *pick tool*, *word reply*. Code lane: *look up shipment/ETA*, *feasibility*, *hold*, *re-check
  at commit*, *write booking*. A step in the code lane can't be drawn in the LLM lane, by
  construction.
- **Adapt:** Use a two-row grid under the chat on STAGE. LLM steps get a speech-bubble glyph and a
  soft fill; code steps get a gear/lock glyph and a hard outline, with the check result in mono
  (`PASS slot SLT… free at 10:15:02`). Arrows only go LLM → code → LLM. Label the lanes in words:
  **"Model (words only)"** and **"Code (decides)"**.
- **Effort:** M; needs the same per-turn trace field. Without it, fall back to drawing the lanes
  from `state` transitions alone (degraded but honest).

### C3. Tool-call rows with status icons and status words
- **Sources:** Stream Chat AI components: tool calls as single rows, with a spinner while running,
  check / exclamation / minus for completed / failed / cancelled, and words like "Waiting for
  approval", "Didn't complete", "Declined" [read]
  https://getstream.io/chat/docs/sdk/react/ai-components/reasoning-and-tool-calls/ · "Readable tool
  calls: name, arguments, running status, result; collapse finished calls" [read]
  https://dev.to/khiem_nguyen_cb052493dab2/8-agent-ui-patterns-52d
- **What it is:** The emerging convention for showing tool calls: one row, a name, a status glyph,
  a short outcome.
- **Why it fits:** Judges will recognise the convention instantly (they've seen ChatGPT and
  Claude). We reuse the familiar grammar and add one column that nobody else has: **"decided by:
  code"**.
- **Adapt:** A row reads `hold_slot(SHP1006 → D3 12:00) · PASS · decided by code · 4 ms`. For the
  race loser: `confirm_hold(...) · REFUSED: slot booked by SHP1013 at commit · decided by code`.
  Status words, not only icons.
- **Effort:** S once the trace field exists.

### C4. Chain-of-thought component anatomy (collapsible, step icons, chips)
- **Source:** AI SDK Elements *Chain of Thought*: a collapsible header, steps with icon, label,
  optional description and status (complete / active / pending), and results as badge chips;
  closed by default [read] https://elements.ai-sdk.dev/components/chain-of-thought
- **What it is:** A reference anatomy for a step list. It is a React component, so we **copy the
  anatomy, not the code**.
- **Why it fits:** It gives the design agent a ready component spec for C1/C2 within vanilla HTML:
  `<details>`/`<summary>` gives the collapse for free.
- **Adapt:** Use `<details>` per turn; a `<summary>` one-liner; inside, the step list. Render facts
  as chips (`ETA 11:20`, `reason: traffic`, `lang: hi-Latn`), each tagged LLM. Render DB-looked-up
  facts (`planned_eta`, `dock_type`) as chips tagged DB, so "never trust the driver over the
  backend" is visible too.
- **Effort:** S.

### C5. Provenance chips: "from driver", "from DB", "from code"  *(our own synthesis)*
- **Sources:** Shape of AI *Citations* and *References* (governors category) [read]
  https://shapeof.ai/pattern-types/governors · Microsoft HAX Guideline 11, "Make clear why the
  system did what it did", with local explanations and input-to-output mapping patterns [search]
  https://www.microsoft.com/en-us/haxtoolkit/library/pattern/
- **What it is:** Citations, applied to facts in a reply rather than to web sources. Every number in
  a bot message gets a tiny source marker.
- **Why it fits:** /chat (ops view) and STAGE. In "D3 · 12:00 · reach gate by 11:40", every value
  came from code or the DB, and the wording came from the model. Showing that on hover is decision
  defence at sentence level (DD, CI).
- **Adapt:** The ops view underlines time and dock tokens in the bot reply. Hover or tap shows
  "from: feasibility check (code)". The driver phone shows nothing extra. Only tokens we can match
  to trace fields get underlined; nothing is guessed.
- **Effort:** M (token matching against the trace payload).

### C6. Verification step, matched to risk
- **Source:** Shape of AI *Verification*: "Match friction to risk… irreversible actions need strong
  confirmation, routine tasks light checks" [read] https://www.shapeof.ai/patterns/verification
- **What it is:** The agent pauses for a yes/no before a consequential action.
- **Why it fits:** /chat. Our flow already has it: an option shown → driver picks → **hold** →
  driver says YES → **confirm**. Naming the YES step as the verification gate on the trace shows
  that the conversation design is deliberate (CD).
- **Adapt:** The hold confirmation message becomes a distinct card on the phone (see E4) with a
  big YES / No pair. The trace marks it "waiting for driver" with a hand glyph (Stream's
  convention, C3).
- **Effort:** S.

### C7. "Agent is working" ambient indicator
- **Sources:** Perplexity Comet's Nov 2025 update shows when the assistant is browsing and what it
  does, and per the MIT AI Agent Index, tints the browser while the agent works [search]
  https://aiagentindex.mit.edu/2025/comet · "Thinking state: replace a generic spinner with a calm,
  labeled indicator" [read] https://dev.to/khiem_nguyen_cb052493dab2/8-agent-ui-patterns-52d
- **What it is:** A clear, ambient "the AI is busy now" signal, labelled with what it is doing.
- **Why it fits:** /chat. An LLM round-trip takes a second or two; a typing indicator alone hides
  what is happening. A label like "reading your message…" then "checking docks…" maps onto the
  LLM / code split even on the driver phone, in the driver's language (CD).
- **Adapt:** Two-phase label driven by client timing only, with no fake progress. It is generic
  ("checking"), never a claim about a specific slot.
- **Effort:** S.

---

## D. Showing contention: two claims, one slot, one winner

### D1. Process lanes for a race (the linearizability diagram)
- **Sources:** Visualizing linearizability: one horizontal axis per process, each operation a bar
  from invocation to response, overlapping bars = concurrent [read]
  https://mwhittaker.github.io/blog/visualizing_linearizability · Porcupine's HTML visualiser:
  per-client rows, linearization points, hover shows model state before and after; illegal points
  shown [read] https://pkg.go.dev/github.com/anishathalye/porcupine
- **What it is:** The correctness engineer's picture of a race. Two lanes, overlapping requests,
  one serialization point where the system picked an order.
- **Why it fits:** STAGE, plus the integrity proof. It is the most precise and least gimmicky way
  to show "two claims hit one slot; exactly one won", and it matches how we actually prove it
  (`BEGIN IMMEDIATE`, conditional write, unique index). Strong for CI and DD.
- **Adapt:** A "race replay" strip on STAGE: lane DRV006/SHP1006, lane DRV013/SHP1013, bars from
  message sent to reply received, and a single vertical **commit tick** on the winner where the DB
  accepted the write. The loser's bar ends in a ✕ tick labelled with the refusal reason. Use
  client-side timestamps for bar lengths and server outcome for the ticks; label it "replay of
  this run".
- **Effort:** M (needs the per-turn trace for the commit outcome; timing is client-side).

### D2. "No longer available" done right (re-check at commit, then offer next)
- **Sources:** Calendly community threads: slots shown open, conflict only found after the form,
  "cannot reschedule to an available time slot" [search]
  https://community.calendly.com/how-do-i-40/cannot-reschedule-to-an-available-time-slot-3915 ·
  ticketing FAQs: "The seats you selected may have been purchased by another customer, and the
  seating chart may not have been updated yet" [search]
  https://support.newcastleunited.com/hc/en-gb/articles/20626764039708-The-seats-I-selected-now-say-Unavailable-when-I-try-to-complete-the-transaction-What-does-this-mean
- **What it is:** The usual failure: a stale view, a late conflict, and a dead-end error.
- **Why it fits:** /chat and STAGE. Our loser path is the fixed version: the re-check at commit
  catches it, the reason is specific, and **new options come in the same message**. Putting the
  bad pattern (on a slide) beside ours makes FE and CI concrete.
- **Adapt:** The losing phone's reply card has three parts: the reason line ("12:00 at D3 was just
  taken"), the fresh numbered options, and the "reach gate by" for each. On the board, the slot
  shows the winner, and the loser's B4 caption fades.
- **Effort:** S (styling of an existing reply).

### D3. Seat-map states: available / held by someone / sold
- **Sources:** Booking-system write-ups: a selected seat is locked for a short window; others see
  "This seat is currently held by someone else" [search]
  https://miracuves.com/blog/prevent-seat-booking-clashes-in-ticketing-apps/ · a seat map "is a
  presentation of inventory information… may already be changing while it is displayed" [search]
  (same source)
- **What it is:** Three-way inventory encoding understood by every Indian moviegoer (BookMyShow-
  style seat maps): free, someone's hold, taken.
- **Why it fits:** /board. It is the closest everyday analogy for FREE / HELD / BOOKED, so the
  mentors' mental model arrives pre-loaded (FR). The "map is a snapshot" caveat argues for a
  freshness stamp (D5).
- **Adapt:** FREE = empty outline; HELD = hatched fill plus a TTL ring (F2); BOOKED = solid fill
  with the shipment ID. Shape and texture first, colour second.
- **Effort:** S.

### D4. Queue honesty: say why, show position, show last-updated
- **Sources:** NN/g virtual queues: explain why the queue exists, show position and an estimate,
  refresh automatically and tell users they needn't reload, add a **last-updated timestamp**
  (Jul 2023) [read] https://www.nngroup.com/articles/virtual-queue-best-practices/ · Queue-it:
  position, ETA, progress and last-updated are configurable; "transparent communication" makes
  waits feel shorter (updated Nov 2025) [read]
  https://queue-it.com/blog/custom-waiting-room-experience/
- **What it is:** Rules for making a contended resource feel fair: reasons plus fresh status.
- **Why it fits:** /chat and /board. The escalation path ("a coordinator will call you") is a queue.
  The board is a polled snapshot. Both need "why" plus "how fresh" (FE).
- **Adapt:** The board header shows `updated 10:15:04 · auto-refresh 2 s`, and a stale banner
  appears if a poll fails twice. The escalation message on the phone states what happens next and
  who acts. We have no ETA for the human, so we show no queue position (don't invent one).
- **Effort:** S.

### D5. Integrity proof as a verdict card, not a vanity counter
- **Sources:** Jepsen: tests "construct a concurrent history of their results" checked "against a
  model" [read] https://jepsen.io/analyses · Porcupine: show the history and the verdict
  [read] (as D1)
- **What it is:** Correctness tooling ends with a verdict (`valid? true`) over a stated history,
  not with a big glowing number.
- **Why it fits:** /board footer and STAGE. `integrity.json` (335 races, 0 conflicts) is our
  strongest claim. Presented like a test report ("335 concurrent races · 0 double-bookings ·
  checked by unique index + re-check at commit · test run <date>"), it reads as evidence (CI, DD).
  Presented as a pulsing KPI tile, it reads as marketing.
- **Adapt:** A small, monospaced, bordered card labelled **"Test run, not live"**, with the date
  from the file and the command that produced it (`make integrity`). No animation, no counting-up.
- **Effort:** S (needs `integrity.json` exposed read-only or inlined at build time).

---

## E. Chat-first, low-literacy, multilingual

### E1. Max three big reply buttons, short labels
- **Source:** WhatsApp reply buttons: up to **3** buttons, titles max **20 characters**, unique
  labels [read]
  https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/interactive-reply-buttons-messages
- **What it is:** The interaction limits our drivers already live with on WhatsApp.
- **Why it fits:** /chat. If our phone mock offers exactly what a WhatsApp Business message can
  offer, it stays honest about what the production channel can do (FR), and it forces short labels
  (CD).
- **Adapt:** Contextual buttons from `state`: OPTIONS_SHOWN → `1` `2` `3`; HELD → `YES` `No`;
  otherwise hide the bar. Make the buttons full-width, at least 48 px tall, with the option's time
  printed **on** the button (`1 · 12:00 D3`) when known. Typing still works.
- **Effort:** S.

### E2. Flat numbered list beats menus
- **Sources:** Microsoft Research: non-literate users in Bangalore did better with a multi-page
  **list** than with a hierarchical menu, faster and more accurate [read]
  https://microsoft.com/en-us/research/?p=164808 · Medhi et al. (ToCHI): "textual interfaces are
  unusable by first-time low-literacy users" [search]
  https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/ToCHI2711_Medhi.pdf ·
  SARAL guidelines for low-literate smartphone UIs (CSCW 2021) [search]
  https://shivani-kapania.github.io/assets/cscw2021paper.pdf
- **What it is:** Evidence that flat, numbered, visible choices beat nested navigation for our
  driver population.
- **Why it fits:** /chat. It justifies "numbered options, one level deep, digits for times" with
  research rather than taste (CD, DD).
- **Adapt:** Options render as a numbered card list inside the bot bubble: big numeral, time in
  large digits, dock code, "reach gate by", with words kept minimal. Never more than 3 options.
- **Effort:** S.

### E3. Mirror the driver's language (code-mix nudge)
- **Source:** Microsoft Research, CSCW 2020 (N=91): multilingual users strongly prefer bots that
  code-mix; a **nudge** policy (code-mix only after the user does) was acceptable to everyone
  [read]
  https://www.microsoft.com/en-us/research/publication/do-multilingual-users-prefer-chat-bots-that-code-mix-lets-nudge-and-find-out/
- **What it is:** Follow the user's language rather than imposing one.
- **Why it fits:** /chat. `thread_state.language` already exists. Showing a small `हिं / Hinglish
  / EN` chip in the ops view proves we detect and mirror language rather than guess (CD).
- **Adapt:** No language toggle on the driver phone (it would imply a feature we don't need). The
  ops/stage view shows the detected language chip per turn. Times and dock codes stay in Latin
  digits in every language.
- **Effort:** S (needs `language` exposed read-only).

### E4. Boarding-pass card for the confirmed booking
- **Sources:** Apple Wallet boarding pass: **primary fields** carry the most important info,
  secondary/auxiliary fields carry the rest, and the header stays visible when collapsed [search]
  https://developer.apple.com/design/human-interface-guidelines/wallet · Flighty: borrow airport
  conventions, "one line per flight" [read] https://developer.apple.com/news/?id=970ncww4
- **What it is:** A fixed card layout where two or three values are huge and everything else is
  small.
- **Why it fits:** /chat. Brief §1 says "the dock and reach-the-gate-by always visible". A
  confirmation card with **DOCK D3** and **GATE BY 11:40** as primary fields, and slot time,
  shipment and APT ID as secondary, answers that directly (CD). A pinned mini version of it under
  the chat header keeps it visible while scrolling.
- **Adapt:** Draw it with CSS: a notched ticket edge and huge digits. Generic, no airline or Apple
  styling. It only appears at CONFIRMED; at HELD, a dashed "not yet booked" variant with the TTL
  ring (F2) appears, so a hold never looks like a booking.
- **Effort:** S–M.

### E5. Devanagari-safe type stack and line height
- **Sources:** UX4G (Government of India design system): Noto Sans as base for Hindi and English,
  16 px body, 12 px floor, **line-height 1.8 for Devanagari** [read]
  https://www.ux4g.gov.in/foundations/typography · Google Design on Mukta: Latin and Devanagari
  designed together on "a common visual grammar"; heavy Devanagari weights can blur [read]
  https://www.design.google/library/new-wave-indian-type-design
- **What it is:** Script-aware typography settings.
- **Why it fits:** /chat. Hindi in a Latin-tuned line height clips matras and looks broken on a
  phone, which is a credibility hit in a 10-second judge glance (CD).
- **Adapt:** Use `font-family: "Mukta", "Noto Sans Devanagari", "Noto Sans", system-ui`
  (Google Fonts). Use `:lang(hi)` or a `.deva` class with line-height 1.8; Latin bubbles stay at
  1.45. Avoid weights above 600 for Devanagari body. Use tabular figures for all times.
- **Effort:** S.

### E6. Voice-first research, but no voice notes (constraint)
- **Sources:** Jugalbandi (Microsoft + AI4Bharat) WhatsApp bot takes text or audio, aimed at rural
  users less comfortable reading [search]
  https://news.microsoft.com/en-in/features/with-help-from-next-generation-ai-indian-villagers-gain-easier-access-to-government-services/ ·
  FarmChat study with 34 farmers near Ranchi [search]
  https://ubicomplab.cs.washington.edu/pdfs/farmchat.pdf
- **What it is:** The Indian state of the art for low-literacy bots is voice.
- **Why it fits:** It is a decision-defence point, not a UI to build. Voice notes are roadmap (I3,
  brief §4). The UI must **not** show a mic button. We can say on a slide: "voice is the right next
  step; we didn't fake it" (FR, DD).
- **Adapt:** Leave out the mic icon. Compensate with E1/E2 (taps over typing) and icons next to the
  key fields (dock, clock, gate).
- **Effort:** none (an omission).

---

## F. Motion for state changes, and current visual trends

### F1. View Transitions for slot state changes
- **Source:** MDN `document.startViewTransition()`: **Baseline 2025**, working across latest
  browsers since Oct 2025; snapshot old DOM, run update, animate between [read]
  https://developer.mozilla.org/en-US/docs/Web/API/Document/startViewTransition
- **What it is:** A native browser API that animates between two DOM states with no library.
- **Why it fits:** /board and /chat. FREE → HELD → BOOKED becomes a crossfade or morph on just
  that slot (give it a `view-transition-name` from `slot_id`), with no animation library (CI made
  visible; stack constraint respected).
- **Adapt:** Feature-detect; without support, swap instantly. Only changed slots get a
  transition name, so 150 slots don't all animate. Use 200–300 ms, ease-out.
- **Effort:** S–M.

### F2. TTL countdown ring on held slots
- **Sources:** Chrome progress ring guide: `conic-gradient` plus an `@property`-registered number
  for smooth fill, `aria-label`, reduced-motion default of 0 s, forced-colours fallback [read]
  https://developer.chrome.com/docs/modern-web-guidance/guides/ui-components/progress-ring ·
  ticketing hold timers: the end time must come from the server, refresh doesn't reset it [search]
  https://dev.to/roni_das_b1b76c5ee6583027/how-ticketmaster-sells-seats-without-double-selling-them-l07
- **What it is:** A ring that drains as a hold's time-to-live runs out.
- **Why it fits:** /board, /chat (HELD card) and STAGE. It makes "a hold is not a booking"
  physical: held things are visibly temporary (CI).
- **Adapt:** Ring = (`expires_at` − server `now`) / hold length. Show the digits beside it
  (`4:12`). **needs read-only field:** `holds.expires_at` per HELD slot in `/api/board` (and in the
  chat response at HELD). At zero, don't flip the slot client-side; wait for the next poll to say
  EXPIRED/FREE (code decides, even about expiry). **See the clock caveat in "What's wrong or
  missing in the brief".**
- **Effort:** S (CSS) + S (field).

### F3. Expiry and release as a distinct, quiet transition
- **Sources:** Smashing on accessible UI animation: "reduced motion is not the same as no motion";
  adapt essential feedback, remove non-essential [read]
  https://smashingmagazine.com/2023/11/creating-accessible-ui-animations ·
  live-region guidance: `role="status"` + `aria-live="polite"` for state announcements [search]
  https://web.dev/learn/accessibility/motion
- **What it is:** Different motion for different lifecycle exits, plus a screen-reader
  announcement.
- **Why it fits:** /board. held → confirmed should feel like "locking in" (a solid fill sweeping in,
  a tiny lock glyph). held → expired/released should feel like "evaporating" (the hatch fades to an
  outline). Distinct motion per transition teaches the lifecycle without a legend (CI). It needs a
  `role="status"` line ("D3 12:00 booked by SHP1006").
- **Adapt:** Three motion tokens: `--m-commit` 320 ms, `--m-release` 480 ms fade, `--m-flash`
  600 ms. All collapse to instant colour changes under reduced motion, keeping the status text.
- **Effort:** S.

### F4. Physics-flavoured easing tokens, sparingly
- **Source:** Material 3 Expressive (May 2025) introduced a spring-based, token-driven motion
  system with separate **spatial** and **effects** tokens [search]
  https://www.androidauthority.com/google-material-3-expressive-features-changes-availability-supported-devices-3556392/
- **What it is:** Motion defined as named tokens (spatial for movement, effects for colour and
  opacity).
- **Why it fits:** design-system.md needs motion tokens; the spatial/effects split is a good,
  current naming scheme. We don't need springs.
- **Adapt:** Two token families in `tokens.css`: `--ease-spatial: cubic-bezier(.2,.8,.2,1)` and
  `--ease-effect: linear`, plus the durations from F3. No bounce on anything that means "booked";
  bounce reads as playful, and a booking is a commitment.
- **Effort:** S.

### F5. Data-dense utilitarian look (the trend worth joining)
- **Sources:** daisyUI trend note: compact 4/8 px grid, small radii (2–4 px), tabular numerals,
  cool neutrals, saturated colour only for state; suited to "operations software… trading,
  logistics" [read] https://trends.daisyui.com/trend/data-dense-utilitarian-ui/ · 2026 roundups:
  away from card-heavy layouts, toward density and mono numbers [search]
  https://dev.to/thekitbase/saas-dashboard-design-trends-in-2026-with-examples-121m
- **What it is:** The control-room / terminal lineage that's back in fashion and suits ops tools.
- **Why it fits:** /board. It signals "built for a coordinator who stares at this all day", not
  "AI startup demo" (FR).
- **Adapt:** IBM Plex Sans + Plex Mono (or Inter Tight + JetBrains Mono) from Google Fonts. Mono
  for IDs and times. 2–4 px radii. A neutral background with state colour as the only colour.
- **Effort:** S.

### F6. Departure-board legibility (borrowed convention, not skeuomorphism)
- **Source:** Flighty, Apple Design Award winner: "Those airport boards have one line per flight…
  they've had 50 years of figuring out what's important"; "boringly obvious" [read]
  https://developer.apple.com/news/?id=970ncww4
- **What it is:** Use the conventions of transport information displays (fixed columns, one line
  per vehicle, status words in caps) without imitating their look.
- **Why it fits:** /board side panel and STAGE. An "arrivals" list (shipment, ETA, dock, status
  word: ON TIME / LATE / REBOOKED / ESCALATED) beside the lanes is instantly readable on a
  projector (FR).
- **Adapt:** Status words in caps with a glyph each; times in large tabular mono. Only use statuses
  the data actually supports (`delivery_status`, `state`).
- **Effort:** S–M.

---

## G. Demo stage and projector layout

### G1. Split stage: two phones + board + trace rail
- **Sources:** Shape of AI notes V0's layout: logic inline, remaining steps in a left drawer while
  the main canvas builds [read] https://www.shapeof.ai/patterns/stream-of-thought · "Artifact panel"
  beside the chat [read] https://dev.to/khiem_nguyen_cb052493dab2/8-agent-ui-patterns-52d
- **What it is:** Process on one side, the thing being changed on the other, both live.
- **Why it fits:** STAGE. Left: phone A (DRV006) and phone B (DRV013). Centre/right: the board
  zoomed to Jaipur 11:00–14:00. Bottom: the two-lane trace (C2) and the race strip (D1). One
  glance shows words in, code decides, board changes (all five rubric measures).
- **Adapt:** `stage.html` hosts the real `/chat` and `/board` in `<iframe>`s (same origin, so they
  share the session), with `?embed=1` to hide their own chrome, and `postMessage` for the
  cross-highlight. It's built from the same three surfaces, as the brief requires.
- **Effort:** M.

### G2. Generic phone frame, drawn in CSS
- **Source:** devices.css (MIT): pure-CSS device frames, but they are **specific branded models**
  (iPhone, Pixel, Galaxy) and the original isn't responsive [search]
  https://github.com/Rattone/devices.css
- **What it is:** A CSS phone bezel.
- **Why it fits:** STAGE. Phones make the driver experience tangible next to the board.
- **Adapt:** Don't use the library: its frames copy real product shapes (brief §6: no brand assets).
  Draw a **generic** rounded rectangle with a status bar showing the demo clock (`10:15`) and the
  driver ID. Use the 360 px inner width so the stage proves the 360 px constraint.
- **Effort:** S.

### G3. Projector-safe contrast and size
- **Sources:** Salesforce UX on presenting: WCAG AA ratios, test in greyscale and colour-blind
  emulation [search] https://medium.com/salesforce-ux/b85ef628b04 · Vanderbilt "Edge for Scholars":
  optimising colours for projection [search]
  https://edgeforscholars.vumc.org/optimizing-colors-for-projected-presentations · university AV
  guidance: red and yellow text is hard to read when projected; 18–20 pt minimum [search]
  https://ask.ifas.ufl.edu/publication/WC104
- **What it is:** Projectors wash out pale tints and low-contrast pairs.
- **Why it fits:** STAGE and /board at 1280 px. Our current FREE (#e8f5ee) and PAST (#f4f5f7)
  fills will **vanish** on a projector, so FREE and PAST become indistinguishable. That breaks the
  CI story on screen.
- **Adapt:** A stage theme that bumps fills to mid-tones, uses outlines and hatches rather than
  tints, sets an 18 px minimum for anything the audience must read, and doesn't use yellow alone
  for HELD (hatch + ring + label). Test it greyscale.
- **Effort:** S.

### G4. Colour-vision-safe state palette with a non-colour channel
- **Sources:** Bloomberg Terminal: about 20,000 users with colour vision deficiency; alternate
  schemes for deuteranopia and protanomaly [search]
  https://www.techatbloomberg.com/blog/designing-the-terminal-for-color-accessibility/ ·
  https://www.bloomberg.com/ux/accessibility/ (the blog post returned 403 to my fetch)
- **What it is:** Status colours chosen to survive colour blindness, backed by shape/pattern.
- **Why it fits:** /board, all themes. Brief §4 requires non-colour encoding. A red/green
  FREE/BOOKED scheme fails for about 1 in 12 men, possibly including a judge.
- **Adapt:** Encode each state with fill style (empty / hatched / solid), glyph (○ ◔ ● ⊘ ⚠), a text
  label at ≥ 60 px width, and colour last. Check the palette in a deuteranopia simulator.
- **Effort:** S.

---

## H. Escalation and hand-off

### H1. Hand-off as an incident card with a timeline
- **Sources:** openstatus incident timeline (Oct 2026): "cards for human-authored events… single
  lines for system events", "hierarchy over decoration" [read]
  https://www.openstatus.dev/blog/four-iterations-of-an-incident-timeline · Atlassian: an incident
  timeline is "a complete real-time record" [search]
  https://www.atlassian.com/incident-management/postmortem/timelines
- **What it is:** A structured incident record where the important human-facing facts are cards and
  system events recede.
- **Why it fits:** /board side panel. Our `handoffs` rows (reason_code, urgency, delivery_status,
  created_at, full `record_json`) are exactly an incident record. A complete-looking card says "a
  human gets everything they need", which is FE in one picture.
- **Adapt:** Collapsed card: urgency badge (URGENT gets a heavy left border plus the word, not only
  red), shipment ID, reason in plain words, time. Expanded (`<details>`): the record fields as a
  definition list, and the conversation turns as single muted lines. **needs read-only field:**
  `record_json` (or a curated subset) in `/api/board` handoffs or a `/api/handoff/{id}`.
- **Effort:** M.

### H2. "What happens next" line on every escalation
- **Source:** NN/g queues: explain what happens next and how users will be notified [read]
  https://www.nngroup.com/articles/virtual-queue-best-practices/
- **What it is:** The waiting party always knows the next step and who owns it.
- **Why it fits:** /chat. When the bot escalates, the driver's last message must say what happens
  next. In the ops view, the hand-off card says who should act (FE, CD).
- **Adapt:** The escalation bubble gets a distinct style (a coordinator icon, a "handed to SetuHaul
  coordinator" header) and the thread state chip turns to ESCALATED. We show **no** promised
  callback time unless the record has one.
- **Effort:** S.

---

## Anti-patterns (what to avoid)

**Features we must not imply (brief §4):**
- **No map, no truck pin, no "live location", no route line.** We have no GPS. Even a decorative
  India map with a dot suggests tracking.
- **No check-in pop-up, geofence banner or "arrived at gate" button** (I1 is roadmap).
- **No microphone button, voice-note bubble or waveform** (I3 is roadmap), even though voice is the
  right next step for this audience (see E6).
- **No "AI confidence 94%" meters, sentiment gauges or "AI recommends" badges on slots.** The LLM
  doesn't pick slots, so nothing on the board may look AI-chosen.
- **No ETA prediction graphics** (delay probability, "predicted arrival" curves). ETA comes from
  the driver's text, checked against facts; we don't forecast it.
- **No queue position or callback ETA for escalations** we can't back with data.

**Lifecycle lies to avoid:**
- Showing an option as if it were held (a filled or coloured slot when the driver was only *shown*
  it). An offered slot is an outline with "not held" in words, or nothing.
- Optimistic booking: never paint BOOKED before the server's reply. Our story is the opposite of
  optimistic UI.
- Client-side expiry: never flip a held slot to free when a local timer hits zero; wait for the
  server.
- Fake live counters: the integrity number must not count up, pulse or tick. It's a test result.

**Craft anti-patterns:**
- Rebuilding the whole board DOM on every poll (today's code): it flickers and kills transitions.
- Colour-only state (today's legend), pale tints that vanish on a projector, yellow-only HELD.
- A generic spinner instead of a labelled working state.
- Hierarchical menus in chat ("press 4 for more options"), more than three choices, times written in
  words.
- Latin line-heights on Devanagari, and bold Devanagari at small sizes.
- Device frames copied from branded phones; WhatsApp's exact green, wallpaper or tick marks. Look
  "chat-like", not "WhatsApp clone" (brand assets, brief §6).
- Animations that loop forever on the board (projector distraction, reduced-motion violation).

## What everyone else's demo looks like

From the 2026 evidence and the usual AI-ops demo:
- **A dark navy or near-black canvas with a blue-to-purple gradient**, the default AI aesthetic.
  Superdesign's prompt data (Jan–Jun 2026) shows dark-mode requests rising from 26.8% to 38.1%,
  gradients as the most requested device, and "a blue gradient on a dark background" as the
  resulting look [read] https://www.superdesign.dev/blog/ai-design-prompts-2026
- **Glassmorphism cards floating on blurred blobs**, rising in AI prompts (5.6% → 8.2%) [read]
  (same source); called out as an "AI-looking" tell [search]
  https://medium.com/@Rythmuxdesigner/why-your-ai-generated-ui-looks-like-everyone-elses-and-how-to-break-the-pattern-7a3bf6b070be
- **A KPI tile row** (four big numbers with green ▲ deltas) over a **donut chart in the top-right**
  and a line chart, "clean card layouts and a donut chart" [read]
  https://builtin.com/articles/ai-design-slop-era
- **A chat panel with a sparkle ✦ icon**, a gradient "Ask AI" button and a blinking cursor, where
  the AI is implied to run everything.
- **A map with animated truck dots** (for logistics), and an "AI insights" card with vague
  sentences ("Dock utilisation is trending up!").
- Inter everywhere, 16 px radius on everything, soft shadows, emoji status icons.
- **The crucial tell:** nothing shows *where the AI stops*. Everything glows equally, so the judge
  can't see which part is deterministic. That's the gap we fill.

**Steer away by:** a light-first neutral canvas (dark as a proper theme, not the hero), small radii,
mono numbers, state colour as the only colour, a timeline instead of KPI tiles, no sparkle icon, and
a visible LLM/code boundary.

---

## Shortlist: the 10 patterns I'd bet on (ranked)

1. **C2 Two-lane trace (Model: words only / Code: decides)**: it turns our thesis into a layout, and
   no other candidate will have it.
2. **D1 Race replay strip (process lanes + commit tick)**: shows "two claims, one winner, one
   reason" the way correctness engineers actually draw it.
3. **G1 Split demo stage from real iframes**: one screen carries all five rubric measures, and it's
   provably not a fake.
4. **F2 TTL ring on held slots (server `expires_at`)**: makes "a hold is not a booking" physical,
   cheap in pure CSS.
5. **B2 Keyed diff rendering of the board**: the technical prerequisite for every motion and the fix
   for today's flicker.
6. **E4 Boarding-pass confirmation card (DOCK + GATE BY as primary fields)**: answers the driver's
   only two questions in a 2-second glance.
7. **C3 Tool-call rows with a "decided by: code" column**: reuses a grammar judges know, plus the
   one column nobody else has.
8. **D5 Integrity verdict card ("test run, not live")**: presents 335/0 as evidence, not as a
   marketing counter.
9. **A2 + G4 Background bands + non-colour state encoding**: makes FREE vs taken readable on a
   washed-out projector and for colour-blind judges.
10. **H1 Hand-off incident card**: makes escalation look like a complete, actionable record, which
    is the FE measure.

---

## Three candidate visual directions (seeds for the design agent)

### Direction A: "Control Room"
Data-dense utilitarian (F5) meets the departure board (F6). A light, cool-grey canvas, IBM Plex
Sans + Plex Mono, 2 px radii, hairline grid. The board dominates; state is shown by fill texture
and glyph, with one saturated accent per state. The two-lane trace sits as a terminal-like
monospace log under the board, LLM lines in a muted serif-ish italic, code lines in hard mono. It
feels like dispatch software a coordinator would trust at 3 a.m.

### Direction B: "Two Desks" (the boundary as the brand)
The whole UI is literally split in two: a warm, paper-toned, rounded **"Words" desk** (chat,
extraction chips, wording; humanist type like Mukta) and a cold, ruled, square **"Ledger" desk**
(board, checks, commits; mono, gridlines, stamp-like CONFIRMED marks). Every element lives on one
desk or the other, and the hand-offs between desks are drawn as arrows. STAGE puts the phones on
the warm side and the board on the cold side, with the trace as the seam. It is the most direct
visual of "code decides, LLM speaks".

### Direction C: "Gate Pass"
A transport-ticket language. Slots are tickets on a rail: FREE = an empty perforated outline,
HELD = a torn-stub ticket with a draining ring, BOOKED = a stamped pass with the shipment ID. The
driver phone's confirmation is a big boarding-pass card (E4), and the race replay is two tickets
reaching one turnstile, one stamped, one bounced with a reason slip. High-contrast ink on cream,
heavy numerals, Devanagari-friendly type. It's the most memorable on a projector and the most
legible for drivers, but the riskiest to keep from feeling gimmicky, so restraint is essential.

---

## What's wrong or missing in the brief (for the person on shift)

1. **TTL ring vs the frozen demo clock.** Times come from an injected `Clock` and the demo runs at
   10:15 on 4 Aug 2026. If the server clock does not advance during the demo, a hold never counts
   down and an animated ring would be a lie. The brief should say whether the demo clock ticks
   (e.g. an offset clock) or is frozen. If it's frozen, the ring must be a static "expires 10:20"
   label.
2. **`holds.expires_at` is not in `/api/board`.** F2 needs it per HELD slot (and in the `/api/chat`
   response at HELD). Brief §3 lists it as "exposable" but no screen can show the TTL without that
   addition.
3. **The race is invisible at 2 s polling.** Both claims resolve inside one transaction window, so
   the board will only ever show the before and after states. The "both claim, one bounces"
   picture must come from the two `/api/chat` responses (the per-turn trace), not from the board.
   The brief treats the trace as optional; for the race visual it is required. Suggested minimal
   addition to `/api/chat`: `{facts, tool, check:{result, reason_code, slot_id, at}}`.
4. **"Shown to DRV006" has no data path.** `options_json` lives in `thread_state` but isn't
   returned. Without it, the stage can't draw "offered, not held" outlines (B1).
5. **The stage doesn't fit 1280 px as specified.** Two 360 px phones (plus gutters) leave about
   520 px for the board at projector width, which can't show 6 docks × 16 hours legibly. The brief
   should allow the stage board to zoom to a time window (e.g. 11:00–14:00) and to scale phones to
   about 320 px on stage only.
6. **The driver picker needs to look like a demo control.** On /chat today it looks like part of
   the product, which implies drivers choose their identity. It should be styled as a presenter
   panel ("Demo: act as driver…"), with the phone showing only what a driver would see. The brief
   doesn't say so.
7. **Missing UI failure states.** There are no specs for API down, a stale board (poll failures),
   401 mid-demo, or an LLM timeout on /chat. These are FE moments a judge may trigger live, and the
   brief should require each to have a designed state.
8. **Where `integrity.json` comes from.** It's on disk under `eval/results/`, not served. The
   design needs either a read-only endpoint or a build-time inline, with its run date.
9. **Licensing note for the build agent.** FullCalendar's resource timeline is paid (Premium). If
   a later agent reaches for a scheduler library, vis-timeline is the free option, but this
   research recommends neither (A1).
