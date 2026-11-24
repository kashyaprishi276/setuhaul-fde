# UI round 2, extra features, voice and languages: research

**Status:** research for Aakash and Rishi, 2026-11-24, written from the work order
[`docs/specs/ui-round2-research-spec.md`](../specs/ui-round2-research-spec.md). It is docs only and changes no code.
**Deadline context:** scope is frozen for Sat 28 Nov. Everything below has an effort estimate in hours and a
**demo-safe** version. Anything not built stays labelled *roadmap* (STATUS slide rule).
**Rubric shorthand:** FR framing · CD conversation design · CI capacity integrity · FE failure and escalation ·
DD decision defence.
**Source tags:** **[read]** means I opened the page. **[search]** means I saw it only in a search-result summary,
so treat it as a lead, not a quote. **[repo]** means I checked it in this repo.

---

## 1. Round-1 critique (branch `ui-design`, `34b930f`)

I rendered every round-1 mockup in headless Chrome at 1440×900, idle and mid-race. Below is what a judge sees.

### What a judge sees in the first 10 seconds (direction B stage, idle)
Two **empty** phones. A trace column that says "Send a driver message. Each turn is drawn here…". A
board that is mostly identical navy blocks and "○ free" boxes. An integrity card whose loudest element is
a boxed **"TEST RUN, NOT LIVE"**. Nothing moves and nothing has happened yet. Until the presenter clicks ①, the
screen sells nothing. The layout *is* the argument (B's own claim), but only after someone narrates it.

### Strengths worth keeping
- The **words/ledger split** (B) is the right idea: it is the only round-1 direction where "code decides,
  the AI only words" is structural, and it maps 1:1 onto the D14 trace that already ships.
- The honest **slot states**: "shown, not held" as a dashed outline, the TTL ring, BLOCKED/OUTAGE as texture.
- **Failure states are designed** (API down, 401, 429, LLM down), and the mock server mirrors the real API.
- The **boarding-pass confirmation** idea (from C), and the WhatsApp limits it respects (≤3 buttons, E1).

### Weaknesses, most serious first
1. **The race, which is the product's core claim, is a small sideshow.** In the mid-race shot, the outcome
   is a 20 px "Race replay" bar strip in the bottom-right third, plus a hatch on one 90 px board cell. The
   loser's `TAKEN_BY_OTHER` is in 11 px mono. The bars show *browser timing*, which proves nothing about the
   database. Nothing on screen says **why** only one could win (one claim row per slot, a partial unique
   index, `BEGIN IMMEDIATE`). The rubric item with the most weight (CI) gets the least pixels.
2. **The trace is unreadable on a projector.** The seam column is about 240 px wide, and the chips break mid-token:
   I saw "CHOOSE_OPT / ION" and "TAKEN_BY_OTHE / R" in the screenshot. Body sizes are 11–13 px mono. From the back
   of a room it reads as a log, not as "the model proposed, code ruled". It also shows enum names
   (`OPTIONS_SHOWN`, `hold_option`) instead of decisions a judge can follow.
3. **It looks like 2023 dev tooling, and it's English-only.** IBM Plex Mono, hairlines, dashed boxes and navy
   fills are the house style of every "brutalist dashboard" template. Every scripted turn on stage is in
   English, so the measured 98.9% Hindi/Hinglish extraction (I8), which is one of our differentiators, is invisible.
   The phones look like a generic chat widget, and the "replies in your language" subtitle is the only hint.
4. **Too much depends on the presenter.** The stage needs four presenter clicks in order. The idle state is
   dead, and a mis-click mid-demo has no "rewind". The MOCK tab is good reviewer tooling but no help on stage.
5. **The board answers "what's booked?", not "what can this truck do?".** Planners and judges care about the
   second question: why this truck got these three options. Today that answer lives only in `feasibility.py`
   Reasons, which the UI never shows. The board shows 79 slots, but no slot ever says *why* it isn't offered.
6. **A and C:** A is competent but generic ("ops dashboard"). C's ticket rail is the most legible on a projector,
   but it dramatises the race without saying who decided. I agree with round 1's ranking among those three. The
   problem is that all three are *skins over the same passive layout*.

**Takeaway:** round 2 has to (a) make the commit moment the hero, (b) show *reasons* rather than logs, (c) put a
non-English conversation on screen, and (d) look alive before anyone clicks.

---

## 2. What the best 2025–26 interfaces do (evidence)

| # | Pattern | Source | What we take |
|---|---|---|---|
| R1 | **Glanceable airport-board line**: "one line per flight… 50 years of figuring out what's important"; "boringly obvious"; designed for stressful moments | Apple, *Behind the Design: Flighty* [read] | One line per truck, with the most important fact huge. On the driver's phone: DOCK · GATE BY · UNLOAD, never prose first |
| R2 | **Dynamic checklist + "Show work" audit trail**: list planned steps as done/in progress/pending; the status formula is "action + item + rule the AI follows"; "disentangle the tool" (name the failing service, not the AI) | Smashing Magazine, *Practical Interface Patterns for AI Transparency (Part 2)*, May 2026 [read] | The trace becomes a **verdict checklist**: each step is a sentence ("Code checked 79 slots: *n* fit, *n* refused, *n* past"). On LLM failure: "Model unavailable → fixed template used" |
| R3 | **Intent preview, action audit and undo, escalation pathway, confidence signal** | Smashing Magazine, *Designing for Agentic AI*, Feb 2026 [read] | A hold is our intent preview, YES is consent, and the hand-off is the escalation pathway. Show the TTL as the "undo window" |
| R4 | Reasoning displays help most **after** a run (post-hoc), and reasoning shown must be *faithful* to what happened | arXiv 2510.04452 [search]; arXiv 2512.00742 [search] | An **instant replay** after the race, built only from the stored D14 trace (faithful by construction, D14) |
| R5 | Tool calls as cards: name, arguments, running state, result, collapsed when done | dev.to *8 agent UI patterns* [search] | Model-picked tool shown as a proposal card, code verdict stamped on it |
| R6 | **Voice notes are the dominant channel** for low-literate users: "Nobody types out messages in these communities" (Ujjivan). Icon + speaker button for each feature | ThePrint, *voice-based banking for low-literate Indians* [read] | Voice is a real need, not a gimmick. Every bot message on the phone gets a 🔊 button |
| R7 | Text UIs failed for first-time low-literacy users; graphical UIs completed most tasks; speech was faster for those comfortable with it | Microsoft Research, *Designing Mobile Interfaces for Novice and Low-Literacy Users* [search] | Big numerals + icons first, voice second, prose last |
| R8 | Farmers preferred **numeric keypad input over speech** for navigation (Avaaj Otalo, Gujarat) | Patel et al. 2010 [search] | Keep numbered options and YES/No buttons even with voice: speech in for the *story* ("stuck at Shahpura"), taps for *commitments* |
| R9 | **Readback/hearback**: in aviation, the receiver repeats numbers back and the sender confirms. Errors cluster in long, number-heavy messages | DOT/FAA readback studies [search]; FAA Safety *Readback/Hearback* PDF [search: downloaded but not text-extractable] | The safety design for voice: code reads back DOCK and TIME in digits, and the driver confirms with a tap |
| R10 | WhatsApp reply buttons: **max 3**, title **≤20 chars**, body ≤1024 | Meta, *Interactive reply buttons messages* [read] | Phone buttons must fit: "1 · 13:00 D1" (12 chars). It's honest about what the real channel allows |

---

## 3. Two new UI directions (not reskins)

Both directions keep round 1's honest slot states, the D14 trace contract and the failure states. Both
are static HTML/CSS/vanilla JS with no new library (fonts from Google Fonts only), and both imply nothing the code doesn't do.

### Direction D · "Tower" (the clearance model)
**Concept.** Borrow from air-traffic control, the one industry that has solved "many vehicles, one scarce
slot, voice, and zero tolerance for double-assignment". Each truck is a **flight strip**: a wide horizontal
card, one line per truck (R1), with shipment, driver, load type, ETA range and status. Strips move between
four **bays** left to right: `REPORTED → OFFERED (shown, not held) → HELD (clearance pending, TTL) →
CLEARED (booked)`, plus a side bay `HANDED OFF`. The dock board becomes the **runway** view on the right.
Every move of a strip is made by code: it moves when the API reports a state change, never on a click. The model
appears only as the **radio**: the driver's words and the bot's reply float as speech balloons attached to a
strip, set in the driver's script (Devanagari or Latin). The phone's confirmation is a **clearance card**
(R1, R9): `DOCK D2 · GATE BY 11:50 · UNLOAD 12:00` in 40 px digits, with "Reply YES to read back" and,
once voice exists, a 🔊 that reads exactly that line.

**Wow moment.** Phase ②: two strips (DRV006, DRV013) slide into the HELD bay toward the same runway cell, D2 12:00
`SLOT-JAI-019`. One locks in with a solid bar and a 5:00 ring. The other is **stopped at a "hold short" line**
stamped `TAKEN_BY_OTHER · re-checked at commit`, and it drops back to OFFERED with three new options. A caption
under the runway cell, in 24 px, reads "1 slot · 1 claim row · unique index → the second write is refused".

**How it shows "code decides".** Strips (code) are solid and move only on API truth. Balloons (model) are
soft and never touch the runway. The visual grammar is "the tower clears, the radio talks". Nothing a balloon
says can move a strip.

**Risks.** The ATC metaphor needs one sentence of framing ("think of a control tower"). The strip
animation must be server-driven: keyed DOM diff (round-1 B2) plus CSS transitions, about 4–5 h on top of the
round-1 components.

### Direction E · "X-Ray" (the board through one truck's eyes)
**Concept.** The board stops being a calendar and becomes **a lens**. Select a truck, or let the stage select
whoever is talking. Every slot on the board **re-colours to that truck's feasibility verdict** and prints the
code's own reason in small caps: `OVERWEIGHT`, `REEFER_REQUIRED`, `AFTER_DRIVER_DEADLINE`, `SLOT_TAKEN`,
`DOCK_UNAVAILABLE`, `STARTS_AFTER_LAST_START → needs approval`. The 3 offered options are the only cells left
lit, numbered 1–3, and the same numbers sit on the phone's buttons. Above the board, a one-line **verdict
checklist** (R2) reads "Code checked 79 slots for SHP1006: *n* fit · *n* refused · *n* past" (counts come from the API, never hard-coded). On the right, the
**words column** shows the driver's message and the model's reply. Every dock and time in the reply is
underlined and **linked by a thin line to the lit cell it came from** (D8 makes this guaranteed: every time
and dock in a reply was supplied by code). The reply-check result sits at the end of the line: `D8 ✓ 6/6 facts
supplied by code`.

**Wow moment.** As the driver's Hindi message lands ("भाई शाहपुरा के बाद जाम है, 11:20 तक पहुँचूँगा"), the
board **fades from 79 cells to 3** in about 600 ms, each refused cell stamped with its reason, and then the reply appears
with its digits wired to those 3 cells. Then the race: two lenses (A violet, B teal) overlap on D2 12:00, and
the overlap cell is where one wins and one is refused.

**How it shows "code decides".** The *reasons* are on screen, in code vocabulary, before the model writes
anything. The model's reply is visibly a caption on cells that code lit. It is the most direct possible picture
of rule 1, and it answers the planner's real question, "why these three?" (FR, DD).

**What it needs.** One read-only endpoint, `GET /api/feasibility?shipment_id=SHP1006` (no state change).
It returns `[{slot_id, verdict, reasons[]}]` straight from `domain/feasibility.py`, which already computes
`reasons` per slot [repo: `feasibility.py` lines 79–160, `Reason` enum, `APPROVAL_REASONS`]. That is about 1 h of backend
plus a test, and it needs Aakash's OK, like the other read-only additions in `handoff.md` §3.

**Risks.** The reason labels must match the code exactly (no paraphrase). With 79 cells × reasons, text
gets small: show the reason on hover/tap, and print only the *count* per reason on the projector view.

### Recommendation between them
**E (X-Ray) as the board and stage centrepiece, with D's clearance card on the phone.** E is the cheapest
of the two because it reuses round-1 B's keyed board renderer and just adds a lens. It also shows *reasons*, which
fixes weakness 5, and it gives the race a picture that explains itself. D's strips are lovely, but they cost
animation hours we'd rather spend on voice and languages. Keep the Two Desks palette split (warm = words,
cold = code). It was right; it just needed a hero.

