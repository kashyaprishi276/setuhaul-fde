# Round 3 research: calm UI, customer analytics screens, standout features

**Asked by:** Aakash, 2026-11-25. **Deadline context:** demo Sat 28 Nov; scope is frozen
(STATUS.md), so every proposal needs an effort estimate (hours) and a demo-safe minimum version.
Aakash and Rishi decide what gets built. This round is research plus static mockups only.

**Aakash's feedback on the current UI (D17 "X-Ray" board + clearance card):** he does not like it.
He wants a **cleaner, calmer, simpler** design that does not look complex and does not confuse the
dock operator using it. Think plain enterprise tools that an operator uses all day without training,
not a sci-fi control room.

## Three parallel tracks (one agent each, one branch each, one output folder each)

| Track | Branch | Writes only |
|---|---|---|
| A. Calm UI design system + redesigned core screens | `research-3-ui` | `docs/ui/round3/ui/` |
| B. Customer analytics screens (ops manager / facility owner) | `research-3-analytics` | `docs/ui/round3/analytics/` |
| C. Standout features + competitor scan + rubric fit | `research-3-features` | `docs/ui/round3/features/` |

## Read first (all tracks)
CLAUDE.md · STATUS.md hand-off · `docs/brief.pdf` (rubric) · `docs/decision-register.md` (D8, D14–D18) ·
`docs/ui/research.md`, `docs/ui/research-2.md`, `docs/ui/directions.md`, `docs/ui/design-system.md` ·
`src/setuhaul/web/static/` (current board, stage, chat) · `src/setuhaul/web/app.py` (existing APIs) ·
`data/setuhaul_schema_and_seed.sql` (18 tables; the real data every screen must be backed by).

## Hard rules
- Code decides capacity; the AI only extracts, picks a tool and words replies. No screen or feature
  may imply the LLM decides a slot, a priority or a booking.
- Never show a number the data or code cannot produce. Every metric names its source table/query.
- Mockups: static HTML/CSS/vanilla JS, pinned CDN libs only, no Node build. Use realistic seed IDs
  (SHP1006, APT1008, SLOT-JAI-019, THR005 …).
- No paid API calls, no signups. Don't touch `src/`, `tests/`, `data/`, STATUS.md or the decision register.
- Cite every web source with a URL you actually opened.
- Commit on your branch, push, never merge to `main`. End commit messages with a blank line then
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
