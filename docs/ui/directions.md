# UI directions: three ways to make the backend visible

**Status:** design row of [design-brief.md §5](design-brief.md), 2026-11-24, by the design agent. Evidence base:
[research.md](research.md) (pattern IDs like C2 or D1 refer to it). **Recommendation: Direction B, "Two Desks".**

## How to look at them

Every mockup is static HTML that opens from `file://`. There is no server: each page has an in-page mock
(`src/core.js`, section 2) that answers the same URLs as `src/setuhaul/web/app.py`, with the same JSON. That
includes the D14 per-turn `trace` that `/api/chat` already returns on `main` (fb84e98). The mock uses the
real Jaipur rows that `/api/board` returns at **10:15 on 4 Aug 2026**: 79 slots on D1–D6, and the real
blocked D3 (leveller) and D5 (refrigeration maintenance) slots. Its scripted replies match the recorded transcripts word for
word (L1 THR011/SHP1017/DRV001, L4 DRV006/SHP1006 vs DRV013/SHP1013 on D2 12:00 `SLOT-JAI-019`,
L6 DRV015/SHP1015 → Anita Joshi, URGENT).

| Direction | Board | Chat | Stage |
|---|---|---|---|
| A · Control Room | [board](mockups/direction-a/board.html) | [chat](mockups/direction-a/chat.html) | [stage](mockups/direction-a/stage.html) |
| B · Two Desks (recommended) | [board](mockups/direction-b/board.html) | [chat](mockups/direction-b/chat.html) | [stage](mockups/direction-b/stage.html) |
| C · Gate Pass | [board](mockups/direction-c/board.html) | [chat](mockups/direction-c/chat.html) | [stage](mockups/direction-c/stage.html) |

**Click-through on any stage:** ① both drivers report their delay, ② both pick option 1 at the same moment
(one gets HELD with a TTL ring, the other bounces with `TAKEN_BY_OTHER · another truck just took it` and
three new options), ③ the winner says YES (BOOKED, and the old slot is freed), ④ phone B becomes DRV015 and
gets the urgent reefer hand-off. The dashed **MOCK** tab on the left edge of every page is reviewer tooling,
not product. It moves the clock forward (+1 or +4 min, so you can watch a hold expire) and switches on each
failure from brief §7.5: API down, stale board, 401, 429 and LLM unavailable.

All three directions share one data layer, and each one keeps to the slide rule (no maps, no check-in, no mic,
nothing AI-chosen on a slot):
- a keyed slot renderer (B2)
- server-driven TTL rings that never flip a slot on their own (F2)
- "shown, not held" outlines (B1)
- the hand-off record (H1)
- an integrity card labelled "test run, not live" (D5)

They differ in how they make the model/code boundary visible, and in their layout, type and shape.

---

## A · Control Room

*Dispatch software a coordinator would trust at 3 a.m.*

A light cool-grey console in one type family (IBM Plex Sans + Mono), with hairline grids, 0 px radii and a
black header with an amber demo clock. The **board** is a full-width docks × hours timeline (A1, A3), with
remaining-day counts per dock (A5) and background textures for blocked slots (A2). Under it sit three panes:

- a departure-board **Arrivals** table (F6), joining `/api/drivers` to `/api/board` with caps status words
  (BOOKED, HELD, ESCALATED, SHOWN)
- a **slot-change log**, built only from board diffs
- the hand-off cards and the integrity verdict

The model/code split is a **WHO column in a terminal log** (C2 in log form, C3 rows): `≈ model` lines in
italic violet (facts, tool picks) and `■ code` lines in bold black (ran/REFUSED, lost, outcome, reply check).
The stage puts the board zoomed to 10:00–15:00 across the top, with the two phones and the log below.

**Rubric fit:** strongest on **FR** (it looks like real ops tooling, F5) and **CI** (density, counts,
diff log). **DD** is legible, but only if the judge reads the log. The boundary is a column, not a shape, so
it doesn't land in a 10-second glance. Risk: it reads as competent but familiar, and it's the closest of the
three to a generic "ops dashboard".

## B · Two Desks (recommended)

*The boundary is the brand.*

Everything lives on one of two desks:

- **Words desk:** warm paper, rounded, Mukta (Latin and Devanagari designed together, E5). It holds what the
  model touches: the driver's text, the extracted facts and the reply wording.
- **Ledger desk:** cold, ruled, square, IBM Plex Mono numbers. It holds what code and the database decide:
  slots, holds, checks and hand-off records.

Where the desks meet there is a dashed **seam**, and the seam is the trace (C2). It has two physical lanes,
"Model · words only" and "Code · decides". Each step sits in its lane and touches the seam, and the turn
zig-zags across it:

