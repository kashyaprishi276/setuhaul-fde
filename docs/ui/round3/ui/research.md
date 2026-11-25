# Round 3 · Track A: a calm UI for SetuHaul

**Asked by:** Aakash, 2026-11-25. **Branch:** `research-3-ui`. **Scope:** research and static mockups only.
Nothing in `src/`, `tests/`, `data/`, STATUS.md or the decision register was touched.

**The brief in one line:** the D17 "X-Ray" board, the stage and the phone clearance card look complex. Aakash
wants something **clean, calm, simple and professional** that a dock operator can use all day without training.

**Recommendation:** **Direction A, "Calm timeline".** Mockups: [index.html](index.html). Tokens and components:
[design-system.md](design-system.md). Porting plan and hours: [build-notes.md](build-notes.md).

---

## 1. Honest critique of the current UI

I read `src/setuhaul/web/static/{board,stage,chat}.html`, `tokens.css`, `xray.css` and `js/board.js`, and looked at
the D17 build screenshots in `docs/ui/build-screens/` (board X-Ray 1280, stage race 1280×720, chat held 360).
The data model under the UI is good: every cell is server truth, held is never shown as booked, stale and 401
states exist, and voice cannot send by itself. The problem is how it is shown, not what is shown.

### 1.1 Board (`/board`)

| # | What you see | Why it confuses an operator |
|---|---|---|
| B1 | The loudest thing on the page is the clock: 28 px orange mono `10:15:23`, with `updated 1 s ago · every 2 s` beside it. | The clock is the least actionable item on the screen, yet it gets the accent colour and the largest type. The eye lands on the wrong thing first. |
| B2 | Under the title, 20 truck chips in five rows (`SHP1017 DRV001 · STANDARD`, …) under the label "X-Ray a truck". | That is about 200 px of IDs before the operator sees one dock. It is a demo and inspection tool, not an operator task, so it is pure noise all day. |
| B3 | A verdict line: `Code checked 79 slots for SHP1006: 47 fit · 21 refused · 11 past` and then `12 SLOT_ALREADY_STARTED 10 SLOT_TAKEN 9 NEXT_SLOT_UNAVAILABLE …` | These are enum names. They are right for engineers and judges, but an operator has to translate them. |
| B4 | Each cell can carry a glyph (○ ◔ ● ⊘ ⚠), a word, a fill, a hatch, a 2 px blue lens border, a numbered rank disc, a TTL ring, a glow and a dashed approval outline. | About eight visual encodings at once. With the lens on, **free** cells get the heaviest outline, so the most common and least urgent state is the loudest. |
| B5 | Monospace almost everywhere: uppercase, letter-spaced headings (`HAND-OFFS`, `PROOF`, `DOCK`) and mono IDs. | It reads like a terminal. Mono is only needed where digits must line up; Inter's tabular figures do that in a normal font. |
| B6 | A permanent "Proof" panel listing five test-run types, and the note "Ledger desk: everything here comes from the database. Nothing on this board was written by the model." | Both explain the architecture to the operator. They belong on the stage and in the deck, not on the operator's working screen. |
| B7 | Two palettes ("Words" warm paper and "Ledger" cold blue) plus phone A purple, phone B teal, orange "now", blue "code", rust "model", green, amber, red. | More than ten hues. When everything is coloured, colour stops meaning anything, including status. |
| B8 | Past bookings (SHP1003, SHP1004) are dark grey filled blocks. | They have the same weight as live bookings, so the past competes with the next two hours. |

### 1.2 Stage (`/stage`)

| # | What you see | Why it confuses |
|---|---|---|
| S1 | At 1280×720: two phones, a dashed "words → code" column, a lensed board, a race caption, hand-offs and proof. Six regions. | A projector audience needs one place to look. Here the eye has no landing point, and the race, the point of the demo, is a small cell in the middle. |
| S2 | SVG wires from reply words to cells; the race cell has purple and teal side bars plus a 9 px black ring. | It looks like a circuit diagram. It explains the mechanism well to someone already close to the screen, and not at all from the back row. |
| S3 | 11–13 px uppercase mono labels (`MODEL READ`, `CODE DECIDED`, `DRIVER SAID`). | Below the 18 pt minimum that projector guides give for body text (see §2.6). |
| S4 | Race caption: "1 slot · 1 claim row · unique index → the second write is refused". | Accurate, but database jargon. A plain sentence says the same thing. |
| S5 | The presenter's buttons `① both report delay … ④ B → DRV015 reefer` sit in the audience's view. | Stage machinery shown as content. |

