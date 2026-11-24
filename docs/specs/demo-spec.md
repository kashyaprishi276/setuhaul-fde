# `make demo` spec (Phase 1): the work order for a fresh agent

**Branch:** `demo-runner`, from `main`. Never merge to `main`: push the branch and report.
Read first: CLAUDE.md, [runbook §2](../runbook.md), [build-plan §6](../build-plan.md),
`src/setuhaul/scenarios.py` (the offline runner you are mirroring), `scenarios/L1…L6/*.yaml`,
`src/setuhaul/agent/loop.py` (read only), `src/setuhaul/agent/anthropic_llm.py` (read only).

## What it is
`make scenarios` replays L1–L6 with a **scripted** LLM (`TemplateLLM`: facts and tool choices come
from the YAML). `make demo` replays the **same driver messages** with the **real** model doing all
three LLM jobs (extract, choose, word), so we can show mentors that the real model gets the same
outcomes and that code, not the model, decides capacity. Today `make demo` only prints
"not implemented yet".

## Deliverables
1. **`src/setuhaul/demo.py`** (new; you own it), runnable as `python -m setuhaul.demo`.
   - For each scenario: fresh working DB (`db.prepare_working_db` on a per-scenario copy, never the
     seed), the scenario clock, and the `before` world events applied exactly as `scenarios.py`
     does (reuse its helpers by import; don't copy-paste them).
   - Each turn calls `loop.handle_message` with an injected `LLMClient`. Production default:
     `AnthropicLLM(Settings.from_env())`. The YAML's `facts`/`choices`/`words` are **ignored** in
     live mode: the model must work them out from `text`.
   - Check each turn's `expect` on **outcomes**: `state`, `hold`, `booked`, `escalated`,
     `min_options`, plus the end-of-scenario `invariants(conn)` (0 double bookings). Treat
     `reply_contains` as a soft check (reported, not failing), because live wording varies.
   - Measure, without modifying `loop.py`: LLM calls and tokens per job (wrap the client in a
     counting proxy), LLM failures / escalations caused by `LLMFailure`, and **reply-check
     failures** (the loop falls back to `replies.template` when the model's wording fails
     `replies.check`; capture this from the loop's log records or by re-running `replies.check`
     in the proxy). If you can't measure one of these cleanly, say so in the report and propose
     the smallest change. Don't make that change yourself.
   - Write transcripts to `eval/out/demo/transcripts/<scenario>.md` (driver text, reply, state,
     what the model extracted and chose) and a summary to **`eval/results/demo.json`**: per
     scenario pass/fail per expectation, soft-check results, invariants, calls/tokens, failures.
   - `--dry-run`: prints how many real calls a full run would make (turns × jobs), makes none.
   - `--only L4`: run one scenario.
2. **Makefile** `demo:` target: `$(LOAD_ENV) PYTHONPATH=src $(PY) -m setuhaul.demo`. If `LOAD_ENV`
   isn't defined in the Makefile yet, define it near the top as
   `LOAD_ENV := set -a; [ -f .env ] && . ./.env; set +a;` (the orchestrator adds the same line on
   `main`; it resolves the merge).
3. **Tests** (`tests/conversation/test_demo.py`, no `llm` marker, no network): inject a `FakeLLM`
   that mimics the model (e.g. returns the YAML's own facts/choices) and assert that
   - every scenario runs end to end and `demo.json` has the right shape
   - outcome checks pass/fail correctly (one deliberately wrong fake → reported as a failure)
   - the call counter counts per job
   - `--dry-run` makes zero client calls and prints the expected count (24 driver turns in L1–L6)
   - working DBs are copies (the seed file's mtime is unchanged)
   Cite seed IDs (THR011/SHP1017/DRV001 for L1, DRV006/SHP1006 and DRV013/SHP1013 for L4,
   DRV015/SHP1015 for L6).

## Rules
- **Never make a real API call.** Not even one. The orchestrator runs the paid demo after review,
  with the user's OK.
- You own: `src/setuhaul/demo.py`, `tests/conversation/test_demo.py`, the Makefile `demo` target
  (and `LOAD_ENV` if missing), `eval/out/demo/` (git-ignored if `eval/out` is). Do not touch:
  `agent/` (loop, anthropic_llm, replies, prompts, state), `scenarios.py` (import from it; if a
  helper needs a tiny refactor to be importable, describe it in your report instead),
  `contracts.py`, migrations, `capacity.py`, `scheduling/`, STATUS.md, `docs/ui/`.
- Time only from `setuhaul.clock`; config only from `Settings.from_env()`; log with
  `setuhaul.log.get_logger`; no `print` in `src/` except the CLI summary in `main()`.
- Pin any new library in `requirements.txt` and the README (you shouldn't need one).

**Done when:** `make test && make lint` are green, `make demo -- --dry-run` (or the equivalent)
prints the call count without calling, and the branch is pushed. Final report: files changed, the
dry-run call count, what you measured and how, and anything you couldn't measure cleanly.