**Fixing the dead first 10 seconds (applies to either direction):** an **attract loop**. When the stage is idle,
it replays the recorded L4 race from `eval/results/demo-run2/` with a "REPLAY · recorded run 2" badge, in Hindi
on phone A and English on phone B, until the presenter presses ①. The stage resets to live on the first click.
It's honest because it is labelled as a replay of a real recorded run.

---

## 4. Extra features, ranked

Effort is build hours for one person who knows the repo, including tests. S ≤ 2 h · M 2–5 h · L > 5 h.

| Rank | Feature | Value (rubric) | Effort | Demo-safe version |
|---|---|---|---|---|
| 1 | **Code-appended digits line** on every booking-related reply: `Dock D4 · Gate 11:50 · Unload 12:00` | CD, CI, DD. Makes every language safe | **S, 1.5 h** | Exactly that. Code appends it after D8 passes, in every language including the template |
| 2 | **X-Ray feasibility lens** (direction E) + `GET /api/feasibility` | DD, CI, FR. Answers "why these 3?" | **M, 4 h** (1 h API + 3 h UI) | Lens on stage for the speaking driver only. Reason counts above the board, per-cell reasons on hover |
| 3 | **Stage attract loop + big race verdict** (replay of demo-run2; 24 px "1 slot · 1 claim · second write refused") | CI, FR. Fixes the dead first 10 s | **S, 2 h** | Replay badge always visible. The first click switches to live |
| 4 | **Voice out (read-aloud)**: 🔊 on each bot message, reads only text that passed D8, plus the digits line | CD. The driver doesn't have to read while driving | **S, 2 h** | Browser `speechSynthesis`, **hi-IN and en-IN only**, on the presenter's Chrome. The button is hidden when no matching voice is installed |
| 5 | **Voice in (push-to-talk dictation)** into the composer, with readback and YES by tap | CD, FE | **M, 3 h** | Browser `SpeechRecognition` in Chrome desktop, hi-IN / en-IN. The transcript lands **editable** in the composer and is never auto-sent. YES stays a button. A recorded fallback is ready |
| 6 | **Hindi on stage**: the scripted race with phone A in Hindi (Devanagari), phone B in Hinglish | CD, FR. Shows the measured 98.9% | **S, 1 h** | Use the existing gold translations of the seed messages as the "Try saying" chips |
| 7 | **Marathi + Punjabi (text)**: enum, prompts, D8 per-script checks, 24-item gold set | CD, FR | **M, 4–5 h** + native-speaker time | Marathi only, if a native speaker verifies 12 messages by Thu night. Otherwise roadmap with the D8 hardening merged anyway |
| 8 | **"Pull the plug" button** on stage: one presenter toggle that makes the LLM fail for the next turn (demo-only setting) | FE. Shows template fallback + LLM_FAILURE hand-off live | **S–M, 2 h** | Presenter-only, dashed, labelled. It needs a `SETUHAUL_DEMO_FAULTS` setting defaulting to off |
| 9 | **Live 10-truck race** button: runs `one_slot_10_drivers` once on a scratch copy and animates 10 strips → 1 CLEARED, 9 refused | CI. "Proves it in front of you" | **M, 4 h** | Demo-safe: **replay** one recorded run from `eval/results/integrity.json` (100/100 runs: 1 CONFIRMED, 9 TAKEN_BY_OTHER), labelled "recorded". The live version runs only on `var/race-*.sqlite`, never the demo DB |
| 10 | **Hand-off card expanded** (`GET /api/handoff/{id}`, already proposed in round 1) | FE | **S, 1.5 h** | Collapsed card works without it (round-1 fallback) |
| — | Bhojpuri | CD | — | See §4.2: input understood, reply in Hindi. No Bhojpuri voice |
| — | WhatsApp voice notes, Sarvam STT/TTS | CD | L | **Roadmap only** (§4.1.4) |

