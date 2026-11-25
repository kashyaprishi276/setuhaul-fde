# Calm timeline: design system

The recommended direction from [research.md](research.md) §3. The source of truth is [`calm.css`](calm.css);
this file explains it. Every text pair below was measured against WCAG 2.2 (relative luminance, the formula in
SC 1.4.3) with a small script. Ratios are rounded down.

## 1. Rules

1. **One accent (indigo)** is for primary buttons, links, selection, focus and the "now" line. It is never a status.
2. **Colour means status.** Five statuses, each with a word and a shape as well as a colour (WCAG 1.4.1).
3. **The most common state is the quietest.** Free is white. Booked is grey. Only Held and Urgent are tinted.
4. **One primary button per screen.**
5. **Tabular figures for every number** (`font-variant-numeric: tabular-nums`). No monospace in the UI.
6. **Absolute times, not countdowns:** "Held until 10:20".
7. **Plain words first, codes second.** `PERISHABLE_URGENT`, `SLOT-JAI-019` and enum reasons go in small print or tooltips.
8. **No glows, gradients, neon or animation that loops.** The only motion is a 120–200 ms ease on hover and focus, plus the listening dot.

## 2. Colour tokens

### 2.1 Neutrals (warm grey)

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f6f6f4` | `#131312` | page |
| `--surface` | `#ffffff` | `#1b1b1a` | panels, cards, cells |
| `--subtle` | `#f0f0ed` | `#232321` | group rows, "what to do" box, count pills |
| `--hover` | `#ebebe7` | `#2a2a28` | hover fill |
| `--border` | `#e3e3df` | `#2e2e2b` | dividers (decorative, no contrast rule) |
| `--border-strong` | `#8e8e87` | `#6b6b65` | control edges that must be seen: 3.30 / 3.21 (≥ 3, SC 1.4.11) |
| `--text` | `#1d1d1b` | `#ececE8` | body: 16.88 on surface / 14.55 dark |
| `--text-2` | `#55554f` | `#a6a69f` | secondary: 7.50 / 7.04 |
| `--text-3` | `#6b6b65` | `#8e8e87` | tertiary, still AA: 5.36 on surface, 4.96 on bg / 5.23 dark |

### 2.2 Accent

| Token | Light | Dark | Measured |
|---|---|---|---|
| `--accent` | `#3451b2` | `#93a8f4` | 7.08 on surface / 7.51 dark |
| `--on-accent` | `#ffffff` | `#131312` | 7.08 / 8.10 |
| `--accent-tint` | `#eceffa` | `#1f2540` | selected row, driver bubble; text on it 14.71 / 12.69 |

### 2.3 Status

| Status | Word | Shape | Light fg / bg | Dark fg / bg | Ratio (L / D) |
|---|---|---|---|---|---|
| **Free** | "Free" | white cell, dashed outline on hover; hollow dot in badges | `#6b6b65` / `#ffffff` | `#8e8e87` / `#1b1b1a` | 5.36 / 5.23 |
| **Held** | "Held · until 10:20" | amber fill, **dashed** 1.5 px edge `#a86f0c` (4.25, dark `#c99a3e` 6.71) | `#7a4a00` / `#fdf3df` | `#f3c56b` / `#35290f` | 6.79 / 8.82 |
| **Booked** | shipment ID, or "Booked" | solid neutral fill; green dot in badges `#2b6e47` | `#1d1d1b` / `#ececE8` | `#ececE8` / `#2a2a28` | 14.25 / 12.14 |
| **Blocked** | "Blocked" + reason | 45° hatch on grey; diamond dot | `#55554f` / `#efefec` | `#a6a69f` / `#232321` | 6.51 / 6.43 |
| **Escalated** | "Urgent" | red tint, **3–4 px red left edge** `#d4574b` (3.99) | `#a8251b` / `#fcebe9` | `#f5a097` / `#3a1916` | 6.18 / 7.78 |
| Success (moments only) | "Booked ✓", "Delivered" | green tint, check icon | `#2b6e47` / `#e7f2ea` | `#6fcf97` / `#16301f` | 5.34 / 7.48 |

Past bookings use the booked style at 55% opacity. "Dock down" (OUTAGE in `/api/board`) uses the Blocked style
with the event text. A booking whose slot `note` names a dock event gets the red left edge (it needs a check).

## 3. Type

**Inter** (Google Fonts) for Latin, **Noto Sans Devanagari** for Hindi; both have tabular figures. Fallback:
`system-ui`. Devanagari line height is **1.75** (matras sit above and below), Latin 1.45.

| Token | px | Use |
|---|---|---|
| `--fs-11` | 11 | now-tag, timestamps in bubbles |
| `--fs-12` | 12 | tile footers, legends, small print |
| `--fs-13` | 13 | slot cells, queue details, nav |
| `--fs-14` | 14 | operator body (default) |
| `--fs-16` | 16 | driver body, hand-off "what to do" |
| `--fs-18` | 18 | detail strip heading |
| `--fs-20` | 20 | page title, option time on phone |
| `--fs-24` | 24 | hand-off title |
| `--fs-32` | 32 | KPI value, confirmation card digits |
| `--fs-40/56` | 40/56 | spare for wall screens |

**Stage** sets `html { font-size: clamp(16px, 1.25vw, 24px) }` and uses rem, so 1280×720 gives 16 px body and a 45 px
slot title, and 1920×1080 gives 24 px body. Weights: 400 body, 500 labels, 600 headings and IDs, 700 only for
large digits.

## 4. Space, radius, shadow, motion

