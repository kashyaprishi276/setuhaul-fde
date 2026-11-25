# Round 3, Track B: customer analytics screens

**Branch:** `research-3-analytics` · **Date:** 2026-11-25 · **Status:** research plus static mockups, nothing in `src/`.
**Mockups:** open [`index.html`](index.html) in a browser (no server, no libraries).
**Every number** comes from [`queries.sql`](queries.sql), run on a fresh seed by [`run_queries.py`](run_queries.py)
(output: [`query-results.txt`](query-results.txt)), or from a recorded file in `eval/results/`.

## 1. Summary

- **Seven screens** for SetuHaul's customers: facility managers, ops heads and leadership. Each one answers one
  question with 4 KPI tiles, at most two charts, and one "decision this drives" line.
- **Build first for Saturday:** **01 Overview** and **06 Integrity and audit**, about 7.5 h for both (§6).
- **Strongest insight in the real data:** at 10:15, three trucks have waited **50, 70 and 115 minutes** inside
  the Jaipur gate with bookings that can no longer be met (SHP1003, SHP1004, SHP1005). Meanwhile **47 of the 56**
  usable Jaipur slots left today are free (utilisation 16%). Waiting is a matching problem, not a capacity
  problem, and matching is the job this service does. SHP1003's 115 minutes is 5 minutes short of the two-hour
  mark where, by one industry rule of thumb, detention charges usually start
  ([Loadsmart](https://blog.loadsmart.com/dock-scheduling-kpis)).
- **No screen implies the model decides.** Wherever a slot, priority or hand-off reason appears, the screen says
  code set it. The conversation screen reports what the model *reads* (98.9% of fields correct) and what code
  *caught* (one reply with an invented time, replaced by a template).

## 2. Research

### 2.1 What dock and yard products show their customers

| Product | What its analytics show (from the page I opened) | Takeaway for us |
|---|---|---|
| Opendock (Loadsmart) | Gate metrics: gate-in to gate-out (practical target under 120 min), dwell = the idle part of a visit, dock turnaround, appointment adherence ([blog.opendock.com/logistics-gate-metrics](https://blog.opendock.com/logistics-gate-metrics)). Dock KPIs: on-time appointment rate, wait time, dock dwell, utilisation, turnaround; detention usually starts after 2 h of waiting ([blog.loadsmart.com/dock-scheduling-kpis](https://blog.loadsmart.com/dock-scheduling-kpis)) | Few, plain-language KPIs. Measure dwell as time *waiting*, not the whole visit |
| C3 Reservations | "Real-time dashboards, operational reports and specialized reports such as vendor report cards", a daily data extract, and a report builder ([c3solutions.com/dock-scheduling/tour](https://www.c3solutions.com/dock-scheduling/tour/)) | Carrier report cards are standard. Ours (screen 07) starts as a one-day conversation starter |
| FourKites Dynamic Yard | Sells outcomes, not charts: "98.6% of detention eliminated" at two Trane sites, detention cut by 52% at Kimberly-Clark; capacity warnings across sites ([fourkites.ai/platform/yard-management](https://www.fourkites.ai/platform/yard-management)) | Leadership wants an outcome headline. Ours is "0 double bookings" plus "trucks stuck now" |
| DataDocks | Five reports: detention summary, appointment adherence by carrier, dock utilisation, carrier scorecard, daily/weekly summary ([datadocks.com efficiency reports](https://datadocks.com/datadocks-features/efficiency-reports)) | Close to our set: Overview ≈ daily summary, 02 ≈ utilisation, 07 ≈ scorecard |
| project44 | Yard and dock content names dwell and detention as the costs that poor coordination causes ([project44.com what-is-yard-and-dock-management](https://www.project44.com/resources/what-is-yard-and-dock-management/)) | Show detention risk (yard minutes), not just bookings |
| Descartes Dock Appointment Scheduling | Compliance audit trail, carrier/supplier chargebacks, a per-change history of who changed each appointment ([descartes.com knowledge center](https://www.descartes.com/resources/knowledge-center/descartes-dock-appointment-scheduling)) | An audit screen is a real product feature, not just a demo device (screen 06) |
| Samsara | "See all key reports in one dashboard", 30+ automated reports, and the emphasis on alerts over browsing reports ([samsara.com reporting and alerts](https://www.samsara.com/products/platform/reporting-and-alerts)) | Lead with what needs attention; keep the rest a click away |
| LogiNext | Delivery performance: on-time vs delayed by branch, failure reasons, compliance, planned vs actual service time ([loginextsolutions.com dashboard](https://www.loginextsolutions.com/delivery-performance-analytics-dashboard)) | Reason breakdowns (screen 03) are expected |
| Locus | "Visibility without action is operational theatre": dashboards cut exception cost only when tied to a trigger, a decision and an execution. Track exception rate, exception ageing, dispatcher touches per exception ([locus.sh](https://locus.sh/blogs/visibility-that-drives-action-dashboards-exception-costs-us-last-mile-2026/)) | Our service *is* the action layer, so every screen ends with the decision it drives |
| GoComet | "Prioritised exceptions" and SLA-mapped alerts; OTIF planning ([gocomet.com order management](https://www.gocomet.com/products/order-management)) | Order exceptions by priority (screen 01's attention list) |
| YardView (general) | Warns that sites define dwell differently ("one site counts dwell from gate arrival, another from dock assignment") ([yardview.com](https://www.yardview.com/post/the-ultimate-supply-chain-kpi-dashboard-for-yard-managers)) | Write the definition beside each metric (every tile names its query) |

Not reached: Blue Yonder's yard page returned 404. The Material data-visualisation pages rendered empty to the
fetcher, so the calm-design rules below come from Few and Carbon.

### 2.2 KPIs dock and transport managers care about, and what our data can back

| KPI | Our data | Where |
|---|---|---|
| Dock utilisation | Yes: usable vs booked slots, outages excluded | 02 |
| On-time / adherence | Yes: effective ETA vs original ETA and `facility_checkins.arrival_state` | 03, 07 |
| Detention risk / dwell (yard wait) | Partly: gate-in to now for trucks not docked; gate to dock for 1 completed visit | 01, 02 |
| Turn time (gate-in to gate-out) | 1 completed visit only (SHP1001, 75 min) | 02 |
| Exception rate and reasons | Yes: `driver_exceptions`, `eta_updates.delay_reason_code` | 03 |
| Cost of a missed slot | **No rupee figure in the data.** We show counts (missed slots, yard minutes). A cost needs a rate from the client; the scheduler's weights (60 per missed slot, decision 8) are our assumption, not money | – |
| First-contact resolution / resolved without a person | Yes, from service threads (`thread_state`) and recorded runs | 01, 04 |
| Turns to resolve, clarifications | Yes: `thread_state.turn_count`, `clarification_count` | 04 |
| Escalation reasons, pickup time | Reasons yes (`handoffs.reason_code`); pickup time needs `taken_at` set by a person | 05 |
| Driver response time | Not yet: needs a timestamp per driver reply to a question; `chat_messages` has it once the service runs | roadmap |

### 2.3 Calm dashboard rules we applied

From Stephen Few, *Information Dashboard Design*
([UXmatters review](https://www.uxmatters.com/mt/archives/2007/04/book-review-information-dashboard-design.php);
[Esri guidance citing Few](https://www.fairfaxcounty.gov/euclid/help/en/dashboards/10.9.1/reference/author-effective-dashboards.htm))
and IBM Carbon ([dashboards](https://carbondesignsystem.com/data-visualization/dashboards/),
[colour palettes](https://carbondesignsystem.com/data-visualization/color-palettes/)):

1. **One screen, one question.** Few: a dashboard is a single-screen display for monitoring at a glance. Each of our
   screens has one question in its header and fits about one laptop screen.
2. **Summaries and exceptions, details on request.** Few: "a dashboard must be able to quickly point out that
   something deserves your attention." The Overview leads with "needs attention now". Sources and SQL sit in a
   collapsed "Where every number comes from".
3. **Most important = top-left and largest.** Carbon: F-pattern, highest contrast for the most important item. The
   hero tile is always top-left.
4. **Remove non-data pixels.** No gridlines, no 3-D, no gradients, no card shadows, only a hairline ring.
5. **Restrained colour.** One accent (blue) for "the thing that matters", grey for context (the emphasis form). Status
   colours appear only as a word with an icon (✓ holds, ! 115 min), never colour alone. Few warns against red/green
   pairs; we never use them as the only signal.
6. **Context beats a bare number.** Each tile has a denominator or a comparison ("13 of 18", "1 of 2, ours 0").
7. **Charts only where they beat a number.** The whole set has 4 real charts: the dock × hour strip, ranked slip bars,
   reason bars and carrier slip bars. Everything else is a number, a meter or a short table.

Dataviz checks: the accent `#2a78d6` (light) and `#3987e5` (dark) against the grey passes the colour validator's CVD
and normal-vision separation checks (ΔE 23.5 and 26.8 light, 21.4 and 22.1 dark). The grey is deliberately low in
chroma (de-emphasis), and every bar has its value printed beside it. Light and dark themes are both specified.

## 3. Screen catalogue

Each screen: who uses it, the question, the metrics (with their query in `queries.sql` and the real result), the
chart, and the decision it drives. "Seed" = the 4 Aug 2026 snapshot at 10:15. "Live" = filled by the service's own
tables once it runs; until then the mockup shows the recorded-run value from `eval/results/` and says so.

### 01 Overview ([01-executive.html](01-executive.html))
- **Who:** ops head, leadership. **Question:** are late trucks getting a safe new slot without extra staff, and is anything stuck now?
- **Metrics:** double bookings **0**; exceptions **9** (+1 duplicate); live trucks late **13 of 18** (avg 40 min);
  settled without a person **9 of 10** usable outcomes; trucks stuck in the yard **3**; rest-of-day utilisation **16%**.
- **Chart:** none needed. An attention list (4 rows), one meter, one thin segmented bar.
- **Decision:** ops desk staffing this shift; whether to switch on Gurugram.

### 02 Docks and capacity ([02-docks.html](02-docks.html))
- **Who:** facility manager, shift manager. **Question:** where is capacity free, lost or tight today?
- **Metrics:** utilisation **16%** (9/56); outage hours **7.75 h** (D5 4.0, D3 3.75; D2 slowed 1.33 h, not blocked, D10);
  bookings on a broken dock **1** (SHP1005, D3 09:00); gate-to-gate **75 min** (1 visit); Gurugram **0/27** booked
  and **SHP1021 due at 14:00 with no appointment**.
- **Chart:** dock × hour strip (booked / free / blocked, shape and fill, hover shows the slot ID and shipment). This is
  the one chart that clearly beats numbers: the D3 and D5 outages and the 13:00–17:00 gap are visible at once.
- **Decision:** crew moves, which outage to fix first, maintenance timing (D5 at 18:00 vs SHP1015 reefer ETA 18:30).

### 03 Delays and reasons ([03-exceptions.html](03-exceptions.html))
- **Who:** ops head, transport planner. **Question:** how late are inbound trucks, and why?
- **Metrics:** late past the 30-min grace **7 of 18**; top reason **Traffic, 5 of 9**; high or critical **5 of 9**;
  vague (LOW confidence) ETAs **2 of 11**.
- **Chart:** ranked slip bars with a dashed 30-min grace line (accent past grace, grey within); reason bars.
- **Decision:** which lanes and carriers to raise; whether to offer later slots earlier.

### 04 Conversations ([04-conversations.html](04-conversations.html))
- **Who:** ops head, service owner. **Question:** do drivers get a usable answer quickly, in their language?
- **Metrics:** usable outcome **10 of 13** threads; median **2** driver messages to an answer, median 0 and max 2
  follow-up questions; fields read correctly **98.9%** (en 100, hi 98.3, Hinglish 98.3); replies stopped by the check
  **1 of 24** turns (invented time 12:50 → template); voice vs text **live**.
- **Chart:** meter list per scenario (shows the L5 gap: 0/2); meter list per language.
- **Decision:** where to improve (L5 re-offer, vague-time flag), language rollout.

### 05 Hand-offs to people ([05-escalations.html](05-escalations.html))
- **Who:** shift manager, coordinator. **Question:** what reaches a person, why, and does it reach someone who can act?
- **Metrics:** complete records **1 of 1**; delivered to a named person **1 of 1**, ops queue 0; pre-service hand-off
  emails failed **1 of 5** (OM004, the same reefer case); minutes to pickup **live**; reasons by code **live**.
- **Chart:** none. A hand-off log and a reasons table (the 8 `EscalationReason` codes).
- **Data finding:** Jaipur has **no night-role contact**. From 18:00 code routes Jaipur hand-offs to the ops queue
  (escalation.py `_route`, U3), while Jaipur stays open until 22:00. Gurugram's night coordinator has no email.
- **Decision:** on-call roster, contact data fixes, which reasons to automate next.

### 06 Integrity and audit ([06-integrity.html](06-integrity.html))
- **Who:** leadership, IT/audit. **Question:** can we trust it never promises one slot twice?
- **Metrics:** slots promised twice **0 in 335 race runs**; invariants **7 of 7**; retries making a second booking **0**
  (25 × 21 requests); previous assistant's bookings breaking a rule **1 of 2** (APT1014A: 21,000 kg on a 20,000 kg
  dock and a 75-min unload into APT1017's slot), ours **0**; duplicates caught (MSG015, EXC009).
- **Chart:** one thin segmented bar per race (winner in accent).
- **Decision:** go-live sign-off; audit evidence pack.

### 07 Carriers and drivers ([07-carriers.html](07-carriers.html))
- **Who:** transport manager, procurement. **Question:** which carriers arrive as planned, which slip?
- **Metrics:** BlueRoute average slip **87 min**; no-shows **1** (Aravali, APT1018); arrivals on time **1 of 5**;
  vague ETAs **2**, both NorthStar.
- **Chart:** ranked slip bars (emphasis on the worst); scorecard table. Labelled "one day only".
- **Decision:** carrier reviews, earlier ETA updates; compliance terms once weeks of data exist.

## 4. Metric → source table

Q = block name in `queries.sql`. Results are copied from `query-results.txt` (seed, clock 10:15).

| Screen | Metric | Source | Real result |
|---|---|---|---|
| 01 | Double bookings | Q `exec.double_bookings` (svc) + `integrity.json total_conflicts` | 0 · 0 of 335 |
| 01 | Exceptions today | Q `exec.exceptions_reported` | 10 rows, 1 DUPLICATE → 9 |
| 01 | Exception status | Q `exec.exception_status` | NEEDS_INFORMATION 4, OPEN 2, WAITING_CONFIRMATION 2, ESCALATED 1 |
| 01 | Live trucks late | Q `exec.inbound_running_late` | 13 of 18, avg 40 min |
| 01 | Stuck in yard | Q `exec.yard_without_usable_booking` | SHP1003 115, SHP1005 70, SHP1004 50 min |
| 01 | Settled without a person | `metrics.json totals`; live Q `exec.handled_by_service` | 9 of 10 usable (13 threads); live 0 rows |
| 02 | Rest-of-day utilisation | Q `dock.rest_of_day_utilisation` (= `metrics.py slot_utilisation`) | 9 / 56 = 0.1607 |
| 02 | Per-dock day | Q `dock.per_dock_day` | D1 4/14, D2 4/14, D3 1 booked + 4 blocked, D4 3/14, D5 2 + 4 blocked, D6 1/9, GGN 0/27 |
| 02 | Dock × hour strip | Q `dock.slot_grid` | 14 booked cells, 8 blocked (D3 09–12, D5 18–21) |
| 02 | Outage hours | Q `dock.outage_hours` | D5 4.0, D3 3.75, D2 1.33 (reduction) |
| 02 | Turn time | Q `dock.turn_time` | SHP1001: 75 gate-to-gate, 20 yard, 42 unload |
| 03 | Late past grace | Q `exc.slip_per_truck` + `facilities.checkin_grace_min` | 7 (SHP1016 90 … SHP1004 35) |
| 03 | Reasons | Q `exc.delay_reason_codes` | TRAFFIC 5, BREAKDOWN 1, LOADING_DELAY 1, ROUTE_ISSUE 1, OTHER 1 |
| 03 | By type | Q `exc.by_type` | DELAY 4 (64), TRAFFIC 2 (60), BREAKDOWN 1 (85), UNKNOWN 1 (45), EARLY_ARRIVAL 1 |
| 03 | Severity | Q `exc.severity` | CRITICAL 1, HIGH 4, MEDIUM 3, LOW 1 |
| 03 | ETA confidence | Q `exc.eta_confidence` | HIGH 9, LOW 2 |
| 04 | Usable outcomes, turns, clarifications | `metrics.json totals / per_scenario`; live Q `conv.turns_and_clarifications` | 10/13; median 2 turns; median 0, max 2 |
| 04 | Extraction accuracy | `multilingual-rescored.json` | 0.9885 (en 1.0, hi 0.9828, hinglish 0.9828) |
| 04 | Reply check | `demo.json totals`; live Q `conv.reply_check` | 1 turn of 24 (2 problems), 1 template fallback |
| 04 | Voice vs text, language | live Q `conv.input_mode`, `conv.language_mix` | live after service runs |
| 04 | Seed thread status | Q `conv.seed_threads_by_status` | OPEN 5, WAITING_FOR_DRIVER 3, WAITING_FOR_WAREHOUSE 2, ESCALATED 1, CLOSED 1 |
| 05 | Complete / delivered | `metrics.json per_scenario.L6.escalations`; live Q `esc.by_reason` | 1/1, ops queue 0 |
| 05 | Minutes to pickup | live Q `esc.time_to_pickup` | live after service runs (needs `taken_at`) |
| 05 | Pre-service hand-offs | Q `esc.seed_ops_messages` | 5 messages: FAILED 1 (OM004), QUEUED 1, SENT 1, DELIVERED 2 |
| 05 | Contact reachability | Q `esc.contact_reachability` | 5 active; GGN night coordinator has no email; JAI has no night role |
| 06 | Race outcomes | `integrity.json races` | 5 races, 335 runs, 0 conflicts (outcomes in §3) |
| 06 | Live invariants | Q `audit.invariants` (= `metrics.py allocation_integrity`) | all 6 = 0 |
| 06 | Claims | Q `audit.claims` | 15 ACTIVE BOOKING, 1 overrun (SHP1009 D4 12:00, D11) |
| 06 | Seed rule breaks | Q `audit.seed_rule_breaks` + `metrics.json previous_assistant_rule_breaks` | APT1013A, APT1014A chat bookings; APT1014A breaks (OVERWEIGHT, NEXT_SLOT_UNAVAILABLE) |
| 06 | Replays, hold outcomes | live Q `audit.idempotent_replays`, `audit.hold_outcomes` | live after service runs |
| 07 | Scorecard | Q `carrier.scorecard` | Aravali 6/2/37/3/0/1 · BlueRoute 5/2/87/2/2/0 · Shakti 5/2/34/2/0/0 · NorthStar 5/1/24/1/0/0 |
| 07 | Arrival state | Q `carrier.arrival_state` | EARLY 2, LATE 2, ON_TIME 1 |
| 07 | Vague ETAs | Q `carrier.eta_honesty` | SHP1013, SHP1017 (NorthStar) |

**A query bug found while doing this:** comparing slip minutes from `julianday()` arithmetic without rounding made
SHP1017's exact 30-minute slip read as 30.0000x and count as "late past grace". `carrier.scorecard` rounds first. The
same trap applies to any future `src/` analytics code comparing minutes.

## 5. Priority: what to build first

| Rank | Screen | Why | Backend already there |
|---|---|---|---|
| **1** | **06 Integrity and audit** | The brief's core promise and the strongest rubric item. All numbers already exist | `GET /api/integrity` serves integrity.json; `metrics.allocation_integrity()` gives the live 6 |
| **2** | **01 Overview** | The one screen leadership looks at. It tells the story: "3 stuck, 47 slots free, 0 double bookings" | `metrics.report()` gives utilisation, yard waiting, conversations, escalations; 3 small new queries |
| 3 | 02 Docks | Strongest single chart; facility managers' daily screen | `/api/board` already has the slot grid |
| 4 | 05 Hand-offs | Shows rule 6 (complete hand-off record) | `handoffs` table; `metrics.escalation_quality()` |
| 5 | 04 Conversations | Good for the service owner, mostly recorded-run numbers today | eval/results files |
| 6 | 03 Delays | Needs only seed SQL | – |
| 7 | 07 Carriers | One day of data is thin; label it so | – |

**Demo-safe minimum (Saturday):** screens 06 and 01 as two extra tabs on the existing app, reading the working DB
plus `integrity.json`, refreshed on page load (no polling). After **Reset demo** the live tiles show seed values. After
the two-tab race they move: `exec.double_bookings` stays 0, utilisation goes up by one slot, and
`exec.handled_by_service` counts the new threads. That shows the dashboard is live, not painted.

## 6. Effort (hours)

| Item | Hours |
|---|---|
| `src/setuhaul/analytics.py`: SQL from `queries.sql` as named constants, one function per screen returning a dict | 1.5 |
| `GET /api/analytics/{screen}` (read-only, passcode-protected like the other pages) | 0.5 |
| Tests: each screen's JSON on the seed equals the numbers in `query-results.txt`; row counts in all tables unchanged after calls (as in `test_web_feasibility.py`); the 10:15 clock comes from `Clock` | 1.5 |
| Static page for 06 (port mockup, fill from JSON) | 1.5 |
| Static page for 01 | 2.0 |
| Review, lint, deploy check | 0.5 |
| **Saturday scope: 06 + 01** | **7.5** |
| Screens 02 + 05 | 4.5 |
| Screens 03, 04, 07 | 5.5 |
| Date-range filter and multi-day history (needs more than one day of data) | 4.0 |
| **All seven screens** | **about 21.5** |

Scope is frozen until 28 Nov (STATUS.md), so this is a proposal for Aakash and Rishi to decide on.

## 7. Suggested backend shape (no `src/` code written)

- **One module, `setuhaul/analytics.py`.** All analytics SQL lives there as named, read-only `SELECT` strings
  (ported from `queries.sql`). Reuse `evaluation/metrics.py` (`allocation_integrity`, `slot_utilisation`,
  `yard_waiting`, `conversations`, `escalation_quality`) instead of copying it. Each screen is one function,
  `overview(conn, now, settings) -> dict`, with time from the injected `Clock`, never `datetime.now()`.
- **One endpoint, `GET /api/analytics/{screen}`**, `screen` in `{overview, docks, delays, conversations, handoffs,
  integrity, carriers}`, optional `facility_id`. It opens the working DB, calls the function, closes it. No writes, so
  no `BEGIN IMMEDIATE`; nothing on these screens can change a slot.
- **Response shape:** `{"as_of": "...", "facility_id": "...", "metrics": {"<name>": {"value": ..., "denominator":
  ..., "source": "analytics.<query name>"}}, "series": {...}}`. The `source` string goes into each tile's footnote, so
  the UI cannot show a number without naming where it came from (hard rule).
- **Recorded-run numbers** (integrity.json, multilingual-rescored.json, demo.json) are read by the existing
  `web/views.py` helpers and returned under `"recorded": {...}` with the file name, so the UI can label them.
- **Static pages** reuse `analytics.css`/`analytics.js` from these mockups (or Track A's calm tokens if those are
  chosen), and fill the tiles with `fetch`.

## 8. Files

| File | What it is |
|---|---|
| `index.html` | Screen catalogue, build-first marks, the headline insight |
| `01-executive.html` … `07-carriers.html` | One static mockup per screen, light and dark |
| `analytics.css`, `analytics.js` | Shared calm style; nav, theme toggle, hover tooltips |
| `queries.sql` | Every metric's SQL, one named block each |
| `run_queries.py` | Builds `var/r3.sqlite` (seed) and `var/r3-svc.sqlite` (seed + migrations) and runs every block |
| `query-results.txt` | The real output those mockups were filled from |