### 4.1 Voice in and out: details

#### 4.1.1 The browser Web Speech API: what really works
- **Recognition (`SpeechRecognition`) is not Baseline.** MDN: "does not work in some of the most widely-used
  browsers", and "on some browsers, speech recognition uses a server-based recognition engine by default. Your
  audio is sent to a web service". On-device mode exists (`processLocally`, `available()`, `install()`) [read MDN].
  Chrome 139 (Aug 2025) shipped on-device Web Speech, letting sites "ensure that neither audio nor transcribed speech
  are sent to a third-party service" [read Chrome 139 notes]. The on-device language list isn't published, and
  language packs are about 60 MB each [search: blink-dev intent to ship].
- **Languages for recognition in Chrome:** a Chromium engineer stated Chrome "supports the same languages currently
  supported by the Google Cloud Speech API" [read, W3C list, 2017]. Google Cloud's current Chirp 3 list includes
  `hi-IN` (GA), `en-IN` (GA), `mr-IN` (Preview) and `pa-Guru-IN` (Preview). **No Bhojpuri** [read Chirp 3 docs].
  So hi-IN and en-IN are the safe bets. mr-IN and pa-IN are plausible but **unverified in the browser**, so test
  them on the demo laptop (10 min: set `recognition.lang`, speak, look at the output).
