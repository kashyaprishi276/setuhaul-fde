# Orchestration log: who is building what, right now

The live board for parallel agent work. **Read this together with the STATUS.md hand-off.**
Whoever is on shift updates it each time an agent is launched, reports back, or is merged.
Plan and phases: [build-plan §6](build-plan.md#6-remaining-work-in-phases-re-planned-2026-11-24-night-aakashs-shift).

## Agent board

| # | Work | Agent | Branch | Work order | State | Next step |
|---|---|---|---|---|---|---|
| 0 | Phase 0: OpenRouter compatibility | orchestrator (no agent) | `main` | build-plan §6 phase 0 | ✅ code done on `main` (587 tests): provider setting, `.env` loading (`LOAD_ENV`), `make accuracy`, render.yaml, D13 | paid runs: `make test-llm` (~4 calls), `make accuracy` (36), each needs Aakash's OK |
| 1 | `make demo` (real-model scenario runner) | fresh, Opus | `demo-runner` | [specs/demo-spec.md](specs/demo-spec.md) | 🟡 launched 2026-11-24 | review → merge → paid run (~72 calls, needs Aakash's OK) |
| 2 | P11 scheduler | fresh, Opus | `p11-scheduler` | [scheduler-spec.md](scheduler-spec.md) | 🟡 launched 2026-11-24 | review → merge → `make schedule` → readout row |
| 3 | P9 reply-check gaps | fresh, Opus | `p9-reply-check` | [specs/p9-reply-check-spec.md](specs/p9-reply-check-spec.md) | 🟡 launched 2026-11-24 | review → merge → accuracy rerun (36 calls, needs OK) |
| 4 | UI research | fresh, Opus | `ui-design` | [ui/design-brief.md](ui/design-brief.md) | 🟡 launched 2026-11-24 | review research.md → launch design agent |
| 5 | UI design (3 directions → final) | fresh, Opus | `ui-design` | [ui/design-brief.md](ui/design-brief.md) | ⏳ waits for #4 | review → pick a direction with Aakash |

**File ownership (so parallel branches merge cleanly):**
- #0: `agent/anthropic_llm.py`, `tests/conversation/test_anthropic_llm.py`, `config.py`, `Makefile` (`LOAD_ENV`, `test-llm`), `render.yaml`, `.env.example`
- #1: `src/setuhaul/demo.py`, `tests/conversation/test_demo.py`, Makefile `demo` target
- #2: `scheduling/`, `tools` propose_sequence, `agent/state.py`, prompts **tool definitions**, Makefile `schedule`, decision register §8
- #3: `agent/replies.py`, prompts **`WORD_SYSTEM` only**, `tests/conversation/test_replies_p9.py`, decision register D8
- #4/#5: `docs/ui/**` only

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

## Paid-call ledger (real model, via OpenRouter)

| When | What | Calls | Approved by |
|---|---|---|---|
| 2026-11-24 | Phase 0 probe | 2 requests (1 billed) | Aakash |