### 1.3 Phone (`/chat`)

| # | What you see | Why it confuses a driver |
|---|---|---|
| P1 | The clearance card has a dashed amber border, a header `HELD · NOT BOOKED YET`, 40 px mono digits, a conic TTL ring with `4:56`, then "Reply YES to confirm", then a bubble repeating it, then two buttons below. | The same instruction appears three times, and a ticking ring adds urgency the driver cannot act on while driving. |
| P2 | Options arrive as a text list in a bubble ("1) Dock D2 at 11:00, reach the gate by 11:00 …") and again as small buttons `1 D1 13:00`. | The driver has to match the buttons back to the text. For a low-literacy reader, the text list is the hard part. |
| P3 | A voice row with a language `<select>` and a `🔈 on` toggle sits above the messages. | Settings take space in the driver's main path. |
| P4 | Labels like `GATE BY` and `UNLOAD` are 11 px uppercase mono. | Small, all-caps and English-only: the hardest kind of text for this user. |
| P5 | On desktop, `/chat` has three columns: presenter tools, phone, and the "seam" trace. | Fine for the demo, but it is not what a driver sees, and it blurs the two audiences. |

### 1.4 Keep

The `/api/board` data and the keyed renderer, "showing is not holding", the hold-is-not-a-booking wording, the stale
and 401 states, the D8 reply check, the voice safety rules (D18), Devanagari line height, the recorded replay
badge, and the integrity numbers. The redesign changes the presentation and keeps the behaviour.

---

## 2. What calm, professional tools do (sources I opened)

### 2.1 Calm enterprise UIs, 2024–26

- **Linear, "A calmer interface for a product in motion" (12 Mar 2026).** Navigation is dimmed so the work area
  leads: *"Don't compete for attention you haven't earned."* Fewer, softer borders: *"Structure should be felt not
  seen."* Fewer, smaller icons, and no decorative coloured backgrounds. The palette moved to a warmer, less
  saturated grey (too warm looked "muddy"). <https://linear.app/now/behind-the-latest-design-refresh>
- **Linear, "How we redesigned the Linear UI" (2024).** Reduce visual noise in the sidebar, tabs, headers and panels.
  Limit how much the accent colour feeds the neutrals, for a "more neutral and timeless" look. Themes come from
  three inputs (base, accent, contrast) in LCH. <https://linear.app/now/how-we-redesigned-the-linear-ui>
- **Shortcut, "Designing a calmer, clearer, faster Shortcut" (2025).** Colour must be functional, not decorative.
  One visual language. More breathing room. Judge by daily use. Test dark-mode contrast across devices.
  <https://shortcut.com/blog/designing-a-calmer-clearer-faster-shortcut>
- **Vercel Geist colours.** Ten-step scales with fixed jobs: 100–300 backgrounds, 400–600 borders, 700–800 strong
  fills, 900–1000 text. Grey is the default for text, fills and borders. <https://vercel.com/geist/colors>
- **Vercel dashboard redesign.** The overview leads with the "two most important aspects" of a project and puts
  deployment status in the browser tab title. <https://vercel.com/blog/dashboard-redesign>
- **Stripe, accessible colour systems.** Scales are built for contrast (4.5:1 small text, 3:1 large). Badge colours
  moved one step darker in both background and text so every badge passes. <https://stripe.com/blog/accessible-color-systems>
- **Plain, "What we learned unshipping".** A product is "a curation of your greatest hits": "cut, prune, and
  simplify". <https://www.plain.com/blog/unshipping-why-we-remove-features>

### 2.2 Data-dense pages

- **IBM Carbon, dashboards.** Rank data by importance: the most important item gets the highest contrast, the most
  space and the top-left position. Keep metrics few, keep colours consistent per data set, and use white space to
  group. <https://carbondesignsystem.com/data-visualization/dashboards/>