- **Android Chrome:** recognition goes through the device's Google speech service. Quality varies by device,
  and the mic permission prompt appears inside the page. Don't demo on a phone. Demo on the presenter laptop.
- **Synthesis (`speechSynthesis`) is Baseline "widely available"**, but voices depend on the device. Load them
  on `voiceschanged` [read MDN getVoices]. From the Readium voice catalogue [read raw JSON for hi/mr/bho]:
  - **Chrome desktop:** exactly one Indian voice, "Google हिन्दी" (hi-IN). No Marathi or Punjabi.
    Desktop Chrome's voices "require online access" [read Readium WebSpeech notes].
  - **Edge (online):** Swara/Madhur (hi-IN) and Aarohi/Manohar (mr-IN), very high quality.
  - **macOS/iOS:** Kiyara, Lekha and Neel (hi-IN); Ananya (mr-IN); and **Jaya (bho-IN)**, the only Bhojpuri
    voice anywhere in the catalogue.
  - **Android/ChromeOS:** Google हिन्दी 1–4 (Natural); a Marathi network voice listed for ChromeOS.
  - **Punjabi:** no voices found (`pa.json` did not return valid JSON, so it is probably absent).
  - Android Chrome lists voices whose pack isn't installed and then silently falls back to an English voice
    [read Readium notes]. That's a real trap: a Hindi reply read in an English voice is gibberish.

**Verdict:** voice out in hi-IN + en-IN on the presenter's Chrome desktop is safe. Voice in for hi-IN/en-IN
dictation on the same laptop is demo-able with a fallback. Anything else is roadmap.

