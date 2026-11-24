# Voice spec: voice in and voice out for the driver chat (work order for a fresh agent)

**Branch:** `voice`, from `main`. Never merge to `main`: push the branch and report.
**Decision:** I3 revised (STATUS ideas table, 2026-11-24, Aakash and Rishi): browser voice in the demo,
WhatsApp voice notes stay roadmap. You add decision-register entry **D18** (voice) when done.
**Read first:** CLAUDE.md; [docs/ui/research-2.md](../ui/research-2.md) §4.1 (Web Speech API findings and
voice safety); decision register **D7** (YES required), **D8** (reply check), **D14** (per-turn trace);
`src/setuhaul/web/app.py`; `src/setuhaul/agent/loop.py` (`handle_message`, `_trace`, `turn_trace`);
`tests/integration/test_web.py` (how the web app is tested with a fake LLM).

## Why
Drivers are driving, so typing is hard. Voice is an **input and output device only**. Code still decides
capacity, and the model still only extracts facts, picks tools and words replies (CLAUDE.md rule 1).

## Design rules (non-negotiable)
1. **Voice in = text in.** Browser speech-to-text produces a transcript, and the transcript goes through
   `POST /api/chat` exactly like typed text. No server-side audio, no new pipeline, no new decision.
2. **The driver sees and can edit the transcript before sending.** Dictation fills the composer. It is
   **never auto-sent**. Booking still needs an explicit YES (D7). YES/No stay buttons.
3. **Voice out speaks only reply text that passed the D8 check**: `trace.reply_check.result` is one of
   `passed`, `reworded`, `template`. Anything else (`not_worded`, trace missing, an error overlay, the
   429 limit text) is never spoken. Speak the reply **exactly** as shown: no re-wording, no number-to-word
   conversion. Times stay `HH:MM` digits on screen and in the spoken string.
4. **Never speak in the wrong language.** If no installed voice matches the target language, voice out is
   unavailable for that reply (the 🔊 button is hidden). Never fall back to an English voice for a Hindi
   reply (research-2 §4.1.1: Android Chrome does this silently).
5. **Graceful fallback everywhere.** No `SpeechRecognition` (Firefox, Safari without it, non-HTTPS origin),
   mic denied, or a network error → the mic button shows "Type instead" and the composer works as before.
6. The trace records **`input_mode`** (`"voice"` or `"text"`) for every turn.

## What to build

### A. Backend (Python, tests first)
1. `web/app.py` `ChatIn`: add `input_mode: Literal["text", "voice"] = "text"`. Pass it to
   `loop.handle_message(..., input_mode=body.input_mode)`. Old clients that don't send it keep working.
