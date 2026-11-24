# Design system: "Two Desks" (Direction B)

**Status:** design row of [design-brief.md §5](design-brief.md), 2026-11-24. Source of truth for values:
[`final/tokens.css`](final/tokens.css) (copied from `src/b/tokens.css`). Components: `src/b/ui.css`,
`src/b/board.js`, `src/b/phone.js`, `src/b/trace.js`.

## 1. The one rule

Every element sits on **one desk**:

| Words desk | Ledger desk |
|---|---|
| What the model touches: driver text, extracted facts, reply wording, the phone | What code and the DB decide: slots, holds, bookings, checks, refusals, hand-off records, integrity |
| Warm paper, 14 px radius, Mukta (Latin and Devanagari), soft shadow | Cold neutrals, 2 px radius, IBM Plex Sans with Plex Mono for every ID and time, hairline rules |
| Terracotta accent (`--model`) | Steel-blue accent (`--code`), DB facts in olive (`--db`) |

The **seam** (a 2–3 px dashed rule in `--ledger-rule-strong`) is the only place the desks meet. The trace
lives on it. If a new component can't say which desk it belongs to, it doesn't belong in the product.
Presenter tooling belongs to neither desk. It is always dashed, monospaced and labelled "presenter only" (§7.4).

## 2. Tokens

### Colour (light / dark). Contrast measured with the WCAG formula.

| Token | Light | Dark | Use · contrast |
|---|---|---|---|
| `--ledger-ink` / `--ledger-surface` | #0e1a26 / #ffffff | #e4ebf2 / #131c25 | ledger text · 17.6 / 14.3 |
| `--ledger-muted` | #485665 | #9db0c1 | secondary text · 7.5 on surface, 6.5 on bg / 7.7 |
| `--ledger-bg`, `--ledger-raised` | #eceff3, #f6f8fa | #0c1319, #18222c | canvas, hover |
| `--ledger-rule`, `--ledger-rule-strong` | #ccd4dd, #8d9bab | #283442, #4a5a6c | hairlines; the seam |
| `--words-ink` / `--words-surface` | #2b2219 / #fffcf6 | #f3e9db / #29221b | phone text · 15.2 / 13.1 |
| `--words-muted` on `--words-bg` | #65564a on #f4eee3 | #c4b39e on #1d1813 | timestamps · 6.1 / 8.6 |
| `--words-accent` | #9a3d10 | #f2a676 | Send, reply buttons · 6.7 (both ways) / 8.8 |
| `--words-me` | #efe2cd | #3a2f24 | the driver's own bubble |
| `--model` on `--model-tint` | #9a3d10 on #f6e2d4 | #f2a676 on #3b261a | model lane · 5.5 / 7.1 |
| `--code` on `--code-tint` | #1b4f8c on #dce7f5 | #8fb9ee on #172a40 | code lane · 6.6 / 7.2 |
| `--db` on `--db-tint` | #3f5b2a on #e3ecd8 | #a9cf8a on #1f2c17 | DB fact chips · 6.3 |
| `--now` / `--now-ink` | #c2410c / #ffffff | #fb923c / #1a0d05 | now line, clock, "just now" · 5.2 / 8.4 |
| `--urgent` on `--urgent-tint` | #b3261e on #fbe4e1 | #f28b82 on #3a1a18 | URGENT · 5.4 / 6.6 |
| `--phone-a`, `--phone-b` | #6d28d9, #0f766e | #b79cf5, #5ed3c4 | stage identities; always with a letter badge and a border style (A solid, B double) |

### Slot states: shape first, glyph second, colour last (G4, D3, A2)

| State | Fill | Border | Glyph | Words | Text contrast |
|---|---|---|---|---|---|
| FREE | surface | 1.5 px solid `--free-line` #2e6b4f | ○ | "free" | 10.1 |
| HELD | 135° hatch of `--held-fill` #fbe7c0 | 2 px solid `--held-line` #9a5800 | ◔ + TTL ring + `m:ss` | shipment ID, "not booked" | 9.4 |
| BOOKED | solid `--booked-fill` #1e3a5c | same | ● | shipment ID | 11.6 |
| BLOCKED | 6 px dot grid on `--blocked-fill` | 1.5 px dotted | ⊘ | "blocked" + note | 8.7 |
| OUTAGE | 45° red hatch | 1.5 px solid `--outage-line` | ⚠ | "outage" + note | 8.7 |
| PAST | none, under a grey wash left of now | 1 px rule | · | "past" | 5.5 |
| shown, not held | FREE's own styling (never a fill) | **2 px dashed outline** `--shown-line` #7a4fd1, offset 2 px | ○ | "shown, not held" (compact: "shown") | 5.4 (outline) |

These read in greyscale: outline vs hatch vs solid vs dots, plus a glyph and a word. A colour-blind judge
sees the same states.

### Type