#### 4.1.2 Indian STT/TTS providers (no signups, no calls made)
| Provider | STT languages | TTS languages | Price | Notes |
|---|---|---|---|---|
| **Sarvam AI** (Saaras v3/v4 STT, Bulbul TTS) | 22 Indian + English; `hi-IN`, `mr-IN`, `pa-IN` listed; **no Bhojpuri** [read language-codes page]. Code-mixed mode; "transcribe" mode normalises spoken numbers to digits; 30 s per REST call, streaming over WebSocket, batch up to 2 h [read Saaras page] | Bulbul: 11 languages incl. hi, mr, pa, en-IN; **no Bhojpuri**; 2,500 chars per REST call [read Bulbul page] | STT **₹0.49/min** pay-as-you-go; TTS Bulbul v3 ₹3 / 1,000 chars, v4 Flash ₹2 / 1,000; ₹100 free credit on signup [read pricing] | Best fit for Hinglish and Indian numbers. Latency not published. A 30-second voice note costs about ₹0.25 to transcribe |
| **Google Cloud** (Chirp 3 STT, Chirp 3 HD TTS) | hi-IN, en-IN GA; mr-IN, pa-Guru-IN Preview; no Bhojpuri [read] | Chirp 3 HD lists hi-IN, mr-IN and pa-IN (Preview) [search] | Couldn't confirm current per-minute/per-char rates; the pricing pages were truncated when fetched | Mature, but Indian languages other than Hindi are Preview |
| **AI4Bharat IndicConformer** | 22 scheduled languages incl. hi, mr, pa; **no Bhojpuri**; 600M multilingual model; MIT licence; needs AI4Bharat's NeMo fork [read GitHub] | (IndicF5/Indic Parler are separate; not checked) | Free, self-hosted | Needs GPU hosting we don't have on one Fly machine. Roadmap for data sovereignty |
| **Bhashini** (MeitY) | Pipelines over ULCA models; language list not on the API page [read GitBook] | Same | Free, but "**Usage of these APIs shall be for the purposes of PoC only**"; production needs a paid plan [read] | Good for a pilot story, not for a Saturday demo |

**Bhojpuri speech is a research problem, not a product feature.** AI4Bharat's 2025 SRUTI paper reports a
Bhojpuri baseline **WER of 33.3% vs 15% for Hindi**. Bhojpuri has 0 transcribed hours in IndicVoices,
Kathbath and Shrutilipi, 23 h in Vaani and 60 h in ULCA [read arXiv 2506.09653]. One word in three wrong is not
acceptable for times and docks.

#### 4.1.3 Voice safety design (what code must enforce)
Speech becomes text and goes through **exactly the same pipeline** as typed text. Nothing new decides anything.
1. **The transcript is shown before it is sent.** Dictation fills the composer, and the driver (presenter) sees
   and can edit "saade gyarah baje pahunchunga" before pressing Send. Never auto-send in the demo. In the
   WhatsApp roadmap, the bot replies "I heard: ‹transcript›" as the first line.
2. **Times from speech are never trusted alone.** Extraction already resolves "saade gyarah" to 11:30. When the
   source is voice, code tags the ETA confidence one level lower (I2: HIGH → MEDIUM, so +15 min buffer).
   It's a single setting, so STT mishearing "saade gyarah" as "saade barah" can't win a slot the truck can't reach.
   That's a roadmap code change, and it isn't needed for the browser demo, where the transcript is visible.
3. **Readback in digits (R9).** Every hold and confirmation carries the code-appended line `Dock D2 · Gate 11:50
   · Unload 12:00` (feature 1). TTS reads that line, and the digits are on screen.
4. **YES is required, and it's a tap.** `confirm_hold` already needs a clear yes (D7,
   `test_no_booking_without_a_clear_yes`). With voice, keep the YES/No buttons. A spoken "haan" goes through
   extraction like any text, but the demo uses the button (R8: people prefer keypad input for commitments).
5. **TTS reads only text that passed D8**, plus the code-appended digits line. The 🔊 button is attached to the
   reply *after* `reply_check.result ∈ {passed, reworded, template}`. TTS never reads a draft.
6. **TTS reads digits as digits.** For hi-IN, "11:50" is read by the voice's own normaliser, and the result
   varies by voice. Demo-safe: for TTS only, code renders the digits line as `D2 · 11 50` (space, no colon) and
   we listen to it once on the demo laptop. If it sounds wrong, read the English line.

#### 4.1.4 The real WhatsApp path (roadmap slide)
An inbound voice note arrives as `messages[].audio` with `voice: true` and `mime_type: "audio/ogg; codecs=opus"`. You fetch
the media ID to get a URL, then download it with the token [read Meta webhook reference]. Media IDs last 7 days
[search]. Pipeline: download → Sarvam Saaras (code-mixed, digits normalised) → the existing text loop with the
idempotency key `wamid` → reply text (D8) → optional Bulbul TTS voice reply plus the text with the digits line. Cost per
exchange is under ₹1 at list prices. **Keep I3's original reasoning on the slide:** STT failure modes are
real (SRUTI WER), so voice is designed as *input convenience with readback*, never as a source of truth.

**Scope note:** STATUS idea **I3 says voice notes are roadmap only** ("no unused `type=voice` stub"). Features
4–5 are a change to that verdict. They are browser features on the demo surface, not a WhatsApp stub, so they don't
break the "no stubs" rule. Aakash and Rishi need to make that call, and the slide must say "browser dictation in the demo; WhatsApp
voice notes are roadmap".