1. The model reads the message (LLM chips, C4/C5).
2. Code shows what it already knows (DB chips, and the state).
3. The model picks a tool.
4. Code runs it or refuses it, and the outcome is stamped. The loser's `TAKEN_BY_OTHER · re-checked at
   commit` appears first.
5. The model words the reply.
6. Code runs the reply check.

A code fact can't appear in the model lane, by construction. The **board** is entirely Ledger, with the
caption "Nothing on this board was written by the model". The **chat** is a phone on the Words desk, with
presenter tooling on the left (dashed, monospaced, §7.4) and the seam on the right. At 360 px, only the phone
remains. The **stage** reads left to right in the same order the data flows: the two phones (Words) → the
seam (trace) → the ledger (board zoomed to 11:00–14:00, the race replay strip D1, the hand-off card and the
proof).

**Rubric fit:** it is the only direction where **FR** and **DD** ("code decides capacity; the LLM only reads
and writes words") are visible *before* anyone explains them. The layout is the argument. **CI**: the keyed
board, the TTL ring, "shown, not held", and a race strip that shows one commit and one bounce. **CD**: the
phone follows the WhatsApp limits (max three reply buttons, E1), uses numbered options (E2), mirrors the
driver's language (E3), shows a boarding-pass confirmation with DOCK and GATE BY as primary fields (E4),
labels its working state honestly (C7), and has no mic (E6). **FE**: every failure has a designed state
(below), and the incident card's first line is "Next step for the coordinator" (H1/H2).

## C · Gate Pass

*Tickets on a rail.*

Ink on cream, heavy condensed numerals (Archivo Narrow), Space Mono and Mukta. A dock is a **rail of
tickets**, aligned to half-hour columns:

- open = a dashed perforated outline
- shown = dotted violet, "shown · not held"
- HELD = a torn-edge stub with a hatch and a draining ring
- BOOKED = a solid pass with notches and a BOOKED stamp
- blocked = struck through and stamped VOID

The phone's options are big ticket stubs (`1 · 13:00 · D1 · gate 12:50`). The confirmation is a dominant
pass (E4). The trace is a **two-column receipt**, "Model wrote" in italic violet and "Code stamped" in mono
with a red stamp. The stage centrepiece is a **turnstile**: two tickets reach one gate, one is stamped HELD
and moves through, and the other is knocked back with a reason slip. The rail is zoomed to 11:00–14:00 under
the phones.

**Rubric fit:** the most memorable on a projector and the most legible for drivers (**CD**, big numerals),
and the race picture is instantly clear (**CI**). Weaker on **FR** and **DD**: the ticket metaphor
dramatises the race but says less about *who decided*, and stamps on everything can tip into gimmick, as
research.md warned. It needs restraint we'd have to keep up under time pressure.

---

## Why B

1. **It answers the judges' first question without words.** Research found that no competing AI demo
   shows *where the AI stops* ("What everyone else's demo looks like"). B makes that boundary the layout. A
   puts it in a log column, and C in a receipt.
2. **It's honest by construction.** The seam renders D14's split exactly: `facts` and each step's `tool` in
   the model lane, and `verdict`, `result`, `outcome`, `lost` and `reply_check` in the code lane. If the
   trace is missing, it shows a labelled degraded state rather than inventing steps.
3. **It costs the least extra to build.** It needs one CSS token file, three small modules (board, phone,
   trace) and no library. It reuses the existing endpoints plus three read-only additions (handoff.md §API).
4. **It borrows the best of the others.** From C: the boarding-pass card and ticket-weight numerals on the
   phone. From A: per-dock counts, the departure-board legibility and the terminal grammar for reply-check
   lines.

## Failure states (brief §7.5), as built in final/

| Failure | Board | Chat (phone + seam) | Stage |
|---|---|---|---|
| API down | amber "Board is stale / Can't reach the service" banner with last-good demo time; lanes desaturated and marked STALE; clock freezes with "?" | driver bubble dashed red with "Not delivered. Tap to retry" (resends the same `client_msg_id`); red banner explains nothing changed | same banner on the ledger column |
| Stale board | same banner after 2 failed polls or 6 s; "updated N s ago" turns red | — | ledger banner and STALE tag |
| 401 mid-demo | modal "Demo pass expired … nothing was changed" → `login.html?expired=1`, which explains it | same modal; the last message is marked not processed | same modal |
| 429 turn cap | — | composer locked with "This demo session has used its message allowance. Press Reset demo…" (server's own text) | both phones lock |
| LLM unavailable | the hand-off appears (LLM_FAILURE, recommended action: reply yourself) | escalation bubble "Handed to a person" with the template reply; seam shows "✕ model unavailable" in the model lane and "▣ fixed template used" in the reply check | same, on that phone |
