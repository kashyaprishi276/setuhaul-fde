# Round 3 build: calm UI, two analytics screens, three standout features

**Approved by Aakash, 2026-11-25** (from the round 3 research: `docs/specs/round3-research-spec.md`,
branches `research-3-ui`, `research-3-analytics`, `research-3-features`). Code freeze **Sat 28 Nov 15:00**.
Decisions D19–D22 in `docs/decision-register.md`. The orchestrator (Claude) reviews and merges every branch.

## Rules for every work package (WP)
- CLAUDE.md rules hold, rule 1 above all: **code decides capacity, the LLM never does.** None of these WPs
  adds an LLM call. No paid API calls at all; tests use FakeLLM.
- **Tests first** for every rule. Cite seed IDs (SHP1006, SHP1013, SLOT-JAI-019, APT1006 …).
- Every new endpoint is **read-only** except the lab race, which writes **only to a throwaway copy** of the
  database in a temp directory, never to the demo DB. Prove each with a row-count test (holds, slot_claims,
  appointments, idempotency, chat_messages, thread_state, handoffs unchanged after N calls).
- Time only from the injected clock; config only from `Settings.from_env()` (new settings get a default
  and an `.env.example` line); log via `setuhaul.log.get_logger`; no `print` in `src/`.
- Frozen: `src/setuhaul/contracts.py`, `migrations/001_capacity.sql`, `data/*`. Don't edit STATUS.md or the
  decision register (the orchestrator does); put your evidence (test names, screenshots) in your final report.
- New routes go in **your own module** with one `register_<name>(app, ...)` function, called by **one line** in
  `create_app` in `web/app.py`. Follow the existing patterns in `app.py` for connections, clock and settings.
  The passcode gate already covers every new path; keep `OPEN_PATHS` unchanged.
- New pages are static HTML in `src/setuhaul/web/static/`, served like `/board` (`_page`). They link
  `/static/calm.css` (the round 3 design system, already on `main`) and use only its tokens and components.
  Vanilla JS, pinned CDN libs only, no build step. Every page works at 360 px and 1920×1080, light and dark.
