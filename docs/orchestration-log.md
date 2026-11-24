# Orchestration log: who is building what, right now

The live board for parallel agent work. **Read this together with the STATUS.md hand-off.**
Whoever is on shift updates it each time an agent is launched, reports back, or is merged.
Plan and phases: [build-plan §6](build-plan.md#6-remaining-work-in-phases-re-planned-2026-11-24-night-aakashs-shift).

## Agent board

| # | Work | Agent | Branch | Work order | State | Next step |
|---|---|---|---|---|---|---|
| 0 | Phase 0: OpenRouter compatibility | orchestrator (no agent) | `main` | build-plan §6 phase 0 | ✅ merged (`11ae4ed`): provider setting, `LOAD_ENV`, `make accuracy`, render.yaml, D13. `make test-llm` 4/4 live | done |
| 1 | `make demo` (real-model scenario runner) | fresh, Opus | `demo-runner` | [specs/demo-spec.md](specs/demo-spec.md) | ✅ merged (`7ae29db`). Integration fix: `UsageTap` now wraps `client.messages` (OpenRouter path) | **paid run: ~84–110 calls (dry run floor 72), needs Aakash's OK** |
| 2 | P11 scheduler | fresh, Opus | `p11-scheduler` | [scheduler-spec.md](scheduler-spec.md) | ✅ merged (701 tests; `make schedule` deterministic). Review fix on `main` (`77aecc1`): a scheduler error can no longer block an escalation hand-off (rule 6). **FCFS has the lower total in 2 of 3 cases** (Jaipur 1860 vs 2145, L4 525 vs 535, L7 tie): scored dispatch keeps more promises (2 fewer missed, 3 fewer changed at Jaipur) but makes yard trucks wait. Reported honestly in readout and §8 | readout/deck framing: "the planner's weights decide; here is the trade-off" (U1, U2) |
| 3 | P9 reply-check gaps | fresh, Opus | `p9-reply-check` | [specs/p9-reply-check-spec.md](specs/p9-reply-check-spec.md) | ✅ merged (66 new tests). Follow-up on `main` (`e74b75f`): driver times allowed in resolved 24h form | accuracy rerun after any extraction prompt change |
| 4 | UI research | fresh, Opus | `ui-design` | [ui/design-brief.md](ui/design-brief.md) | ✅ `docs/ui/research.md` (`7d2f592`): 41 patterns, shortlist, 3 direction seeds. Gaps answered in brief §7 (`c32edf9`) | done |
| 5 | UI design (3 directions → final) | fresh, Opus | `ui-design` | [ui/design-brief.md](ui/design-brief.md) | ✅ done (`34b930f`), merged to `main`; superseded as the build target by D17 (E + D card, keeps B's palette and components): A Control Room, **B Two Desks (recommended)**, C Gate Pass; `final/`, `design-system.md`, `handoff.md`; headless-Chrome checked. Asks for `GET /api/handoff/{id}` (needs Aakash's OK) | pick a direction → merge docs → fresh Opus build agent from `docs/ui/handoff.md` → `fly deploy --ha=false` |
| 6 | UI round 2 + voice/languages research | fresh, Opus | `ui-research-2` | [specs/ui-round2-research-spec.md](specs/ui-round2-research-spec.md) | ✅ done (`aca91ac`, `docs/ui/research-2.md`), merged to `main` (docs only). Rishi picked **E X-Ray + D's phone clearance card** (D17); voice scope agreed (I3 revised) | voice spec + UI build spec → fresh Opus build agents |
| 7 | Voice in/out (`voice.js`, `input_mode` in trace, `/voice-check`) | fresh, Opus | `voice` | [specs/voice-spec.md](specs/voice-spec.md) | ✅ merged (`6bd1443`): `SHVoice` per spec, `input_mode` in trace, `/voice-check`, D18; 733 tests, integrity 335/0 after merge. Pending: 10-min laptop check on `/voice-check` (real mic/speaker; `HINGLISH_TTS` flip?) | laptop check, then wire-up review when #8 lands |
| 8 | UI build: D17 X-Ray lens + clearance card + race hero + attract loop, on round-1 B | fresh, Opus | `ui-build` | [specs/ui-build-spec.md](specs/ui-build-spec.md) + [ui/handoff.md](ui/handoff.md) | ✅ merged (`45fffe7`): all 8 D17 deltas + handoff §3.2–3.4 (§3.5 `/api/handoff` left on fallback); 760 tests, integrity 335/0, scenarios 6/6; local smoke of every page and read-only endpoint passed; screenshots in `docs/ui/build-screens/` | `fly deploy --ha=false` + smoke tests (needs Fly token) |

**File ownership (so parallel branches merge cleanly):**
- #0: `agent/anthropic_llm.py`, `tests/conversation/test_anthropic_llm.py`, `config.py`, `Makefile` (`LOAD_ENV`, `test-llm`), `render.yaml`, `.env.example`
- #1: `src/setuhaul/demo.py`, `tests/conversation/test_demo.py`, Makefile `demo` target
- #2: `scheduling/`, `tools` propose_sequence, `agent/state.py`, prompts **tool definitions**, Makefile `schedule`, decision register §8
- #3: `agent/replies.py`, prompts **`WORD_SYSTEM` only**, `tests/conversation/test_replies_p9.py`, decision register D8
- #4/#5: `docs/ui/**` only
- #7: `static/js/voice.js`, `static/voice-check.html`, `tests/js/`, voice tests; `app.py` `ChatIn` + `handle_message` call + `/voice-check`; `loop.py` `input_mode` pass-through + trace line; D18, D14 shape
- #8: rest of `web/static/`, `web/board.py`, feasibility view, `app.py` routes + `/static`, `Dockerfile` COPY, UI tests, D17 evidence. Shared: `app.py` (separate regions; merge #7 first)

Expected merge friction: `Makefile` (three targets) and `docs/decision-register.md` (different
sections). Resolve by keeping both sides.

**Merge order:** #0 → #3 → #1 → #2 (each: review the diff against its spec, `make test && make lint`
on the merged result, push). UI branch merges docs only, any time.

