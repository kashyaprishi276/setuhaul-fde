# Round 3 hand-over (for Rishi, or the next Claude session)

**State on 2026-11-25 evening (Aakash's shift):** Aakash approved the round 3 build. The spec is
[round3-build-spec.md](round3-build-spec.md). Decisions D19–D22 are in the register, marked *Pending*.
Four agents were started, each on its own branch from `main` at `aa72ed0`:

| WP | Branch | What | Owner after hand-off |
|---|---|---|---|
| WP1 | `build-calm-ui` | Calm UI port (board, stage, chat) | Rishi |
| WP2 | `build-analytics` | `/analytics`: Overview + Integrity | Rishi |
| WP3 | `build-lab` | `/lab`: "Break it yourself" race on a throwaway DB copy | backend |
| WP4 | `build-timeline-whatif` | `/timeline` + `/whatif` (`/api/feasibility?eta=`) | backend |

## How to continue
1. `git fetch && git branch -r | grep build-` to see which branches were pushed and how far each got
   (each pushes a checkpoint first; read `git log origin/<branch>`).
2. Review each branch against its WP in the spec: tests first, read-only proofs (row counts), no LLM call,
   no write to the demo DB (WP3), `make test && make lint` green, screenshots in `docs/ui/build-screens/round3/`.
3. Merge order: **WP2, WP4, WP3, then WP1 last** (WP1 restyles shared pages and adds the nav that links the
   others). The only expected conflict is the one-line `register_*` calls in `web/app.py`; keep all of them.
4. After each merge: `make test && make lint && make scenarios`, push. Update the D19–D22 *Evidence* column
   with the real test names and screenshots, and drop the word *Pending*.
5. Deploy with `fly deploy --ha=false` (never 2 machines), then check `/healthz`, `/board`, `/analytics`, `/lab`
   (run 10 drivers once and confirm Booked 1 · Conflicts 0 and that `/board` didn't change), `/whatif`, `/timeline`.
6. If something isn't ready by **Sat 15:00 code freeze**, don't merge it; mention it in the deck as roadmap.
   Cut order if late: WP3 control arm → WP1 checkpoint 2 (keep checkpoint 1) → WP4 what-if.
7. Update the STATUS hand-off, the session log and the "In progress" row in the same commit as the work.