- **IBM Carbon, data table.** Row heights 24 / 32 / 40 / 48 / 64 px, 40 the default. Use one size throughout. Keep
  the toolbar to five actions. <https://carbondesignsystem.com/components/data-table/usage/>
- **MDN, `font-variant-numeric: tabular-nums`.** Every digit has the same width, so columns and changing times line
  up and do not jitter. <https://developer.mozilla.org/en-US/docs/Web/CSS/font-variant-numeric>

### 2.3 Status, colour and notices

- **Atlassian lozenge.** Semantic colours are only for shared meaning (status, risk). Labels are short and in
  sentence case. Filled icons are used sparingly so critical states stand out. <https://atlassian.design/components/lozenge/usage>
- **GOV.UK notification banner.** At most one banner per page; combine messages or show only the most important.
  Success needs a text heading, not colour alone. <https://design-system.service.gov.uk/components/notification-banner/>
- **GOV.UK colour.** Text and controls meet WCAG 2.2 AA. The focus colour is used only for focus.
  <https://design-system.service.gov.uk/styles/colour/>
- **NN/g, indicators vs notifications.** Status indicators belong next to the thing they describe. Toasts suit
  passive updates and are "a bad way to implement an error message". <https://www.nngroup.com/articles/indicators-validations-notifications/>
- **WCAG 1.4.1 Use of Color.** Colour must never be the only cue. <https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html>
- **WCAG 1.4.3 Contrast.** 4.5:1 for text, 3:1 for large text (24 px, or 18.5 px bold). <https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html>

### 2.4 Logistics tools

- **Opendock.** Search results for the product (vendor docs and reviews) describe the **Grid View** of docks by time
  as the main operational page. The migration page I opened offers a "T.V. mode for easy visibility in the
  warehouse". <https://lp.opendock.com/migration>. The Loadsmart help article on customising grid tiles returned 403,
  so I did not use it.
- **Uber Freight carrier app.** Built around one decision: "instant load bookings" with "upfront, real-time
  visibility into linehaul and fuel rates" before booking. <https://www.uberfreight.com/carriers/>
- **project44.** Exceptions are described as "standardized and customizable exceptions to identify at-risk
  shipments and enable swift action": an exceptions list, not a wall of data. <https://www.project44.com/platform/>
- **Tried, nothing usable:** the FourKites dock and yard page returned 404. The Samsara and Flexport blogs had no
  design posts. Shopify Polaris colour pages now redirect to the API docs, which have no colour guidance. **Not
  opened** (no time): Attio, Height, Retool apps.

### 2.5 Drivers: low literacy, many languages, phone

- **NN/g, writing for lower-literacy users.** Use one column, put the main point first, and avoid moving or changing
  text. In their case study, task success went from 46% to 82% after a rewrite. <https://www.nngroup.com/articles/writing-for-lower-literacy-users/>
- **NN/g, icon usability.** Labels should be visible at all times; only a few icons are universal. "A word is worth
  a thousand pictures." <https://www.nngroup.com/articles/icon-usability/>
- **Google Next Billion Users, voice playbook.** Use "simple icons (not '50s-style microphones)", reachable in "no
  more than one tap". Break output into short sentences. Support people who switch languages mid-sentence.
  <https://blog.google/technology/next-billion-users/voice-users-playbook/>
- **WCAG 2.5.8 and 2.5.5, target size.** 24×24 px minimum, 44×44 px enhanced. <https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html>

### 2.6 Projector legibility

- University of Waterloo presentation guide: 18 pt for the smallest points on a slide; "Fonts which are too small
  cannot be read." <https://ece.uwaterloo.ca/~dwharder/Presentations/Guidelines/VisualAids/TextFormat/Size/>.
  At 1280×720 that means about 16 px CSS minimum on screen, more for anything the back row must read.

### 2.7 What this adds up to (the principles the mockups follow)

