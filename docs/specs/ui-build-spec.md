# UI build spec: D17 "X-Ray" board and stage, with the clearance card on the phone (work order for a fresh agent)

**Branch:** `ui-build`, from `main`. Never merge to `main`: push the branch and report.
**Decision:** D17 in [docs/decision-register.md](../decision-register.md) (read it first).
**Read first, in order:** CLAUDE.md; D17, D8, D14; [docs/ui/research-2.md](../ui/research-2.md) §1 (what was
wrong with round 1) and §3 (directions D and E); [docs/ui/handoff.md](../ui/handoff.md) (the file-by-file
build plan for round-1 B, which is your base); [docs/ui/design-system.md](../ui/design-system.md);
`docs/ui/src/` (reference JS/CSS: `core.js`, `b/*.js`, `b/*.css`, `b/*.html`); `src/setuhaul/web/app.py`,
`web/board.py`; `domain/feasibility.py` (`Reason`, `APPROVAL_REASONS`, `evaluate_options`);
`tools/__init__.py` `search_options` (how a shipment's ETA and context are built for feasibility);
[docs/specs/voice-spec.md](voice-spec.md) §B (the `SHVoice` interface you wire into the phone).

## The goal in one paragraph
A judge should see, without narration: (1) the driver's message (in Hindi or Hinglish too), (2) **code's
verdict on every slot for that truck, in code's own reason words**, (3) the model's reply as a caption on
the cells code lit, and (4) the race, where one slot gets one claim and the second write is refused. The
stage must look alive before anyone clicks. The design rule is CLAUDE.md rule 1: code decides, the model
only words.

## Base: build round-1 B per `docs/ui/handoff.md` §0–§3
Do handoff §0 steps 1–4 as written (static files, `/static` mount, `/stage`, page rewrites, login with
inlined tokens), including the read-only additions **§3.2** `hold_expires_at`, **§3.3** `GET
/api/thread/{thread_id}` (caller's session only, 404 otherwise) and **§3.4** `GET /api/integrity`.
**Skip §3.5** (`/api/handoff/{id}`): the collapsed card stays (its fallback).
`eval/results/` is not in the Docker image today. Add `COPY` lines to the `Dockerfile` for
`eval/results/integrity.json` and `eval/results/demo-run2/demo.json`, and make the endpoints fall back
cleanly when the files are missing.

## D17 deltas on top of B (build order; each stands alone)

### 1. `GET /api/feasibility?shipment_id=SHP1006` (read-only, tests first)
Returns code's verdict for every candidate slot at the shipment's facility, for the shipment's **current**
ETA as code knows it (the thread's resolved ETA if a web thread in the caller's session has one; otherwise
the DB's, built exactly the way `search_options` builds it). It must call `feasibility.evaluate_options`.
Never re-implement a rule, and never write anything: no hold, no claim, no idempotency row, no message row.

```json
{"shipment_id": "SHP1006", "facility_id": "FAC-JAI-01", "now": "2026-08-04T10:15:00+05:30",
 "eta_used": {"time": "11:20", "source": "thread" | "db"},
 "slots": [{"slot_id": "SLOT-JAI-019", "dock_code": "D2", "start": "…12:00…", "verdict": "FEASIBLE",
            "reasons": [], "offered_rank": 1 | null}],
 "counts": {"checked": 79, "feasible": 5, "refused": 60, "past": 14, "by_reason": {"OVERWEIGHT": 12, "…": 0}}}
```
`verdict` and `reasons` are the exact enum values from `SlotOption`. `offered_rank` is the 1–3 rank of
the options the thread actually showed (from `thread_state.options_json`, caller's session only), else null.
Unknown shipment → 404. Tests (`tests/integration/test_web_feasibility.py`), citing seed IDs:
- SHP1006 (DRV006): counts add up to the slots returned; every verdict/reason is a real enum value; the
  response equals `evaluate_options` for the same inputs (no paraphrase).
- SHP1015 (reefer): non-reefer docks carry the reefer reason; SHP1016 (HEAVY, 31,000 kg): every Jaipur dock except D6 (35 t) is refused, with the dock-type and/or weight reason exactly as `evaluate_options` gives it.
- DEVT001 (D3 hydraulic leveller outage): D3 slots in the outage window are refused with the outage reason.
- **Read-only proof:** row counts of `slot_holds`, `slot_claims`, `idempotency`, `chat_messages` and
  `thread_state` are unchanged after 10 calls.
- After DRV006's thread showed options, `offered_rank` 1–3 matches the thread's `options_json` order; another
  session's thread is never used.

### 2. The X-Ray lens (board and stage)
- `board.js` gains a lens mode. Select a truck (a shipment chip row above the board on `/board`; on `/stage`,
  automatically whoever spoke last). The lens fetches `/api/feasibility`. Every cell re-colours to its
  verdict: feasible (lit), refused (dim, with a hatch), past (greyed). Offered cells are numbered 1–3 to
  match the phone's buttons. The transition takes about 600 ms, CSS only.
- Reason text: **the exact enum names**. On the projector (stage), print only the per-reason **counts** in
  a one-line verdict checklist above the board: "Code checked 79 slots for SHP1006: 5 fit · 60 refused ·
  14 past". The counts come from the API, never hard-coded. Per-cell reasons show on hover/tap.
- **Fallback:** if `/api/feasibility` fails, the board renders as plain B and the checklist says "Verdicts
  not loaded".

### 3. Words wired to cells (stage)
In the stage's words column, every dock code and `HH:MM` in a bot reply is underlined, and a thin connector
line runs to the lit cell it names (match `dock_code` + start time against the lens's offered cells). D8
guarantees every one was supplied by code. Show the reply-check result at the end of the line:
`D8 ✓ passed` / `reworded` / `template`. Unmatched tokens get no line (never guess).

### 4. Clearance card on the phone (from direction D)
When `trace.outcome.result` is `HELD` or `CONFIRMED`, the phone shows a card above the reply text:
`DOCK D2 · GATE BY 11:50 · UNLOAD 12:00` with the digits at about 40 px (DOCK and UNLOAD from
`trace.outcome`, GATE BY from `/api/thread` `report_by`, "—" if missing). HELD: "Reply YES to confirm" + the TTL
ring from `expires_at`. CONFIRMED: a solid "BOOKED" stamp. The reply text stays under it, unchanged.

### 5. The race made the hero (stage)
When a turn's `trace.lost` is present (TAKEN_BY_OTHER), the overlap cell shows both lens colours, the
winner's solid bar, and a 24 px caption: **"1 slot · 1 claim row · unique index → the second write is
refused"**, plus `re-checked at commit` on the loser. All of it is driven by the trace and the board poll,
never by click timing. Remove round-1's browser-timing "race replay" bars: they prove nothing about the DB.

### 6. Attract loop (stage, idle)
While idle, `/stage` replays the recorded L4 race turns from `eval/results/demo-run2/demo.json` (served
read-only, e.g. `GET /api/replay/l4`). It is always badged **"REPLAY · recorded run 2"**. Phone A shows
the Hindi (Devanagari) version of DRV006's first message from `eval/datasets/extraction_gold.json` as a "Try
saying" chip; the replay itself shows the recorded text as recorded. Never present the replay as live. The
first presenter click (or any send) resets to live. The replay never calls `/api/chat`.

### 7. Readable on a projector
Trace and words text at least 16 px on `/stage` at 1280×720. No chip may break mid-token. Show decisions as
sentences ("Code refused hold: slot taken by another truck"), with the enum name small beneath.

### 8. Voice controls on the phone (wire to `SHVoice`; another agent writes `voice.js`)
- Include `<script src="/static/js/voice.js">` in `chat.html` and `stage.html`. **Do not create or edit
  `voice.js`.** Until it's merged, guard every call with `window.SHVoice &&`. Without it, the mic and 🔊 controls are hidden.
- A language picker in the phone header (`SHVoice.LANGS`; default hi-IN on the stage's phone A, en-IN
  elsewhere). Hold-to-talk mic button next to Send: `startListening` on pointerdown, `stop()` on
  pointerup. The interim text shows live in the composer, and the final text lands in the composer, **editable,
  never auto-sent**. A send whose text came from dictation posts `input_mode: "voice"` (even if edited),
  otherwise `"text"`. Errors show `SHVoice.errorText(code)` under the composer, plus "Type instead".
- Bot replies: if `SHVoice.speakable(trace)` and `await SHVoice.hasVoice(lang)` (lang =
  `SHVoice.replyLang(trace.facts.language or thread language)`), auto-play once with `speak(reply, lang)` and
  show a 🔊 replay button. Otherwise no button. A "voice off" toggle in the header stops auto-play.
- YES/No stay tap buttons.

## File ownership
- **You own:** everything under `src/setuhaul/web/static/` **except** `js/voice.js` and `voice-check.html`;
  `web/board.py`; a new `web/feasibility_view.py` (or similar) for endpoint 1; `web/app.py` routes and
  `/static` mount (**not** `ChatIn` or the `handle_message` call in `chat()`, which the voice agent edits);
  `Dockerfile` COPY lines; `tests/integration/test_web_feasibility.py`, `tests/integration/test_web_ui.py`;
  package-data config if needed for static assets; decision register: evidence column of **D17** only.
- **Do not touch:** `contracts.py`, `migrations/`, `capacity.py`, `domain/`, `tools/`, `agent/`,
  `scheduling/`, `docs/ui/` (reference only), `STATUS.md`, `docs/orchestration-log.md`, `fly.toml`.

## Rules
- No paid model calls; tests use the FakeLLM the web tests already use. Time only from `setuhaul.clock`;
  display times are sliced from API ISO strings (handoff §2). No `print` in `src/`.
- No JS framework or build step; no CDN JS. Google Fonts only, with a system fallback.
- Every number on screen comes from an API response or a committed `eval/results` file.

## Done when
- `make test && make lint && make integrity` green; `node --check` on every JS file.
- Headless Chrome (CDP, as round 1 did) against a local server with a scripted FakeLLM: `/stage` at
  1440×900 and 1280×720, `/board` at 1280, `/chat` at 360. Screenshots: idle (attract loop), after DRV006's
  options (lens lit, 3 numbered cells, words wired), mid-race (DRV006 vs DRV013 on D2 12:00 / SLOT-JAI-019:
  one booking, one refused with the caption), L6 DRV015/SHP1015 hand-off card. Put them in
  `docs/ui/build-screens/` and list them in your report. No console errors.
- Branch `ui-build` pushed. Report: endpoints built (with shapes), what's left as fallback, test count, and
  any place where the design couldn't be honest with the data available.
