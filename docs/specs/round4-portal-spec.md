# Round 4: real clock + a full portal redesign (Stage removed)

**Asked by Aakash, 2026-11-26.** He still dislikes our UI. His reference screenshots and his requirement notes
are in `docs/ui/round4/reference/` (01–07 = the look he wants, 08 = his 12-point list). This round covers
**his points 1, 2 and 6 plus the full UI redesign**. Later rounds: TMS create/cancel/slot change (8), live
updates across tabs (3, 9), check-in with QR (10), driver history (11), human review (12), LangSmith (7).
Code freeze **Sat 28 Nov 15:00**. Decisions D23 and D24 in the register. Claude (orchestrator) reviews and merges.

## Rules (all WPs)
- CLAUDE.md rules hold, rule 1 first: **code decides capacity; the LLM only extracts, picks a tool and words.**
  No new LLM calls; no paid calls at all (tests use FakeLLM).
- Tests first. Cite seed IDs. `make test` and `make lint` green before every push; `make scenarios` and
  `make integrity` unchanged (6/6, 0 conflicts).
- Frozen: `contracts.py`, `migrations/001_capacity.sql` (under `src/`), `data/*`. Don't edit STATUS.md or
  the decision register (the orchestrator does). Put evidence (test names, screenshots) in your final report.