- Verify in headless Chrome against a local FakeLLM server; save screenshots to `docs/ui/build-screens/round3/<wp>/`.
- `make test` and `make lint` green before every push. Commit on your branch, push, **never merge to main**.
  End commit messages with a blank line then `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Commit a working checkpoint early (the demo-safe minimum), then extend.

## Shared URL contract (so the four branches fit together)
| Page | APIs | Owner |
|---|---|---|
| `/board`, `/stage`, `/chat` (restyled) | existing | WP1 |
| `/analytics` (tabs: Overview, Integrity) | `GET /api/analytics/overview`, `GET /api/analytics/integrity` | WP2 |
| `/lab` ("Break it yourself") | `POST /api/lab/race`, `GET /api/lab/runs/latest` | WP3 |
| `/timeline?appointment_id=…` or `?shipment_id=…` | `GET /api/timeline?appointment_id=…\|shipment_id=…` | WP4 |
| `/whatif?shipment_id=…` | `GET /api/feasibility?shipment_id=…&eta=HH:MM` (extends the existing endpoint) | WP4 |

WP1 adds a quiet top nav to board/stage/chat linking Board · Stage · Chat · Analytics · Lab · What-if, and makes a
BOOKED/HELD board cell link to `/timeline?shipment_id=<id>`. The other WPs add the same nav to their pages
(copy the markup from `calm.css`'s top-bar component).

---

## WP1: Calm UI port (branch `build-calm-ui`) · ~4 h minimum, ~10 h full
Source of truth: `docs/ui/round3/ui/` on branch `research-3-ui` (`build-notes.md`, `design-system.md`,
`operator-board.html`, `driver-chat.html`, `stage.html`; read them with `git show origin/research-3-ui:<path>`).
- **Checkpoint 1 (demo-safe minimum, build-notes §4):** tokens and fonts with old-name aliases (keep
  `--ledger-ink`: `test_login_inlines_tokens_and_static_is_gated`), board declutter (truck chips, checklist, seam
  note, inspect line only with `?lens=1`), KPI row from `/api/board`, calm slot states, phone card restyle with
  56 px option buttons, stage wires hidden and bigger root font. Commit and push.
- **Checkpoint 2 (full port, build-notes §1 and §3):** the board's calm timeline and "Needs attention" queue; the
  stage's 3 columns with AI / Code / Database trace rows (reuse `SH.decisions`); phone options as `.opt`
  buttons; voice menu behind the language pill (keep the `voice.js` behaviour and its tests). Skip
  `/api/handoff/{id}`.
- Owns: `static/tokens.css`, `ui.css`, `xray.css`, `calm.css`, `board.html`, `chat.html`, `stage.html`,
  `login.html`, `js/board.js`, `js/phone.js`, `js/lens.js`, `js/trace.js`, `js/core.js`. Keep every asserted path
  and string in `tests/integration/test_web_ui.py` and `test_web_voice.py`.
- No behaviour change: the race, voice, hold timer, stale banner, reset and replay must still work. Prove it
  with a headless-Chrome run of the DRV006 vs DRV013 race on SLOT-JAI-019 (screenshots before and after).

## WP2: Analytics, Overview + Integrity (branch `build-analytics`) · ~7.5 h
Source of truth: `docs/ui/round3/analytics/` on `research-3-analytics` (`analytics.md` §7 backend shape,
`queries.sql`, `01-executive.html`, `06-integrity.html`, `query-results.txt`).
- `src/setuhaul/analytics.py`: pure read-only functions `overview(conn, now, settings)` and
  `integrity(conn, now, settings, results_dir)`, SQL in one place, every metric documented with its source.
  Integrity reads the live DB (0 double bookings via the existing integrity checks in
  `evaluation/metrics.py`, retries that created no second booking) and the recorded `eval/results/integrity.json`
  (335 races). Overview includes trucks waiting at the gate with bookings they can't meet (SHP1003, SHP1004,
  SHP1005 at 10:15) against free usable slots today.
- **Round minutes before comparing** (research found SHP1017's 30-minute delay computes as 30.0000x). Test it.
- Each number on the page shows its source on hover or in a footnote. Label recorded figures "recorded run".
- Tests: each metric against the seed at 10:15 (expected values from `query-results.txt`, re-verified), the
  numbers move after a booking (utilisation +1 slot, double bookings still 0), and read-only row counts.
- Owns: `analytics.py`, `web/analytics_routes.py`, `static/analytics.html`, `static/js/analytics.js`, tests.

## WP3: Break it yourself (branch `build-lab`) · ~5 h + 2 h control arm
Source of truth: `docs/ui/round3/features/features.md` #1 and `mockup-proof-panel.html` on `research-3-features`.
- Move the race helpers the lab needs from `tests/concurrency/race_kit.py` into `src/setuhaul/lab/` (tests then
  import from there; the integrity tests must still pass unchanged in meaning).
- `POST /api/lab/race {drivers: 10|20|50, mode: "race"|"duplicates"}`: copy the **current** working DB (as of
  this moment, using the SQLite backup API) to a temp file, fire N concurrent drivers through
  `capacity.hold_option` → `confirm_hold` at one free slot (default SLOT-JAI-048, or the first free slot if
  it's taken), or N duplicate idempotent messages, then run `integrity_violations()`. Return booked count,
  refused count by reason, conflicts, the 7 invariants by name with pass/fail, and duration. Delete the temp
  copy. One run at a time (a lock; a second request gets 409), capped at 50 drivers, with a timeout.
  `GET /api/lab/runs/latest` returns the last result (memory only).
- **Control arm (stretch, +2 h):** `mode: "unguarded"` runs the brief's p. 4 read-then-write sequence on a
  throwaway copy **with no unique index and no BEGIN IMMEDIATE**, shows the double-booking it causes, and labels
  it everywhere "deliberately broken copy, never the demo database".
- Tests: demo DB unchanged after a run (row counts and a checksum), exactly 1 booking per guarded run, 0
  conflicts, 409 on a concurrent run, the cap, and the unguarded mode double-books (if built).
- `/lab` page: 3 big buttons (10 drivers · 50 drivers · 20 duplicate messages), result tiles (Booked 1 · Refused
  N · Conflicts 0), the invariants list, a link to the recorded 335-race result. Calm design.
- Owns: `src/setuhaul/lab/`, `web/lab_routes.py`, `static/lab.html`, `static/js/lab.js`, tests,
  `tests/concurrency/race_kit.py` (only the import change).

## WP4: Booking timeline + ETA what-if (branch `build-timeline-whatif`) · ~7.5 h
Source of truth: `features.md` #2 and #3 and `mockup-whatif-timeline.html` on `research-3-features`.
- **Timeline:** `GET /api/timeline?appointment_id=…|shipment_id=…` returns, to the second, the ordered events
  for one booking or hand-off: driver message, model extraction (facts), each tool step (picked by the model,
  decided by code, ran or refused), hold rows, slot_claims, appointment confirm or cancel, hand-off record,
  reply check. Built from the stored D14 traces (`loop.turn_trace`) plus `holds`, `slot_claims`,
  `appointments`, `handoffs` and `chat_messages`. Every event is tagged Driver / AI / Code / Database / Person.
  Seed bookings with no conversation show their seed history only and say so.
- **What-if:** extend `feasibility_view.lens()` with an optional `eta` (local HH:MM on the snapshot day). With no
  `eta` the output stays exactly as today (existing tests unchanged). Add `earliest`: code's counterfactual line,
  e.g. "D2 12:00 fits if the truck reaches the gate by 12:20" (gate = slot start minus gate-to-dock, D5), computed
  by the domain code, never by the LLM. Read-only.
- Pages: `/timeline` (vertical list, one row per event, tag chips, times in tabular HH:MM:SS) and `/whatif`
  (shipment picker, ETA slider in 5-minute steps, dock-by-hour grid re-coloured by verdict with the code's
  reason on hover, the `earliest` line).
- Tests: timeline for a fresh FakeLLM conversation DRV006/SHP1006 → hold → YES → booking on SLOT-JAI-019 lists
  the events in order with the right tags; for the L6 SHP1015 hand-off; for a seed booking (APT1008).
  What-if: SHP1006 at its current ETA equals today's lens; a later ETA removes the early slots with reason
  codes from `domain/feasibility.py`; `earliest` correct for SHP1006; read-only row counts.
- Owns: `web/timeline.py`, `web/timeline_routes.py`, `web/feasibility_view.py` (the `eta` parameter only),
  the `/api/feasibility` handler in `app.py` (the `eta` query parameter only), `static/timeline.html`,
  `static/whatif.html`, `static/js/timeline.js`, `static/js/whatif.js`, tests.
