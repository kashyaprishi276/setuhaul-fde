# P9 reply-check spec (Phase 4, part 1): the work order for a fresh agent

**Branch:** `p9-reply-check`, from `main`. Never merge to `main`: push the branch and report.
Read first: CLAUDE.md, decision register **D8** (the reply check), `src/setuhaul/agent/replies.py`,
`src/setuhaul/agent/prompts.py` (`WORD_SYSTEM`), the loop's use of `replies.check`
(`agent/loop.py` around line 600, read only), `tests/conversation/test_agent_pure.py`, and the
STATUS.md session-log entry "Track B done + integration dry run" (the two gaps).

## The two gaps (found during integration, still open)
The model words every reply; `replies.check` must reject a reply that states a time or dock that
code didn't supply. English is safe. Hindi/Hinglish isn't:

1. **Times that aren't `HH:MM` ASCII digits slip through.** `_TIME` only matches `11:30`/`11.30`, so
   these pass unchecked: Devanagari digits (`११:३०`), Hindi/Hinglish number-word times
   (`saade gyarah`, `dedh baje`, `paune ek`, `sawa do`, `gyarah baje`, `11 baje`, `साढ़े ग्यारह`,
   `ग्यारह बजे`), and bare-hour English (`11 am`, `at 6 pm`, `noon`).
2. **Times are compared modulo 12.** `_minutes_mod12` makes `6:30` pass when code supplied `18:30`.

## What to build (tests first)
1. New tests in `tests/conversation/test_replies_p9.py`, written **before** the code change, each
   citing the seed case it comes from (L6 DRV015/SHP1015 "ETA 6:30" for the 12h case; an L1
   options reply for THR011/SHP1017/DRV001 with Dock D4 at 13:00 for the word-time cases):
   - `11:30` supplied, reply says `११:३०` → rejected
   - reply contains a Hindi/Hinglish/Devanagari number-word time (each example above) → rejected,
     even when the supplied time means the same thing (we require digits, by design)
   - `18:30` supplied, reply says `6:30` (or `6:30 PM`) → rejected; `18:30` → accepted
   - a correct Hindi (Devanagari) and a correct Hinglish reply with ASCII `HH:MM` digits and the
     dock code → accepted (no false positives on ordinary words: `ek slot`, `do options`,
     `teen number`, `एक`, `दो` used as counts, not times)
   - every existing `replies.template(...)` output still passes `check` (regression)
2. `replies.check`: compare times exactly in 24h minutes; add a "non-digit time" detector that
   flags Devanagari digits anywhere and number-word / bare-hour time expressions (problem strings
   like `"time not in HH:MM digits: saade gyarah"`). Keep the function pure. Keep its signature.
3. `prompts.WORD_SYSTEM` only (no other part of prompts.py; another agent edits tool definitions
   there): state plainly that times must be copied as 24-hour `HH:MM` ASCII digits exactly as
   given, never in words, never in Devanagari digits, never as AM/PM.
4. Decision register **D8**: add the two rules and link the new tests as evidence.

## Rules
- **No real API calls.** The accuracy rerun (36 paid calls) is the orchestrator's job afterwards.
- You own: `agent/replies.py`, the `WORD_SYSTEM` block in `agent/prompts.py`,
  `tests/conversation/test_replies_p9.py`, the D8 entry in `docs/decision-register.md`. Do not touch:
  `agent/loop.py`, `agent/anthropic_llm.py`, `agent/extraction.py`, `agent/state.py`, `tools/`,
  `scheduling/`, `contracts.py`, migrations, STATUS.md, `docs/ui/`, the Makefile.
- If a scenario test breaks because a scripted `words:` reply in `scenarios/*.yaml` used a 12-hour
  time, report it with the exact line. Don't edit the YAML yourself.

**Done when:** `make test && make lint` are green (582 + your new tests), the branch is pushed,
and your report lists every pattern you detect, any false-positive risk you know of, and the
test count.