- Commit an early working checkpoint, push, then extend. Never merge to main. End commit messages with a blank
  line then `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

---

## WP5: Real system clock with the seed shifted to today (branch `build-real-clock`)
**Problem:** the hosted demo runs a `SimulatedClock` that starts at 10:15 on 4 Aug 2026. Aakash wants the real
system clock. But the seed is a snapshot of 4 Aug 2026, so on the real clock every ETA and slot is months in
the past and nothing would fit.
**Design (D23):** when the web app builds its working DB (startup and **Reset demo**), shift **every
timestamp in the working copy** (never the `.sql` or `data/setuhaul.sqlite`) so the snapshot's date becomes
**today's local date (Asia/Kolkata)**, keeping times of day. Then run on `SystemClock`.
- Find every date/time column across the 18 seed tables **and** the capacity/conversation tables that
  migrations and the backfill create (holds, slot_claims, idempotency, threads, handoffs …), and every text
  format used (ISO with/without offset, date-only). Shift them all by the same whole-day offset in one
  transaction. Columns holding times of day only (e.g. facility hours) stay as they are. Write a test that
  fails if a new date column appears that the shifter doesn't know about.
- **Time-of-day risk:** with the real clock, how much of the seed situation is still live depends on when the
  demo runs (the snapshot's trucks arrive 08:00–12:00, Jaipur closes 22:00). Measure it: for each hour 08:00–21:00
  report how many feasible slots SHP1006/SHP1013/SHP1015 get and whether the L4 race still has a contested slot.
  Then implement the best honest option and explain it in the report, e.g. a setting
  `SETUHAUL_DEMO_TIME_MODE = system | snapshot` (default `system`; `snapshot` keeps today's behaviour as a
  fallback for the live demo) and, if the measurement shows it is needed, a shift rounded to the whole hour so
  the snapshot's 10:15 maps to the current hour (slots stay on the hour). Facility opening hours and slot rows
  must stay consistent whichever option you pick; prove it with tests.
- Everything that showed "4 Aug" or used `SNAPSHOT_TS` for the hosted app must use the clock (web app, lab,
  analytics, timeline, what-if). Tests, scenarios, eval and scheduling **keep `FixedClock`/`SNAPSHOT_TS`**
  exactly as now, so their recorded results stay comparable.
- Time comes only from `setuhaul.clock`; config only from `Settings.from_env()` (+ `.env.example`, `fly.toml`).
- Tests: the shift moves every date column by the same offset; the working copy's row counts are unchanged;
  seed IDs keep their relations (SHP1006 still on APT1006, SLOT-JAI-019 still D2 at 12:00 local); feasibility
  for SHP1006 on the shifted copy at the shifted 10:15 equals feasibility on the original at SNAPSHOT_TS (same
  slot IDs, same verdicts); Reset re-shifts to the current date; `snapshot` mode behaves exactly as today.
- Owns: `src/setuhaul/demo_data.py` (new, or a better name), `db.py` (only a hook if needed), the clock wiring in
  `web/app.py` (`create_app` clock creation, `/api/reset`, `/healthz` clock field), `lab/race.py` (`now` default),
  `config.py`, `.env.example`, `fly.toml` env, tests. **Do not touch `static/`.**

## WP6: Full portal redesign + Stage removed (branch `build-portal-ui`)
**Look:** follow the reference screenshots closely in structure. Our own name and copy, not theirs:
- **App shell:** a left sidebar with the product name "SetuHaul" + "Operations Portal", a **Services** group
  where each app has a coloured icon tile, a name, a one-line subtitle and a small status badge, and a
  **Resources** group (System status → `/healthz` summary, Docs → a short "How it works / Data" page). A top
  tab bar with the same apps and a user chip on the right. A coloured **welcome banner** per app (each app
  its own colour, as in 01/06/03). Then a row of 3–4 KPI tiles and white rounded cards. Inter font, soft
  shadows, generous spacing, pill status badges (CONFIRMED, WAITING, IN_TRANSIT …) as in 04/06.
- **Apps in the sidebar (only what exists; no locked or fake apps):**
  1. **Driver**: the driver web app (replaces `/chat`). Pick a driver (seed drivers, e.g. DRV006 Manoj
     Sharma / SHP1006), then: the trip card (driver, vehicle + type, cargo, destination + gate hours,
     planned vs latest ETA with the delay chip) as in 07; the dock appointment strip (confirmed / held until
     HH:MM / none); a **read-only** journey stepper In transit → At gate → In yard → Unloading → Done from the
     DB status (facility_checkins / shipment status; buttons that change it are a later round, so none here);
     the open dock slots for their facility (from `/api/feasibility`, code's verdicts). The **assistant** is a
     floating chat widget (02): header "Dispatch assistant", **Talk to a person** button (sends the existing
     escalation path through the normal chat, never a new decision path), quick-reply chips, voice button
     (keep `voice.js` behaviour and its tests), option buttons, the confirmation card. A booking still needs
     the explicit YES.
  2. **Docks** (replaces `/board`): welcome banner + KPIs + the dock timeline (the calm timeline from round 3
     is fine inside the new shell) + "Needs attention" + Reset demo. Keep `?lens=1` X-Ray.
  3. **Shipments**: a read-only table of today's shipments in the 04/06 style (shipment, destination, ETA,
     status pill, driver, vehicle, appointment), Active / All toggle, row → `/timeline?shipment_id=`. No
     Cancel / Slot change / Plan new shipment yet (later round); don't show buttons that don't work.
     Needs one read-only endpoint (e.g. `GET /api/shipments`) from existing repo reads; test it.
  4. **Analytics**, **Timeline**, **What-if**, **Lab**: same features, moved into the shell and restyled.
- **Remove Stage:** delete the `/stage` route, `stage.html`, its nav links and tests that only cover it;
  move anything still needed (e.g. the replay endpoint can stay unused or be removed with its test). The
  two-driver race is now shown with two Driver tabs side by side. Update `docs/runbook.md` warm-up lines
  that mention `/stage`.
- One shared shell: `static/portal.css` (tokens + components, replacing `calm.css`/`tokens.css`/`ui.css` where
  possible; keep `--ledger-ink` on `/login` or change `test_login_inlines_tokens_and_static_is_gated` in the same
  commit) and `static/js/shell.js` (renders sidebar, tabs, banner). Every page works at 360 px (sidebar
  collapses to a menu) and 1920×1080, light theme first, dark optional.
- No behaviour change except Stage removal: race, voice, hold timer, stale banner, reset, lab, analytics,
  timeline and what-if must still work. Prove it in headless Chrome against a local FakeLLM server: the
  DRV006 vs DRV013 race on SLOT-JAI-019 in two Driver tabs, and the DRV015/SHP1015 hand-off. Screenshots to
  `docs/ui/build-screens/round4/` (every app, 1440×900 and 390 px).
- Show dates from the API (`now` from `/api/board` or `/healthz`), never a hard-coded "4 Aug", because WP5
  moves the data to today's date.
- Owns: everything in `static/`, the page routes in `web/app.py` (`/chat` → `/driver` with a redirect from
  `/chat`, `/board` → `/docks` with a redirect, new `/shipments`, `/stage` removed), a new read-only
  `web/shipments_routes.py`, `tests/integration/test_web_ui.py`, `test_web_voice.py` and the other web
  page tests, `docs/runbook.md` (`/stage` lines only). **Do not touch the clock or the DB code.**
