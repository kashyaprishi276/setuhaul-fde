# Hand-off: building "Two Desks" into `src/setuhaul/web/`

**For:** the build agent, in the build slot after Phase 3 ([design-brief.md](design-brief.md) intro).
**Design:** [directions.md](directions.md) (why B), [design-system.md](design-system.md) (tokens, states,
components). **Reference implementation:** `docs/ui/src/` (core.js, b/*.js, b/*.css, b/*.html). The pages in
`docs/ui/final/` are those sources inlined by `docs/ui/tools/assemble.py`, with an in-page mock server.

## 0. The short version

1. Copy `docs/ui/src/core.js` (only section 1, "client helpers"; drop `SH.Mock` and `SH.harness`),
   `src/b/board.js`, `src/b/phone.js`, `src/b/trace.js`, `src/b/ui.css` and `src/b/tokens.css` into
   `static/`.
2. Make the four page templates reference them instead of the `<!--@…-->` markers. Delete the
   `window.SH_MOCK = true` line.
3. Add the `/stage` and `/static` routes, and the three read-only fields/endpoints in §3.
4. Run the mockup click-through against the real server.

The renderer code already calls the real URLs through `SH.api` (which is `fetch` when `SH_MOCK` is unset).
It already handles every response shape below, including the missing-addition fallbacks. Don't rewrite it.

## 1. File-by-file mapping

| New file under `src/setuhaul/web/static/` | From `docs/ui/` | Replaces / notes |
|---|---|---|
| `tokens.css` | `final/tokens.css` | new |
| `ui.css` | `src/b/ui.css` | new; replaces the inline `<style>` in all three current pages |
| `js/core.js` | `src/core.js` **section 1 only** (`SH.esc`, `SH.time`, `SH.clock`, `SH.api`, `SH.Poller`, `SH.diffSlots`, `SH.LANG`) | new. Section 2 (`SH.Mock`) and `SH.harness` are docs-only: don't ship them |
| `js/board.js` | `src/b/board.js` (`SH.Board`, `SH.Handoffs`, `SH.verdict`) | replaces the inline script in `board.html` |
| `js/phone.js` | `src/b/phone.js` (`SH.Phone`) | replaces the inline script in `chat.html` |
| `js/trace.js` | `src/b/trace.js` (`SH.Trace`) | new |
| `board.html` | `src/b/board.html` | rewrite. Swap `<!--@tokens-->` / `<!--@css …-->` for `<link href="/static/…">`, and `<!--@js …-->` for `<script src="/static/js/…">` |
| `chat.html` | `src/b/chat.html` | rewrite (same swaps) |
| `stage.html` | `src/b/stage.html` | **new page** |
| `login.html` | `src/b/login.html` | rewrite. Keep `method="post" action="/login"`. Drop the `file:` branch of its script. **Inline `tokens.css` here** (or add `/static/tokens.css` and `/static/ui.css` to `OPEN_PATHS`): the passcode gate blocks `/static/*` before login |

Link changes inside the pages: `board.html` → `/board`, `chat.html` → `/chat`, `stage.html` → `/stage`,
`login.html?expired=1` → `/login?expired=1`.

`app.py` changes (display only, no product behaviour):

```python
from fastapi.staticfiles import StaticFiles  # starlette, already a FastAPI dependency

app.mount(
    "/static",
    StaticFiles(directory=resources.files("setuhaul.web").joinpath("static")),
    name="static",
)


@app.get("/stage")
def stage_page() -> HTMLResponse:
    return _page("stage.html")
```

Package data: make sure `static/js/*.js` and `static/*.css` ship in the wheel/Docker image (the `.html`
files already do).

## 2. API fields each screen reads

Existing endpoints are unchanged. ✚ marks the read-only additions from §3.

| Screen | Endpoint | Fields read |
|---|---|---|
| **board** | `GET /api/board` every 2 s | `facility.{facility_id, facility_name, open_time, close_time}` · `now` · `docks[].{dock_id, dock_code, dock_type, max_vehicle_weight_kg, dock_status}` · `slots[].{slot_id, dock_id, start, end, state, shipment_id, note, ✚hold_expires_at}` · `handoffs[].{handoff_id, shipment_id, reason_code, urgency, delivery_status, created_at}`; status 401 |
| board | ✚ `GET /api/handoff/{handoff_id}` on card expand | `recommended_action, summary, recipient_contact_id, delivery_status, thread_id, facts.{driver_id, driver_phone, required_dock_type, temperature_control_required, load_weight_kg, eta_time, delay_reason, language}, options_tried, needs_approval_options` |
| board | ✚ `GET /api/integrity` once | `generated_at, total_runs, total_conflicts, invariants[], races{name:{runs, conflicts}}, command` |
| board | `POST /api/reset` | `ok, now` |
| **chat** | `GET /api/drivers` | `[].{driver_id, name, shipments[].{shipment_id, facility, planned_eta, dock_type}}` |
| chat | `GET /healthz` on load and every 30 s | `now` (clock anchor) |
| chat | `POST /api/chat {driver_id, text, client_msg_id}` | `thread_id, reply, state, turns_left, trace` (trace: all of it, see §3.1); status 401, 429 (`detail`), other non-2xx (`detail`/`error`); network failure → retry with the **same** `client_msg_id` |
| chat | ✚ `GET /api/thread/{thread_id}` after each reply | `state, language, options_json[].{slot_ids, dock_code, slot_start, report_by}, facts_json.held.{dock_code, slot_start, report_by, slot_ids}, appointment_id` |
| **stage** | all of the above | board (zoom 11:00–14:00), two phones, seam trace, race strip from `trace.outcome` / `trace.lost`, compact verdict |
| **login** | `POST /login` (form) | redirect `/login?bad=1`; page also reads `?expired=1` (set by the 401 overlays) |

Times: every displayed time is sliced from an API ISO string (`HH:MM` = chars 11–16). The only clock is
`SH.clock`, anchored to the server's `now` (from `/api/board`, `/healthz` or `trace.at`) and interpolated with
`performance.now()`. `Date.now()` is never read for display.

## 3. Read-only additions

### 3.1 Per-turn trace on `/api/chat`: **exists** (main fb84e98, decision D14). Nothing to build.

The UI consumes it as-is:

```json
"trace": {
  "at": "2026-08-04T10:15:04+05:30",
  "state_before": "OPTIONS_SHOWN", "state_after": "OPTIONS_SHOWN",
  "facts": {"intent": "CHOOSE_OPTION", "chosen_option": 1, "language": "en"},
  "steps": [
    {"tool": "hold_option", "picked_by": "model", "decided_by": "code", "verdict": "ran", "result": {"outcome": "TAKEN_BY_OTHER"}},
    {"tool": "search_options", "picked_by": "model", "decided_by": "code", "verdict": "ran", "result": {"options": 3, "needs_approval": 0}}
  ],
  "outcome": {"result": "OPTIONS_SHOWN", "options": 3},
  "lost": {"result": "TAKEN_BY_OTHER", "slot_id": "SLOT-JAI-019", "dock": "D2", "start": "12:00", "reason": "another truck just took it"},
  "reply_check": {"result": "passed", "problems": []}
}
```

Lane mapping (trace.js): `facts` and each `steps[].tool` go in the **model** lane. `verdict`/`why`,
`result`, `outcome`, `lost` and `reply_check` go in the **code** lane. **No-trace fallback** (`trace` absent
or `null`): the seam shows a labelled "Trace not available" banner and only `state`. The race strip takes
the outcome from `state` (`HELD` = won, `OPTIONS_SHOWN` after a pick = bounced). The phone is unaffected.

### 3.2 `hold_expires_at` on HELD slots in `/api/board`: to build (one line)

`board.py`'s `_SLOTS_SQL` already selects `h.expires_at AS hold_expires_at`. Add it to the slot dict only
when the state is HELD:

```json
{"slot_id": "SLOT-JAI-019", "dock_id": "DOCK-JAI-D2", "start": "2026-08-04T12:00:00+05:30", "end": "2026-08-04T13:00:00+05:30",
 "state": "HELD", "shipment_id": "SHP1013", "note": null, "hold_expires_at": "2026-08-04T10:20:04+05:30"}
```

**Fallback:** no field → the HELD slot draws hatch + ◔ + shipment ID + "not booked" with **no ring and no
countdown**. (The trace's `outcome.expires_at` still drives the seam's countdown for that turn.)

### 3.3 `GET /api/thread/{thread_id}`: to build

It returns `thread_state` for a thread **in the caller's session only**. Web thread ids are
`WEB-{sid[:8]}-{driver}`, so reject any id whose sid prefix isn't the caller's cookie, otherwise one mentor
could read another's thread. Return 404 for unknown or foreign ids.

```json
{
  "thread_id": "WEB-a1b2c3d4-DRV006",
  "state": "OPTIONS_SHOWN",
  "shipment_id": "SHP1006",
  "language": "en",
  "options_json": [
    {"option_id": "SHP1006:SLOT-JAI-019", "dock_id": "DOCK-JAI-D2", "dock_code": "D2", "slot_ids": ["SLOT-JAI-019"],
     "slot_start": "2026-08-04T12:00:00+05:30", "report_by": "2026-08-04T11:50:00+05:30",
     "unload_start": "2026-08-04T12:00:00+05:30", "unload_end": "2026-08-04T12:45:00+05:30",
     "verdict": "FEASIBLE", "reasons": [], "scarce": false, "rank": 1}
  ],
  "facts_json": {"facts": {"eta_time": "11:20", "delay_reason": "TRAFFIC", "earliest_wanted": "12:00", "language": "en"}, "candidates": [], "held": null},
  "appointment_id": null
}
```

`options_json` and `facts_json` are the stored columns parsed as JSON. `appointment_id` is the shipment's
current live appointment when the state is CONFIRMED, otherwise `null` (optional; the pass shows "—" without it).
**Fallback:** with a 404 or no endpoint, the phone shows generic `1 2 3` buttons (count from
`trace.outcome.options`, else 3). The pass card shows DOCK and unload start from `trace.outcome`, with GATE
BY "—" and the full reply text under it. The seam's "Shown to this driver" panel says it needs the endpoint.
The stage draws no "shown, not held" outlines.

### 3.4 `GET /api/integrity`: to build

It serves `eval/results/integrity.json` unchanged, plus `"source": "eval/results/integrity.json"` and
`"command": "make integrity"`. `generated_at` is already in the file. Alternatively, inline it into
`board.html` and `stage.html` at image build time.
**Fallback:** the card says "Proof not loaded. Run make integrity…" and shows no numbers.

### 3.5 `GET /api/handoff/{handoff_id}`: to build. **Not on the §7 list: needs Aakash's OK**

It returns `handoffs.record_json` parsed, restricted to the board's facility, with the exact
`HandoffRecord` shape (contracts.py). Example (the real L6 record):

```json
{"handoff_id": "HO-1DD7DA86A0E0", "reason": "PERISHABLE_URGENT", "urgency": "URGENT", "thread_id": "THR005",
 "shipment_id": "SHP1015", "facility_id": "FAC-JAI-01",
 "summary": "SHP1015: Dairy products, REEFER dock, 15000 kg, priority HIGH, to SetuHaul Jaipur Distribution Centre. Current appointment: D5 17:00 (CONFIRMED). Driver says: ETA 06:30, cause traffic. Escalated because temperature-controlled load with no usable slot.",
 "facts": {"driver_phone": "+91-9000010015", "driver_id": "DRV015", "required_dock_type": "REEFER", "temperature_control_required": true, "load_weight_kg": 15000, "eta_time": "06:30", "delay_reason": "TRAFFIC", "language": "en"},
 "options_tried": [], "needs_approval_options": [],
 "recommended_action": "Cold-chain load (Dairy products): decide within 30 minutes whether to approve an after-hours unload, divert, or keep the truck refrigerated overnight. …",
 "recipient_contact_id": "CON003", "delivery_status": "DELIVERED", "created_at": "2026-08-04T16:30:00+05:30"}
```

`options_tried` and `needs_approval_options` are `SlotOption` objects in the real record. `SH.Handoffs`
renders each as `dock_code HH:MM(slot_start)`, and also accepts plain strings (the mock sends strings).
**Fallback:** the collapsed card works from `/api/board` alone. On expand it says "The full record is stored
(handoffs.record_json) but this build doesn't expose it."

## 4. Libraries

**None.** No CDN JavaScript, no build step. The page uses only native platform features:
`document.startViewTransition` (feature-detected), CSS `conic-gradient` / `mask`, `<details>`, and
`crypto.randomUUID` (with a fallback).

Fonts come from Google Fonts CSS2: IBM Plex Sans 400–700, IBM Plex Mono 400–700, Mukta 400–700. Google
Fonts URLs aren't versioned. If a pinned asset is required, self-host these OFL fonts under `static/fonts/`.
Every stack falls back to system-ui / ui-monospace / Noto Sans Devanagari, and the layout is designed to
survive the fallback (fixed widths are in px, not in font units). It was not tested with fonts blocked.

## 5. Behaviour the build must keep (checked in the mockups)

- **No optimistic UI.** Nothing on the board or phone changes until the server answers.
- **The TTL ring never frees a slot.** At 0:00 it shows "0:00…" and waits for the next poll.
- **Showing is not holding.** Offered slots get only the dashed "shown, not held" outline, never a fill.
- **Keyed diff:** slots are created once per `slot_id` and repainted only when `state`, `shipment_id` or
  `hold_expires_at` changes. There is one view transition per poll, and only changed slots get a
  `view-transition-name`.
- **Retry reuses `client_msg_id`.** The server's idempotency does the rest.
- **The driver picker is presenter tooling** (dashed, "presenter only"). At 360 px it hides behind "DEMO ▾".
- **No mic, map, check-in or "AI recommends" anywhere.** The integrity numbers never animate.

## 6. Cut first if short of time (in this order)

1. **`/api/handoff/{id}`** (§3.5): the card stays useful collapsed. It's also the one addition not yet approved.
2. **View-transition and commit-sweep motion:** keep the instant repaint and the "just now" caption.
3. **Stage race strip:** the two phones plus the seam already tell the race.
4. **The `/chat` "Shown to this driver" panel** and the stage "shown, not held" outlines (both need §3.3).
5. **Dark theme toggle button:** keep `prefers-color-scheme`. The tokens already cover dark.
6. **`/api/thread/{id}`** (§3.3): the phone falls back to generic buttons and a thinner pass.
7. **Stage page entirely:** demo with two `/chat` tabs plus `/board`, as the runbook does today.

**Never cut:** the keyed board renderer, the seam on `/chat`, the failure states (§7.5), the HELD/BOOKED/FREE
non-colour encoding, and the 360 px phone.

## 7. How the mockups were checked

`node --check` on every source file. Headless Chrome 158 was driven over CDP with a scripted
click-through of every page: the race, the confirm, the expiry via the mock clock, the escalation, and each
§7.5 fault. It captured console errors and exceptions (none at the last run), and screenshots at 1440×900,
1280×800 and 360×740, in light and dark. The checker lives outside the repo; reproduce it with any CDP or
Playwright script that loads `final/*.html` from `file://`.