### 4.2 More languages: details

**Claude's quality.** Anthropic publishes Global-MMLU relative to English for Opus 5.5: **Hindi 99.2%, Bengali 98.6%**.
Marathi, Punjabi and Bhojpuri aren't benchmarked. The docs say Claude is "capable in many languages
beyond those benchmarked… Test with any languages relevant", and recommend native scripts over transliteration
and stating the output language explicitly in the system prompt [read Claude multilingual docs]. Expect
Marathi and Punjabi to be close to Hindi for *extraction*. **Reply wording** in Gurmukhi is the riskier part,
and only a native reader can judge it.

**What changes in code (all small, all testable offline):**
- `agent/extraction.py`: the language enum `["en","hi","hinglish"]` [repo, line 84] gains `"mr"`, `"pa"`
  (Gurmukhi), and `"bho"`. The prompt line at line 43 describes each. The reply language map is
  `bho → hi` (reply in Hindi Devanagari, see below).
- `agent/prompts.py` `WORD_SYSTEM`: add "mr Marathi in Devanagari, pa Punjabi in Gurmukhi". The digits rule
  is unchanged.
- **D8 checker (`agent/replies.py`).** I ran `non_digit_times` on sample strings [repo, local run]:

  | Sample | Caught today? |
  |---|---|
  | Gurmukhi digits `੧੧:੫੦` | **yes** (the non-ASCII-digit rule covers every script) |
  | Marathi digits `११:५०` | **yes** |
  | Bhojpuri `adhai baje` | **yes** (shared Hindi word) |
  | Punjabi `ਸਾਢੇ ਗਿਆਰਾਂ ਵਜੇ` / `saadhe gyaraan vaje` | **no** |
  | Marathi `साडेअकरा वाजता` / `saade akra vajta` | **no** |
  | Bhojpuri `एगारह बजे` / `egarah baje` | **no** (Bhojpuri 11 is *egāraha*, 2 is *dū* [read Wikipedia Bhojpuri numerals]) |

  The impact is narrower than it looks: a reply must still contain every *required* time in ASCII HH:MM, or it fails
  "missing time". The gap is an **extra, unsupplied time in words** slipping through, which is exactly D8's
  job to stop. The fix is about 1.5 h: add a Gurmukhi block boundary like `_DEV`, Marathi `वाजता/वाजले/vajta/vajle`
  and fused `साडे…` forms, Punjabi `ਵਜੇ/vaje`, `ਸਾਢੇ/saadhe`, `ਸਵਾ`, `ਪੌਣੇ`, number words 1–12 in Gurmukhi and
  romanised, and Bhojpuri `egarah/egara, dū, tin, chau/chhav`. Write a test per sample above
  (`test_replies_p9.py` style). **Do this even if the languages ship as roadmap:** it's cheap hardening.
  The word lists must be checked by a native speaker, not by me.
- **Fixed digits line (feature 1).** This is the single best multilingual safety feature: whatever the
  language, the last line is code-built ASCII `Dock D4 · Gate 11:50 · Unload 12:00`. It means a Punjabi reply a judge
  can't read still visibly carries the right facts. It should live in the reply builder after `check`, so
  it's never LLM text and never subject to rewording.
- **Fonts.** Mukta (round 1) covers Latin and Devanagari only. Add **Noto Sans Gurmukhi** from Google Fonts [read]
  for `:lang(pa)`.