## Findings so far (2026-11-24, Aakash's shift)

- **OpenRouter probe** (2 requests; the first was rejected at validation, so it used no tokens):
  OpenRouter's Anthropic-compatible endpoint rejects `fallbacks="default"` (it wants an array) and
  doesn't need the `server-side-fallback` beta. With both removed, extraction works: `effort` and
  JSON-schema output are accepted, 1,848 in / 152 out tokens, correct facts for SHP1006
  ("Traffic after Shahpura. Reaching around 11:20. Any slot after 12?").
- Both `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` are set in `.env`; the SDK warns and uses
  `ANTHROPIC_API_KEY`. Harmless; one of them can be removed.
- Nothing loaded `.env` before: `make test-llm` silently skipped its 4 live tests. Fixed in #0.
- `make demo` was a placeholder ("not implemented yet"), despite the old hand-off listing it.
- No per-turn tool log exists (`idempotency` stores keys + result JSON only). The UI "why" panel
  would need a small read-only addition to `/api/chat`; still an open decision for Aakash.
- Scope is frozen: no new features (I1 hourly check-in rejected again, 2026-11-24). The product
  stands out through the UI instead.

- **Real-model results (OpenRouter, `anthropic/claude-opus-5.5`):** `make test-llm` 4/4 pass
  (incl. Hinglish "dedh ghanta" = 90). Extraction accuracy run (36 msgs, `eval/results/multilingual.json`):
  **96.0% raw** (en 96.6, hi 96.6, hinglish 94.8). 5 of the 7 misses were 12h strings ("06:30" for
  18:30) that the prompt *asks* for and code resolves. The scorer now compares times as code resolves
  them, plus `raw_accuracy`. An offline re-score of the same run gives **98.9%** (en 100, hi 98.3,
  hinglish 98.3). It's exact, because the gold labels get the same resolution. The one real miss is `vague_time` on
  "paune ek baje tak" (MSG018 hi + hinglish). Not tuned: we don't tune against the test set.