1. **One accent, used only for actions, selection, focus and "now".** Everything else is warm grey (Linear, Shortcut, Geist).
2. **Colour means status, and only status.** Each status also has a word and a shape (WCAG 1.4.1, Atlassian).
3. **The calmest state is the most common one.** Free is a quiet empty cell. Held (needs a YES) and Urgent (needs a person) are the only tinted states.
4. **One primary button per screen.** Board: *Open hand-off*. Hand-off: *Call the driver*. Phone: the current step (*pick an option*, then *Yes, book it*). Stage: none (the presenter uses the arrow keys).
5. **Numbers in tabular figures in the normal font.** No monospace except code names in small print.
6. **Explain the architecture on the stage, not on the board.** The operator gets plain sentences, and enum names go in a tooltip or small print.
7. **Times, not timers.** "Held until 10:20" beats a ticking ring, for operators and drivers alike.
8. **Projector type is at least 16 px at 720p, and scales with the screen.**
9. **States are designed, not left over:** loading skeleton, "nothing needs you", connection lost (one banner), toast for success only.

---

## 3. Two calm directions

Both use the same tokens ([design-system.md](design-system.md)). They differ in what the operator's main screen is.

### Direction A · "Calm timeline" (recommended) → [operator-board.html](operator-board.html)

Docks down the side, hours across (09:00–18:00 by default, "Full day" for 06:00–22:00). Four KPI tiles on top. A short
**Needs attention** list on the right, grouped into "Needs a person" and "Watch". Clicking a slot opens one detail
strip under the board.

- **Cells:** free is white with the word "Free"; booked is a neutral grey fill with the shipment ID and driver name;
  held is amber with a dashed edge and "until 10:20"; blocked is hatched grey with the reason. Bookings that are
  over or past are faded. A booking on a dock that is down gets a thin red edge (SHP1005 on D3, from the slot `note`).
- **Now:** a 2 px indigo line, with the time as a tag in the hour header.
- **Why A:** it is the picture dock schedulers already use (Opendock's main page is a docks × time grid), so it
  needs no training. The race and holds are visible in place. It reuses the keyed renderer in `js/board.js`, so it
  is the cheaper port. It also works as a wall screen (`?tv=1`).
- **Cost:** a grid has more pixels than a list, so it needs discipline (no glyphs, no rings, no glow) to stay calm.

### Direction B · "Quiet ledger" → [operator-board-alt.html](operator-board-alt.html)

One table of today's appointments sorted by time and grouped: Needs a person → Now and next 2 hours → Later today →
Done. A one-line summary sentence replaces the KPI tiles. A small "Free capacity" table shows each dock's next free
slot and how many are left.

- **Why B:** it is the calmest and easiest to read (Carbon rows, a Linear-style list) and the best fit for a phone.
- **Cost:** free capacity and contention are hard to see. The race on SLOT-JAI-019 becomes a row that changes state,
  which is a weak picture for the capacity-integrity rubric item. It also needs a new list renderer.

### Recommendation

**Choose A, and borrow B's grouped list for the right-hand queue** (already in the mockup). A answers the operator's
question ("what is happening at each dock, and what needs me?") in one look. It keeps the race visible for the
judges and costs less to build. B stays available as a list view later, or as the phone layout of the board.

---

## 4. What changes, screen by screen

| Screen | Old | New |
|---|---|---|
| Board | 20 truck chips, enum checklist, glyph cells, proof panel, orange clock | 4 KPI tiles, quiet grid, attention list, one detail strip; X-Ray moves behind `?lens=1` for demos |
| Stage | 6 regions, wires, 11 px mono labels | 3 columns: phone A · the one slot + a 3-line trace · phone B. Each line tagged AI, Code or Database. 16–24 px |
| Phone | Text list plus small buttons, card with dashed border and ring, voice row on top | Options as large buttons (dock · time, gate time underneath). One card per step. A 56 px mic labelled "Bolein", which fills the box and never sends by itself |
| Hand-off | Collapsed card in the sidebar | One page: what to do (with a call button) first, then facts, then code's reasons and the timeline |

Every number in the mockups comes from the seed or from code run on it: `/api/board` and `/api/drivers` dumped at
10:15 (`seed-board.js`), and `feasibility_view.lens` run on a scratch copy (SHP1006 and SHP1013: 79 checked, 47 fit;
SHP1015: 0 fit, REEFER_REQUIRED 56, SLOT_ALREADY_STARTED 51, DOCK_UNAVAILABLE 12). The escalation reply text and the
recommended action are copied from `agent/replies.py` and `escalation.py`. The integrity figure (335 runs, 0
conflicts) comes from `eval/results/integrity.json` as reported in STATUS.md.
