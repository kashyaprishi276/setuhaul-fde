# Build notes: porting "Calm timeline" onto the live pages

**For:** Aakash and Rishi (they decide). **Scope freeze:** this is a reskin and a simplification. It needs **no new
behaviour and no write path**; only one optional read-only endpoint. Rule 1 holds: every number still comes from
the same APIs, and nothing on screen implies the model decides a slot.

## 1. Files that change

All under `src/setuhaul/web/static/`. Python is untouched unless you take the optional hand-off endpoint (§4).

| File | Change | Why |
|---|---|---|
| `tokens.css` | Replace the "Two Desks" palette with the `calm.css` tokens (§2 of design-system.md). **Keep the old variable names as aliases** (`--ledger-ink: var(--text)`, `--ledger-surface: var(--surface)`, `--held-fill: var(--held-bg)` …) so `ui.css`, the JS-built markup and `login.html` keep working during the port. | `tests/integration/test_web_ui.py::test_login_inlines_tokens_and_static_is_gated` asserts `--ledger-ink` is in the login page, so the alias must stay (or the test changes in the same commit). |
| `ui.css` | Rewrite the `.lg-*` board rules, `.slot` states, `.ho` hand-off card, `.btn`, `.banner`, phone `.wd-*` rules to the calm components. Drop mono headings and dashed "desk" borders. Swap fonts to Inter + Noto Sans Devanagari in the three pages' `<link>`. | One stylesheet per component family, as now. |
| `xray.css` | Keep the file (it is listed in tests). Strip it to the lens-only rules and scope them under `body.lens`. Delete `.clear` (replaced by `.card`), the wires and the race box-shadows. | The X-Ray stays available for the demo, off by default. |
| `board.html` | New layout: top bar · title · 4 KPI tiles · timeline panel with detail strip · right column "Needs attention" + one-line proof. Remove the truck chips, checklist, seam note and inspect line, or show them only with `?lens=1`. | §3 below maps each element to its API. |
| `js/board.js` | `SH.Board`: change the cell content (line 1 ID or word, line 2 driver name or `until HH:MM` or note), drop the glyph spans, legend and TTL ring, and add `.done` / `.flag`. Keep the keyed update, `setStale`, `highlight` and `setRace`. Add a `drivers` map (from `/api/drivers`, already fetched by the board for the chips). `SH.Handoffs` → render queue items (`.qi`). | The renderer logic stays; only the markup and classes change. `calm.js` `SHC.timeline` is the reference. |
| `js/phone.js` | Options: build `.opt` buttons from `options_json` (already read for the quick buttons) instead of small chips. `clearance()` → the `.card` markup (Dock · Time · Gate, held or booked strip). Move the voice `<select>` and mute toggle into a small menu behind the language pill. Mic button 56 px with a label. | Same data, fewer repeats on screen. |
| `chat.html` | Keep the presenter aside and the seam, but restyle them as a quiet left/right note column, as in `driver-chat.html`. At ≤720 px only the phone shows (as now). | |
| `stage.html` | Three columns: phone A · centre (slot card, result sentence, 3–4 row trace) · phone B. The presenter buttons move into a small top-right group (arrow keys too). Remove the words column and the wires. Root font `clamp(16px, 1.25vw, 24px)`. | |
| `js/lens.js` | Keep `SH.Lens` for `?lens=1`. Reuse `SH.decisions()` to fill the stage trace rows (it already turns the D14 trace into sentences). Tag each row AI / Code / Database. | |
| `js/trace.js` | Restyle only. | |

New files: none needed. `calm.css` can be merged into `tokens.css` + `ui.css`, or copied as is and linked first.

## 2. What feeds each element (all existing APIs)