2. `agent/loop.py`: `handle_message` gains a keyword `input_mode: str = "text"`. `_trace` adds
   `"input_mode": input_mode` to the trace dict. Nothing else in the loop reads it. **No behaviour change**:
   same extraction, same tools, same replies. (The research's "lower ETA confidence for voice" idea stays
   roadmap; the browser shows the transcript, so it isn't needed.)
3. Route `GET /voice-check` serving `static/voice-check.html` (behind the passcode gate like the other pages).
4. Update decision register D14's trace shape to include `input_mode`.

Tests (new file `tests/integration/test_web_voice.py`, plus `tests/conversation/test_loop_voice.py` if a
loop-level test is cleaner). Cite seed IDs:
- `input_mode` defaults to `"text"` and is echoed in `trace.input_mode`; `"voice"` is echoed as `"voice"`;
  anything else → 422.
- **Same words, same outcome:** DRV006/SHP1006 sends "Traffic hai, gyarah bees tak pahunchunga" (Hinglish
  for "reaching by 11:20") once as text in one thread and once as voice in a fresh working copy, with the same
  FakeLLM script. Reply, state, outcome and options are identical; only `trace.input_mode` differs.
- A replayed `client_msg_id` returns the stored trace with the original `input_mode` (idempotency, rule 5).
- **No booking without YES by voice either:** DRV013/SHP1013 dictated "haan theek hai" while OPTIONS_SHOWN
  (no hold yet) does not confirm anything (mirrors `test_no_booking_without_a_clear_yes`).
- `GET /voice-check` → 200 with the passcode cookie, redirect to `/login` without it.

### B. `src/setuhaul/web/static/js/voice.js` (standalone, no dependencies)
One file that any page can include with `<script src="/static/js/voice.js">`. It defines `window.SHVoice`.
**This interface is fixed.** The UI build agent codes against it in parallel, so don't change names or
signatures:

```js
SHVoice.LANGS            // [{code:"en-IN", label:"English"}, {code:"hi-IN", label:"हिन्दी / Hinglish"}]
SHVoice.supported()      // -> {listen: bool, speak: bool}  (feature detection, secure context checked)
SHVoice.startListening(lang, onText, opts)
                         // lang: "en-IN" | "hi-IN". onText(finalText) is called once with the final
                         // transcript. opts: {onInterim(text), onError(code, message), onEnd()}.
                         // Returns {stop()}. Hold-to-talk: the page calls startListening on pointerdown
                         // and stop() on pointerup. interimResults on, continuous off, maxAlternatives 1.
SHVoice.speak(text, lang) // -> Promise<boolean>: true if spoken, false if no matching voice / unsupported.
                          // Cancels anything already speaking first.
SHVoice.stopSpeaking()
SHVoice.hasVoice(lang)    // -> Promise<boolean>; waits for `voiceschanged` (max 1.5 s) before deciding
SHVoice.speakable(trace)  // -> bool: rule 3 (reply_check.result in passed/reworded/template)
SHVoice.replyLang(factsLanguage) // "en" -> "en-IN", "hi" -> "hi-IN", "hinglish" -> HINGLISH_TTS (below)
SHVoice.errorText(code)   // driver-facing text for a recognition error code (below)
```

- **Pure helpers** (`speakable`, `replyLang`, `pickVoice(voices, lang)`, `errorText`, `cleanForSpeech`) are
  plain functions, also exported for Node via `if (typeof module !== "undefined") module.exports = …` so they
  can be unit-tested without a browser.
- `pickVoice(voices, lang)` matches `voice.lang` case-insensitively on the full tag (`hi-IN`), then on the
  primary subtag (`hi`). If neither matches it returns `null` (rule 4). Prefer `localService` voices when
  there's a tie.
- `HINGLISH_TTS = "en-IN"` by default: Hinglish replies are Latin script, and the Google हिन्दी voice is
  untested on Latin text. It's one constant so we can flip it after the demo-laptop check.
- `cleanForSpeech(text)` only removes emoji and symbols that TTS reads out literally (`·`, `→`, `•`, `*`, `_`) and
  collapses whitespace. It must **not** change digits, `HH:MM` times, dock codes (`D2`), or words.
- Error codes to handle (`SpeechRecognitionErrorEvent.error`): `not-allowed`/`service-not-allowed` (mic
  blocked: "Microphone blocked. Allow it in the address bar, or type instead."), `no-speech`,
  `audio-capture`, `network` (Chrome recognition needs internet), `aborted`, `language-not-supported`, and an
  unknown default. Each gets a short English line. Never throw out of a callback.
- Use `window.SpeechRecognition || window.webkitSpeechRecognition`. `supported().listen` is false when
  `!window.isSecureContext` (Fly serves HTTPS; `http://localhost` counts as secure).

### C. `src/setuhaul/web/static/voice-check.html` (a diagnostics page, for demo-day morning)
A plain page (inline minimal CSS; no dependency on the new UI's files) that:
- shows `isSecureContext`, `supported()`, the mic permission state (`navigator.permissions.query({name:
  "microphone"})` when available), and every `speechSynthesis.getVoices()` entry (name, lang, localService);
- has a language picker (en-IN, hi-IN, and pa-IN marked "test only"), a hold-to-talk button, a live interim
  transcript and the final transcript in an **editable** textarea;
- has "Speak test line" buttons: en-IN `Dock D2 booked. Reach the gate by 11:50. Unloading starts 12:00.`,
  hi-IN `डॉक D2 बुक हो गया। गेट पर 11:50 तक पहुँचें। अनलोडिंग 12:00 बजे शुरू होगी।`, Hinglish
  `Dock D2 book ho gaya. Gate par 11:50 tak pahunchiye.`, each with the voice that `pickVoice` chose (or
  "no matching voice");
- never calls `/api/chat` (it tests the browser, not the service).

This page is how Rishi runs the 10-minute laptop check (research-2 §5): Hinglish dictation quality, the
hi-IN reading of `11:50`, pa-IN recognition, and whether the mic permission sticks for the Fly origin.

### D. JS unit tests
`tests/js/voice.test.mjs` using Node's built-in `node:test` (no npm packages). It loads `voice.js` via
`createRequire` and tests the pure helpers: `speakable` (each `reply_check.result` value, missing trace),
`replyLang`, `pickVoice` (exact tag, primary subtag, **no wrong-language fallback**, `localService` tie-break),
`cleanForSpeech` (keeps `11:50`, `D2`, Devanagari text; strips `·`/`→`/emoji), `errorText` (every code + unknown).
Wire it into `make test` through a pytest wrapper `tests/unit/test_voice_js.py` that runs
`node --test tests/js/` and **skips** (not fails) when `node` isn't on PATH.

## Punjabi: not in this work order
Adding `"pa"` to the extraction language needs `contracts.py` (`DriverFacts.language` is a `Literal`), which is
frozen. That's the orchestrator's decision with Rishi. Don't touch it. `voice-check.html` lists pa-IN as "test
only", so we can measure recognition before deciding.

## File ownership
- **You own:** `src/setuhaul/web/static/js/voice.js`, `src/setuhaul/web/static/voice-check.html`,
  `tests/js/voice.test.mjs`, `tests/unit/test_voice_js.py`, `tests/integration/test_web_voice.py`,
  `tests/conversation/test_loop_voice.py`; in `web/app.py` only `ChatIn`, the `handle_message` call inside
  `chat()` and the new `/voice-check` route; in `agent/loop.py` only the `handle_message` signature/pass-through
  and the `input_mode` line in `_trace`; decision register: new **D18** row and the trace shape in **D14**.
- **Do not touch:** `contracts.py`, `migrations/`, `capacity.py`, `domain/`, `tools/`, `agent/replies.py`,
  `agent/prompts.py`, `agent/extraction.py`, any other file in `web/static/` (the UI agent is rewriting
  `chat.html`, `board.html`, `login.html` and adding `stage.html`, `ui.css`, `tokens.css`, `js/*.js`),
  `web/board.py`, `Dockerfile`, `STATUS.md`, `docs/orchestration-log.md`, `docs/ui/`.
- `app.py` is shared with the UI agent (it adds routes and `/static`). Keep your edits to the lines above so
  the merge is mechanical.

## Rules
- **No paid model calls.** Use the FakeLLM / scripted LLM the existing web tests use.
- Time only from `setuhaul.clock`; no `print` in `src/`; log via `get_logger`.
- No external JS or fonts in `voice.js` / `voice-check.html`.

## Done when
- `make test && make lint` green (715 + your tests; the JS tests run when `node` exists).
- `node --check src/setuhaul/web/static/js/voice.js` passes.
- Headless Chrome opens `/voice-check` against a local server without console errors (feature detection
  works even when recognition isn't available headless).
- D18 written: decision, reason (I3 revision, research-2 §4.1), evidence (your test names).
- Branch `voice` pushed. Report: the interface as built (must match §B), the test count, and anything you
  couldn't verify without a real microphone.
