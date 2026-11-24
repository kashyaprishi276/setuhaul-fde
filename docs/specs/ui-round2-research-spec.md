# UI round 2 + voice and languages research: the work order for a fresh agent

**Branch:** `ui-research-2`, from `main`. Write only `docs/ui/research-2.md`. Never merge to `main`.
**Why:** Aakash (2026-11-24) feels the round-1 UI designs (`ui-design` branch, `docs/ui/`) aren't good
enough, and he wants to know which extra features would make the product stand out. Two candidates are
already named: (1) more driver languages (Bhojpuri, Marathi, Punjabi, plus the existing Hindi, English
and Hinglish); (2) voice notes in, and voice replies out, because typing while driving is hard and unsafe.
Scope is frozen for the Sat 28 Nov deadline, so every recommendation needs an effort estimate and a
"demo-safe" version. Aakash and Rishi decide.

Read first: CLAUDE.md, STATUS.md hand-off, `docs/ui/research.md` and `docs/ui/directions.md`, and the
round-1 mockups on branch `ui-design` (`git show origin/ui-design:docs/ui/mockups/direction-b/stage.html`
etc.). Then `src/setuhaul/agent/replies.py` (D8 reply check), `agent/extraction.py` (language enum),
`agent/prompts.py`, `eval/datasets/extraction_gold.json`, and the decision register (D8, D13–D16).

## Part A: UI, round 2 (go beyond round 1, don't repeat it)
- Critique round 1 honestly: what looks generic, dated or weak on a projector, and what a judge sees in
  the first 10 seconds.
- Research the strongest 2025–26 interfaces for live operations, AI-agent transparency, real-time
  contention, and mobile chat for low-literacy multilingual users. Cite URLs you visited.
- Propose **two bold new directions** (not reskins), each with a one-paragraph concept, the "wow moment"
  in the live demo, and how it shows "code decides capacity, the AI only words". Respect the rules:
  static HTML/CSS/vanilla JS, pinned CDN libs only, no Node build step, nothing implied that the code doesn't do.

## Part B: extra features, ranked
For each one: what it is, why judges would care (rubric: framing, conversation design, capacity integrity,
failure and escalation, decision defence), how it fits "code decides, the AI only words", effort (S/M/L in
hours), risks, and a **demo-safe minimum version**.
1. **Voice in and out.** Compare: the browser Web Speech API (`SpeechRecognition`, `speechSynthesis`) and
   its real support for hi-IN, mr-IN, pa-IN, en-IN and Bhojpuri in Chrome and Android Chrome; Indian STT
   and TTS providers (e.g. Sarvam AI, Google Cloud, AI4Bharat/IndicConformer, Bhashini), with languages,
   latency, pricing and terms; and the path to real WhatsApp voice notes (roadmap). Safety design:
   STT errors on times ("saade gyarah"), a read-back of dock and time in digits, YES required before
   booking, and TTS reading only text that already passed D8.
2. **More languages** (Marathi, Punjabi in Gurmukhi, Bhojpuri): Claude's quality, what changes in the
   extraction enum, prompts and the D8 checker (number-word times per language; non-ASCII digits are
   already rejected), a code-appended fixed digits line ("Dock D4 · Gate 11:50 · Unload 12:00"), and how to
   build an honest gold test set (who verifies translations).
3. Up to 6 more ideas you find that are high-value and low-risk for this demo, each judged the same way.
   Respect the agreed scope table in STATUS.md (I1 check-in is roadmap).

## Deliverable: `docs/ui/research-2.md`
Sections: round-1 critique · two new UI directions · ranked features (table + details) · a recommended
package for Aakash and Rishi that fits about 1.5 days of build time · what stays roadmap · sources.

Rules: no real API calls to paid services, no signups. Don't touch `src/`, `tests/`, `data/`, STATUS.md
or the decision register. Cite every source with a URL you actually opened. Commit on `ui-research-2`,
ending messages with a blank line, then `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, and push.