| Element | API (already served) | Field(s) |
|---|---|---|
| Timeline cells | `GET /api/board` | `slots[].state, shipment_id, start, end, note, hold_expires_at` |
| Driver name in cells | `GET /api/drivers` | `shipments[].shipment_id` → `name` |
| Dock labels | `GET /api/board` | `docks[].dock_code, dock_type, max_vehicle_weight_kg` |
| Now line, clock | `GET /api/board` `now`; `SH.clock` | |
| KPI tiles | computed from `GET /api/board` | see design-system.md §6 |
| Needs attention: hand-offs | `GET /api/board` | `handoffs[]` |
| Needs attention: holds, docks down, booked-on-a-down-dock | `GET /api/board` | `state=HELD`; BLOCKED/OUTAGE covering now; BOOKED with `note` |
| Proof line | `GET /api/integrity` | `total_runs, total_conflicts` |
| Phone options | `GET /api/thread/{id}` | `options_json[].dock_code, slot_start, report_by` |
| Phone held / booked card | `GET /api/thread/{id}` + chat trace | `facts_json.held`, `state`, `appointment_id`; `trace.outcome` |
| Stage trace | `POST /api/chat` | `trace` (D14): `facts`, `steps`, `lost`, `outcome` via `SH.decisions` |
| Stage slot card | `GET /api/board` | the contested `slot_id` from the loser's `trace.lost` (as `drawRace` does today) |
| Hand-off page: header, reasons | `GET /api/board` handoffs + `GET /api/feasibility?shipment_id=` `counts.by_reason` | |
| Hand-off page: what to do, summary, facts | **`handoffs.record_json`**: not exposed yet (`SH.HANDOFF_RECORD_API` is off) | `recommended_action, summary, facts, recipient_contact_id` |

## 3. Hours

| Step | Hours | Notes |
|---|---|---|
| Tokens + fonts + aliases | 1.0 | `tokens.css`, three `<link>` swaps, check login |
| Board layout + KPI tiles + queue | 2.0 | `board.html`, `SH.Handoffs` → queue items |
| Board cells (`SH.Board` markup + CSS) | 1.5 | keep the keyed renderer; move lens behind `?lens=1` |
| Phone options + card + voice menu | 2.0 | `phone.js`, `ui.css`, `xray.css` |
| Stage 3-column + trace rows | 2.0 | `stage.html`, reuse `SH.decisions`, `drawRace` |
| Hand-off page (optional) | 1.5 | read-only `GET /api/handoff/{id}` returning `record_json` + 1 integration test + a `/handoff/{id}` page; or 0.5 h to restyle the collapsed card only |
| Dark theme pass + 360/720/1280/1920 screenshots, `make test`, `make lint` | 1.5 | headless Chrome as in `docs/ui/build-screens/` |
| **Total** | **~11.5 h** (10 h without the hand-off endpoint) | about 1.5 working days |

## 4. Demo-safe minimum (about 4 hours, CSS-first, near-zero risk)

If Saturday is close, do only this. It changes how things look, not what the JS does.

1. **Tokens and fonts (1 h).** Calm palette with old-name aliases, Inter, tabular numbers. This alone removes the
   orange clock, the mono headings and the two-desk colours.
2. **Board declutter (1.5 h).** Hide the truck chips, checklist, seam note and inspect line unless `?lens=1`
   (one `if` in `board.html`). Restyle `.slot` (no glyphs: hide `.g` in CSS, a quiet free state, amber dashed held).
   Shrink the proof panel to one line. Add the KPI row from `/api/board` (about 30 lines of JS, copy `SHC.kpis`).
3. **Phone card (1 h).** Restyle `.clear` into the card look in CSS (solid border, strip header, Inter digits) and hide
   the conic ring (the hold time is already in the bubble text). Enlarge `.wd-quick` buttons to 56 px.
4. **Stage (0.5 h).** Hide the wires (`svg.wires{display:none}`) and the words column at ≤1366 px, and raise the root
   font size. Leave the rest.

Skip for Saturday: the full stage rebuild, the hand-off page and the voice menu move.

## 5. Risks and how to avoid them

- **Breaking a test with markup changes.** Only these are asserted: page `<!DOCTYPE html>`, the static paths in
  `test_static_assets_are_served`, `voice.js` included on `/chat` and `/stage`, and `--ledger-ink` inlined on
  `/login`. Keep all four.
- **Losing the "code decides" story on the board.** It moves to the stage trace tags and the deck, and the board keeps
  "checked again at commit" in the detail strip. Say it out loud in the demo.
- **The X-Ray was D17's centrepiece.** It still exists behind `?lens=1` for questions from judges. If you want it on
  the stage, use it only on the centre slot card ("47 of 79 fit"), not on every cell.
- **Fonts offline.** Inter and Noto load from Google Fonts. The fallback is `system-ui`; tabular numbers still work
  on macOS, Windows and Android system fonts.
- **Decision register.** Changing the board and stage away from D17 is a design decision: add a D19 entry (decision,
  reason: Aakash's feedback plus this research, evidence: these mockups and new screenshots) in the same commit as
  the port.