- **Integrity re-run after the scheduler merge:** 335 races, 0 conflicts (`eval/results/integrity.json`, 2026-11-24 12:00).
- **Live demo run 1** (`eval/results/demo-run1/`): **2/6 scenarios on outcomes** (L1, L6), and 0 invariant,
  reply-check, template or LLM failures. Main cause: the real model passed no shipment hint, so
  DRV006/DRV007 were asked "which shipment?" (broke L3 t2, L4, L5). Fixed by D15 (code narrows from
  words + ETA), plus prompt rules ("reach the gate by", no pronouns, load type as hint). L2 t1/t6:
  the model searched straight away on "late by one hour" (allowed by the guard, LOW-confidence ETA)
  where the script asked first. That's a valid choice, reported as an expectation mismatch, not changed.
- **Live demo run 2** (`eval/results/demo-run2/`, after D15 + prompt fixes): **4/6 on outcomes**
  (L1, L3, L4 race, L6), 0 invariant and 0 LLM failures; wording now says "reach the gate by" and uses no
  pronouns. Remaining: (a) L2 t1/t6 and L5 t5: the model takes a valid shorter path (searches at once on a
  vague delay; re-searches after a hold expires) where the script expected a pause in IDENTIFIED. These
  are expectation mismatches, left as they are. (b) L5 t4: one D8 false positive (code-supplied report_by
  rejected → template). Fixed after the run (D8 row). **Phase 1 closed** with run 2 as the reported number.
- **Deployed (Phase 3, D16):** https://setuhaul-fde-demo.fly.dev on Fly.io (Singapore, exactly 1 machine,
  always on). The local Docker check passed first. Live smoke tests passed: race → one booking, loser told
  why plus new options; L6 → urgent hand-off on the board. The passcode is in `var/demo-passcode.txt` on
  Aakash's laptop (git-ignored); share it out of band. Redeploy: `fly deploy --ha=false`.
- **Per-turn trace built** (approved by Aakash): `/api/chat` returns `trace` (D14, `fb84e98`): model
  picks vs code decisions, outcome, lost race, reply check. The design agent got the exact shape.

- **Live smoke tests after the D17 + voice deploy** (2026-11-24, `969a62b`): race DRV006/SHP1006 vs DRV013/SHP1013,
  both picked at the same moment → SHP1006 HELD then CONFIRMED on D2 12:00 (SLOT-JAI-019); the board shows ONE booking.
  DRV013's option was D2 11:00 (needs SLOT-JAI-018 + 019) → TAKEN_BY_OTHER + 3 new options. DRV006 wrote Hinglish and got
  Hinglish replies, all D8 `passed`. L6 DRV015/SHP1015 → PERISHABLE_URGENT, URGENT, DELIVERED to the shift manager. Demo reset after.
  Note: `trace.lost.slot_id` names the option's first slot (018), not the contested one (019); the stage works around it (D17 build report).

## Paid-call ledger (real model, via OpenRouter)

| When | What | Calls | Approved by |
|---|---|---|---|
| 2026-11-24 | Phase 0 probe | 2 requests (1 billed) | Aakash |
| 2026-11-24 | `make test-llm` | 4 | Aakash |
| 2026-11-24 | `make accuracy` (baseline) | 36 | Aakash |
| 2026-11-24 | `make demo` run 1 | 70 (~97k tokens) | Aakash |
| 2026-11-24 | `make demo` run 2 | 85 (~124k tokens) | Aakash |
| 2026-11-24 | Local container check + live smoke tests | ~4 + ~24 | Aakash |
| 2026-11-24 | Live smoke tests after the D17 + voice deploy (6 driver messages, ~2–3 calls each) | ~15 (approved ≤24) | Rishi |