| Token | Value | Use |
|---|---|---|
| `--font-words` | Mukta, Noto Sans Devanagari, Noto Sans, system-ui | phone, driver text in the trace |
| `--font-ledger` | IBM Plex Sans, Noto Sans, system-ui | board, cards |
| `--font-mono` | IBM Plex Mono, ui-monospace | every time, ID, count, status word; `tabular-nums` |
| scale | 12 · 13 · 15 · 18 · 24 · 32 · 44 px (`--fs-xs` … `--fs-3xl`) | phone body 16 px; pass primary fields 34 px |
| line height | `--lh-latin` 1.45 · `--lh-deva` 1.8 | `:lang(hi)` or `.deva` switches to 1.8 (E5). Devanagari weight stays ≤ 600 at body size |

**Times:** always 24-hour `HH:MM` ASCII digits taken from the API, in every language (D8 enforces the same
rule on replies). Seconds appear only on the clock and in trace stamps.

### Space, radius, motion

- Space: 4 · 8 · 12 · 16 · 24 · 32 px (`--sp-1` … `--sp-6`).
- Radius: ledger 2 px · words 14 px · pill 999 px.
- Motion (F3/F4). Every value collapses to 0 under `prefers-reduced-motion`, and the status text stays.

| Token | Value | Where |
|---|---|---|
| `--m-fast` | 160 ms | hover, button press |
| `--m-commit` | 320 ms, `--ease-spatial` cubic-bezier(.2,.8,.2,1) | HELD→BOOKED: the solid fill sweeps in left to right (clip-path). No bounce |
| `--m-release` | 480 ms, linear | HELD→FREE (expired or released): the colour fades back to outline |
| `--m-flash` | 600 ms × 2 | any changed slot: outline pulse in `--now`, plus a "just now · held" caption for 8 s |
| view transitions | one `document.startViewTransition` per poll; only the changed slots get a `view-transition-name` | F1; feature-detected |
| TTL ring | redrawn every animation frame from `hold_expires_at − server now` | at 0 it shows "0:00…" and **waits for the next poll**. The client never frees a slot |

## 3. Components and their states

| Component | File | States |
|---|---|---|
| Ledger bar | board.html | normal; clock frozen with "?" when stale; "updated N s ago" red when stale |
| Dock row | board.js `row()` | dock code, type and weight, `○free ◔held ●booked` counts for the rest of the day; `dock_status` shown when not ACTIVE |
| Slot | board.js `paint()` | the 7 states above; `.flash`; `.commit`; `.hl` (cross-highlight from a hand-off card, A6); `.shown` |
| Now line | board.js | labelled `HH:MM · demo clock` from the API's `now`; hidden when outside a zoom window |
| Legend | `SH.Board.legend()` | real slot swatches, not colour chips |
| Hand-off card | board.js `SH.Handoffs` | collapsed (6 board fields; URGENT gets an 8 px left border plus "▲ URGENT"); expanded with the record (Next step box, summary, facts list); expanded **without** the record ("stored but not exposed", no guessing); hover highlights the shipment's slots |
| Integrity verdict | `SH.verdict` | full; compact (stage); missing ("run make integrity"). Never animated |
| Phone | phone.js | empty ("pick a driver"); typing with a two-phase label in the driver's language; bubbles me/bot/held/escalated; pass card at CONFIRMED with a pinned "Your dock" strip; quick replies (OPTIONS_SHOWN: `1 2 3` with time and dock when `/api/thread` is available; HELD: YES / No; otherwise none); failed bubble with retry; locked (429); bare (360 px) |
| Trace (seam) | trace.js | empty; full (D14); model unavailable; tool refused; lost (TAKEN_BY_OTHER, EXPIRED…); HELD with a live countdown; degraded, no trace (labelled banner + state only) |
| Shown panel | chat.html | options_json list + "Shown is not held"; held/booked line; not available |
| Race strip | stage.html | empty; one or both lanes; winner tick (◔ HELD), loser tick (✕ reason), caption naming the slot and reason. Without trace: outcome from `state` |
| Banner | ui.css `.banner.warn/.err` | stale, down |
| Overlay | ui.css `.overlay` | 401 |
| Presenter tooling | ui.css `.tooling`, `.drv-btn`, `.say` | always dashed and labelled; hidden behind "DEMO ▾" at ≤ 720 px |

## 4. Layout rules

- **/board:** 1280 px and up. Lanes plus a 320 px side column (it stacks below 1100 px). The lane area scrolls
  sideways inside its own box (minimum 92 px per hour) with a sticky dock gutter, and starts scrolled to
  now − 1 h. The page itself never scrolls sideways. `?tv=1` gives the wall/projector variant (A4).
- **/chat:** three columns (presenter 260 · phone · seam 360–440). Below 1100 px the seam hides; at
  720 px and below, the phone is the whole screen and the presenter sits behind "DEMO ▾". It was checked at 360 px.
- **/stage:** 1280 px. Phones 320 px (the §7.3 minimum) · seam 260 px · ledger takes the rest, with the board
  zoomed to 11:00–14:00.