- **Space (4-pt):** 4 · 8 · 12 · 16 · 24 · 32 · 48. Page gutter 24 px (16 px under 720 px). Panel padding 12×16.
- **Radius:** 6 px controls and cells · 8 px panels and tiles · 12 px cards and option buttons · 18 px chat bubbles · pill for badges. The phone frame is 28 px.
- **Shadow:** none on panels (borders only). `--shadow-1` for tiny lifts; `--shadow-2` only for floating things (toast, phone frame).
- **Motion:** `--t-fast` 120 ms, `--t-med` 200 ms, `cubic-bezier(.2,0,0,1)`. Everything is off under `prefers-reduced-motion`.
- **Sizes:** operator buttons 36 px (48 px `lg`). Driver targets 48–64 px (WCAG 2.5.5 enhanced is 44). Timeline row 56 px (72 px on wall screens). Carbon's 40 px row is the floor for tables.

## 5. Components

Each is in `calm.css` and used in a mockup. "Feeds" names the API that already supplies it.

| Component | Anatomy | States | Feeds |
|---|---|---|---|
| **Slot cell** `.slot` | line 1: shipment ID or status word (13 px/600); line 2: driver name, "until 10:20" or reason (12 px) | FREE · HELD · BOOKED · BLOCKED/OUTAGE · PAST · `.done` (ended) · `.flag` (red edge) · `.sel` (accent ring) · hover outline | `/api/board` slots + `/api/drivers` for names |
| **Timeline row** `.tl-row` | 120 px dock label (code + type · tonnes) and a track positioned by minutes; hour grid lines; past wash; now line behind the cells | default · wall (`body.tv`) | `/api/board` docks, `now` |
| **KPI tile** `.kpi` | label (13 px) · value (32 px tabular) + unit · footer (12 px, the "so what") | normal · loading skeleton | computed client-side from `/api/board` (§6) |
| **Status badge** `.badge` | dot/shape + word, 22 px pill | free · held · booked · blocked · esc · ok | any |
| **Queue item** `.qi` | title · badge · one-sentence detail · at most one action | normal · `.urgent` (red edge) · empty state | `/api/board` handoffs + slots |
| **Chat bubble** `.msg` | text · time; bot bubbles get a "Listen" chip when D8 allows speech | me · bot | `POST /api/chat` reply |
| **Option button** `.opt` | number disc · "D2 · 12:00" (20 px) · "Gate 11:50 tak" · arrow; 64 px tall | default · hover · taken | `/api/thread/{id}` `options_json` |
| **Confirmation card** `.card` | status strip (icon + words) · three facts with icons (Dock, Time, Gate) in 32 px digits · meta line · actions (56 px) | held (amber strip, Yes/No) · booked (green strip, no actions) | `/api/thread/{id}` `facts_json.held`, `state`, `appointment_id` |
| **Voice sheet** `.sheet` | listening dot · editable transcript · note · Cancel / Send | listening · hidden | `SHVoice` (unchanged) |
| **Toast** `.toast` | icon · bold line · one detail line · dismiss | ok · held · (never errors: those get the banner) | board diff between polls |
| **Notice / banner** `.notice` | icon · bold sentence · what happens next | stale (amber), one per page | `SH.Poller` status |
| **Hand-off card** `.hcard` | badges + routing line · title as a decision · "What to do" box with the one primary action · facts grid · code's reasons · timeline · record meta | urgent (red edge) · normal | `handoffs.record_json` (needs `GET /api/handoff/{id}`, see build-notes) + `/api/feasibility` |
| **Stage trace** `.trace` | rows of [tag AI / Code / Database] + one sentence; newest row tinted | 3–4 rows per step | `POST /api/chat` `trace` (D14) |

## 6. Metric sources (no number without one)

| Shown | Rule | Source |
|---|---|---|
| Arriving in the next 2 hours: **7** | distinct `shipment_id` of BOOKED or HELD slots with `now < start ≤ now + 120 min` | `/api/board` (slot_claims, holds) |
| Holds waiting for a YES: **1** | slots with `state = HELD` | `/api/board` (holds.expires_at) |
| Free slots left today: **46** of 79 | `state = FREE` and `start > now` | `/api/board` (appointment_slots, slot_claims) |
| Docks down now: **1** of 6 | distinct docks with a BLOCKED or OUTAGE slot covering `now` | `/api/board` (slot_status, dock_status_events) |
| Needs a person | rows of `handoffs` | `/api/board` handoffs |
| 79 checked · 47 fit (SHP1006, SHP1013) / 0 fit (SHP1015) | `counts` | `/api/feasibility?shipment_id=` |
| 0 double-bookings in 335 runs | `eval/results/integrity.json` | `/api/integrity` |

## 7. Light and dark

Both themes are defined in `calm.css`: system preference by default, overridden by `data-theme` on `<html>`
(the theme button stores the choice per viewer; `?theme=dark` forces it). Dark mode is not inverted: surfaces step
up in lightness (bg `#131312` → surface `#1b1b1a` → subtle `#232321`), status tints become deep and low-chroma, and
foregrounds lighten so every pair stays at or above 4.5:1 (see the tables above). The accent becomes a light indigo
`#93a8f4` with dark text on it.

## 8. Writing

Sentence case. Verbs on buttons ("Open hand-off", "Call Mohammed Salim", "Yes, book it"). One idea per sentence.
Say who acts ("Code re-checked…", "Sent to Anita Joshi"). Never say the AI decided a slot. Driver text comes in
Hinglish, Hindi or English, short sentences, digits always as `HH:MM`.