**Bhojpuri: the honest shape.** Bhojpuri is mostly written in Devanagari today (historically Kaithi [read
Wikipedia]), and the user base is largely bilingual with Hindi. Recommend: **understand Bhojpuri input, reply in
simple Hindi**, and say so on the slide ("replies in Hindi to Bhojpuri speakers; a native Bhojpuri reply is roadmap,
pending pilot feedback"). No Bhojpuri voice: no STT supports it, and only Apple's Jaya voice can speak it.

**An honest gold test set.**
1. Use the same 12 seed driver messages as `eval/datasets/extraction_gold.json` (36 items today: en/hi/hinglish
   × 12 [repo]), so results are comparable.
2. **A native speaker translates; Claude doesn't.** If Claude both translated and extracted, the test would
   measure Claude agreeing with itself. Ask for natural driver speech, including local time words
   (Marathi "saade akra", Punjabi "saadhe gyaraan vaje", Bhojpuri "egarah baje").
3. **A second native speaker reviews** each item for naturalness, and the expected labels (eta_time,
   delay_minutes) come from the English seed, not from the translator.
4. Record in the dataset's `description`: translator initials, reviewer initials, date, and "not reviewed"
   for any item that wasn't.
5. Report it separately ("Marathi n=12, translated by X, reviewed by Y: n/12"). Never merge it into the 98.9%.
6. Cost: about 12 paid calls per language for `make accuracy` (36 today for 36 items, per STATUS).
   **Without a named native speaker by Thursday night, the language stays roadmap.**

### 4.3 The six other ideas, judged the same way

| Idea | What | Why judges care | Fits "code decides"? | Effort | Risks | Demo-safe minimum |
|---|---|---|---|---|---|---|
| **X-Ray lens** (§3 E) | Per-truck feasibility verdicts on every slot | DD/FR: "why these 3" is the planner's first question | It *is* code deciding, made visible | M 4 h | Label text density | Reason counts + hover |
| **Attract loop + race verdict** | Idle replay of recorded run 2; a big 24 px verdict on the contested cell | CI/FR: the first 10 s | Replay of stored traces only | S 2 h | Must be labelled REPLAY | Badge always on |
| **Hindi on stage** | Phone A speaks Hindi in the race | CD: shows I8 | Unchanged | S 1 h | Live model variance in Hindi wording | Already 98.9% measured; D8 guards replies |
| **Pull-the-plug** | Presenter toggle: the next LLM call raises `LLMFailure` | FE: shows rule 6 + template live | Shows code taking over when the model is gone | S–M 2 h | A demo setting must never reach real traffic | Settings flag default off, presenter-only, plus a test |
| **Live 10-truck race** | Run one integrity race on a scratch DB, animate 10 → 1 | CI: "proof in front of you" | Pure code; no LLM involved | M 4 h | a 10-thread race takes seconds (`make integrity` runs 335 races in about 75 s); must not touch the demo DB | Replay a recorded run from `integrity.json` |
| **Hand-off expanded** | Full record view | FE: "complete hand-off record" | Code-built record | S 1.5 h | Needs Aakash's API OK | Collapsed card |

I1 (outbound "are you on time?" check-in) **stays roadmap**, per the agreed scope table.

---

## 5. Recommended package for Aakash and Rishi (about 1.5 days, ~13 h)

This assumes the round-1 B components (board, phone, trace) get built as planned in `handoff.md`. This
package is the delta on top. Order = build order. Stop wherever time runs out; each item stands alone.

| # | Item | h | Owner suggestion |
|---|---|---|---|
| 1 | Code-appended digits line in all replies + template + tests | 1.5 | backend |
| 2 | D8 per-script hardening (Gurmukhi, Marathi, Bhojpuri word times) + tests, *with word lists checked by a native speaker if one is available* | 1.5 | backend |
| 3 | `GET /api/feasibility` (read-only) + X-Ray lens on board and stage | 4 | 1 h backend, 3 h UI |
| 4 | Stage: attract loop (REPLAY badge) + big race verdict + phone A in Hindi | 3 | UI |
| 5 | Voice out: 🔊 on D8-passed replies, hi-IN/en-IN `speechSynthesis`, hidden if no voice | 1.5 | UI |
| 6 | Voice in: push-to-talk dictation into the composer (hi-IN/en-IN), editable, no auto-send, YES stays a tap | 1.5–2 | UI |
| | **Total** | **~13–13.5** | |

**Explicitly not in the package:** Marathi/Punjabi replies (unless a native verifier turns up by Thu night;
then +3 h for enum, prompts and a 12-item Marathi gold set), the live 10-truck race (the replay is in item 4's
budget only if time allows), pull-the-plug, the Tower strips animation.

**Decisions this needs:** (a) approve the read-only `/api/feasibility` endpoint (Aakash), (b) revise I3 from
"roadmap only" to "browser read-aloud and dictation in the demo; WhatsApp voice is roadmap" (Aakash and Rishi),
(c) add decision-register entries for the digits line (D8 extension) and voice safety, when built.

**Demo-day checks (15 min, Sat morning, on the presenter laptop):** `speechSynthesis.getVoices()` shows
"Google हिन्दी". Dictate "saade gyarah baje pahunchunga" in hi-IN and check the transcript. Make sure the mic permission is
granted for the Fly origin. Test with Wi-Fi on (Chrome's voices and recognition are online by default).

---

## 6. What stays roadmap (say so on the slide)
- **WhatsApp voice notes** in and out (Sarvam Saaras + Bulbul, about ₹1 per exchange), with readback and ETA confidence
  lowered for voice-sourced times.
- **Marathi and Punjabi replies** until a native-verified gold set exists. **Bhojpuri replies** (Hindi replies for now).
- **Bhojpuri speech:** no STT supports it. Research-grade WER is 29–33%.
- **On-device/sovereign STT** (IndicConformer on a GPU, or Chrome `processLocally`), and Bhashini (PoC-only terms).
- **I1 check-in**, the Tower strips direction, and the live 10-truck race (if not built).

---

## 7. Sources

**Opened [read]**
- Apple Developer, *Behind the Design: Flighty* — https://developer.apple.com/news/?id=970ncww4
- Smashing Magazine, *Practical Interface Patterns For AI Transparency (Part 2)*, May 2026 — https://smashingmagazine.com/2026/05/practical-interface-patterns-ai-transparency/
- Smashing Magazine, *Designing For Agentic AI: Practical UX Patterns*, Feb 2026 — https://smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/
- ThePrint, voice-based banking for low-literate Indians — https://theprint.in/ground-reports/voice-based-banking-for-low-literate-indians/2610584
- Meta, WhatsApp interactive reply buttons — https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/interactive-reply-buttons-messages
- Meta, WhatsApp inbound audio webhook reference — https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/audio/
- MDN, SpeechRecognition — https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition
- MDN, SpeechSynthesis.getVoices() — https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis/getVoices
- Chrome 139 release notes (on-device Web Speech) — https://developer.chrome.com/release-notes/139
- W3C public-speech-api, Glen Shires on Chrome's recognition languages (2017) — https://lists.w3.org/Archives/Public/public-speech-api/2017Sep/0001.html
- Readium, SpeechSynthesis in browsers and OSes — https://readium.org/speech/docs/WebSpeech.html
- Readium voice catalogue JSON (hi, mr, bho; pa unparseable) — https://raw.githubusercontent.com/readium/speech/main/json/hi.json · https://raw.githubusercontent.com/readium/speech/main/json/mr.json · https://raw.githubusercontent.com/readium/speech/main/json/bho.json
- Web Speech recommended voices (README, now points to Readium) — https://hadriengardeur.github.io/web-speech-recommended-voices
- Google Cloud, Chirp 3 transcription (languages) — https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3
- Sarvam, pricing — https://docs.sarvam.ai/api/pricing
- Sarvam, STT language codes — https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/how-to/specify-language-codes
- Sarvam, Saaras model — https://docs.sarvam.ai/api/getting-started/models/saaras.md
- Sarvam, Bulbul model — https://docs.sarvam.ai/api/getting-started/models/bulbul.md
- AI4Bharat, IndicConformerASR (GitHub) — https://github.com/AI4Bharat/IndicConformerASR
- AI4Bharat et al., SRUTI / Bhojpuri ASR (arXiv 2506.09653) — https://arxiv.org/html/2506.09653v1
- Hugging Face, AI4Bharat Bhojpuri & Hindi rural women ASR collection — https://huggingface.co/collections/ai4bharat/bhojpuri-and-hindi-rural-women-asr
- Bhashini API docs (GitBook) — https://bhashini.gitbook.io/bhashini-apis/
- Anthropic, Claude multilingual support — https://platform.claude.com/docs/en/build-with-claude/multilingual-support
- Wikipedia, Bhojpuri numerals — https://en.wikipedia.org/wiki/Bhojpuri_numerals
- Google Fonts, Noto Sans Gurmukhi — https://fonts.google.com/noto/specimen/Noto+Sans+Gurmukhi
- Google Cloud TTS and STT pricing pages — https://cloud.google.com/text-to-speech/pricing · https://cloud.google.com/speech-to-text/pricing (opened, but the rate tables were truncated, so **no prices are quoted from them**)

**Search-result summaries only [search]**
- arXiv 2510.04452, computer-use agent UX (reasoning most useful post-hoc) — https://arxiv.org/pdf/2510.04452
- arXiv 2512.00742, UIs for AI agent governance (faithfulness of shown reasoning) — https://arxiv.org/pdf/2512.00742
- dev.to, *8 agent UI patterns* — https://dev.to/khiem_nguyen_cb052493dab2/8-agent-ui-patterns-52d
- Microsoft Research, mobile interfaces for low-literacy users — https://www.microsoft.com/en-us/research/?p=161317
- Patel et al., Avaaj Otalo (2010) — https://collablab.northwestern.edu/CollabolabDistro/nucmc/PatelEtAl-AvaajOtalo-VoiceForumForSmallFarmers-2010.pdf
- FAA/DOT readback studies — https://rosap.ntl.bts.gov/view/dot/8659/dot_8659_DS1.pdf ; FAA Safety *Readback/Hearback* (downloaded, but text not extractable) — https://www.faasafety.gov/files/events/GL/GL05/2007/GL0515272/Readback___Hearback.pdf
- Chromium blink-dev, *Intent to Ship: On-device Web Speech API* (language packs ~60 MB) — https://groups.google.com/a/chromium.org/g/blink-dev/c/VNOok2dbmHM
- Google Cloud Chirp 3 HD voices (mr-IN, pa-IN Preview) — https://docs.cloud.google.com/text-to-speech/docs/chirp3-hd
- WhatsApp media ID 7-day availability — https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media

**Repo evidence [repo]:** `src/setuhaul/agent/replies.py` (D8; the per-script probe in §4.2 was run locally
and changed nothing), `agent/extraction.py` (language enum, line 84), `agent/prompts.py` (`WORD_SYSTEM`),
`domain/feasibility.py` (`Reason`, per-slot reasons), `eval/datasets/extraction_gold.json` (36 items),
`eval/results/integrity.json` (`one_slot_10_drivers`: 100 runs, 100 CONFIRMED / 900 TAKEN_BY_OTHER), decision
register D8 and D13–D16, STATUS scope table (I1, I3, I8), and round-1 mockups on `origin/ui-design` (rendered at 1440×900).
