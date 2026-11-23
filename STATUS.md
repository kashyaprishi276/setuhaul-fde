# STATUS

The shared progress log for this repo. Read it before you start, and update it before you push.

**Last updated:** 2026-11-24 by Rishi
**Repo:** https://github.com/kashyaprishi276/setuhaul-fde (private) · **Branch:** `main` · **Tests:** `make test` → 296 passed · **Lint:** run `make lint` before pushing

---

## Where we are

| # | Deliverable | State | Where |
|---|---|---|---|
| 1a | Data audit | ✅ Done | [audit/findings.md](audit/findings.md): 30 findings (A01–A30), 13 clean checks (C01–C13), ladder L1–L7 |
| 1b | Problem Definition Sheet | ✅ Done | [docs/problem-definition.md](docs/problem-definition.md), plus [discovery-script.md](docs/discovery-script.md) and [mentor-qa.md](docs/mentor-qa.md) |
| 2 | Decision register | ⬜ Not started | `docs/decision-register.md` |
| — | State model doc | ⬜ Not started | `docs/state-model.md` (CLAUDE.md says to keep it in sync with the slot lifecycle) |
| 3 | Working prototype | 🟡 Scaffold only | `src/setuhaul/`: `clock`, `config`, `log`, `db` work. Every file in `domain/`, `agent/` and `tools/`, plus `escalation.py`, is a one-line stub |
| 4 | Scenario run | ⬜ Not started | `scenarios/`, `make scenarios` → `eval/out/` |
| 5 | Integrity proof | ⬜ Not started | `tests/concurrency/`, `make integrity` |
| 6 | Client readout | ⬜ Not started | `docs/client-readout.md` |

Legend: ✅ done · 🟡 in progress · ⬜ not started · 🔒 blocked

## In progress right now

Nothing is claimed. Before you start a task, put your name next to it here and push, so we
don't both build the same thing.

| Task | Who | Started | Notes |
|---|---|---|---|
| | | | |

## Next up (in order)

1. **`docs/state-model.md`**: slot lifecycle `available → held (TTL) → confirmed`,
   `held → expired | released`, `confirmed → cancelled`. Needs both of us to agree (CLAUDE.md:
   approval required for anything touching the state model).
2. **`docs/decision-register.md`**: first entries for the 13 brief decisions (brief p. 8).
   Mark the ones still waiting on open questions U2, U4 and U5 below.
3. **`domain/feasibility.py`**, test first: dock type, weight (A15), opening hours, RULE005
   (A17), dock outages (A10). Pure functions, no I/O.
4. **`domain/holds.py` + `domain/booking.py`**: `BEGIN IMMEDIATE`, conditional writes,
   re-check at commit, idempotency keys.
5. **`tests/concurrency/`**: the integrity proof (the L4 case: five trucks, two noon slots).
6. Then `eta.py`, `priority.py`, `escalation.py`, the tools, and the agent loop.

## Open questions (we can't decide these from the data)

The full list is U1–U12 in [docs/problem-definition.md](docs/problem-definition.md#unknowns-questions-for-setuhauls-head-of-operations).
These block code:

| ID | Question | Blocks | Working assumption until answered |
|---|---|---|---|
| U2 | Priority policy when two late trucks want one slot | `priority.py` | _not yet chosen; record it in the decision register_ |
| U4 | How long a hold lasts | `holds.py` TTL | _not yet chosen_ |
| U5 | RULE005: does 21:00 mean slot start or actual unload start? | `feasibility.py` | _not yet chosen_ |
| U3 | After-hours owner at Jaipur (A22, A30) | `escalation.py` | _not yet chosen_ |

## Ideas under discussion

Not decided yet. Rishi and Aakash discuss each one, then it becomes a decision-register entry
(or gets dropped). Numbers marked *assumed* need the planner to confirm them.

| # | Idea | Answers | Open question | Suggested tier |
|---|---|---|---|---|
| I1 | **"Are you on time?" check-in.** A WhatsApp message with **[Yes] [No, running late]** buttons, sent about 90 min before the slot. *Yes* is logged as a driver-declared ETA (not proof). *No* opens the chat. The driver can share their location if they choose, but we keep it as evidence and don't turn it into an ETA. No driver app: the brief says there's no GPS (p. 1) | Earlier warning means more free slots, so a spike is spread out | How long before the slot? What if the driver doesn't reply? Location needs consent (DPDP Act) | Layer 2 (show in the scenario run as a `SYSTEM` message) |
| I2 | **ETA confidence becomes a time range.** The data already has `eta_updates.confidence_code` LOW/MEDIUM/HIGH (SHP1013 and SHP1017 are LOW, SHP1006 is MEDIUM). Code sets the level: an exact time with the cause fixed is HIGH, a vague time ("late by an hour", "around") is LOW, and a breakdown not yet fixed means we ask the driver. Feasibility uses the **late end** of the range | Decision 3 | Buffer sizes: *assumed* HIGH +0, MEDIUM +15, LOW +30 min | Core |
| I3 | **Voice notes.** Voice goes to speech-to-text, then into the same extraction step as typed text. The understood time is always repeated back in digits and confirmed by a tap before anything is held. If the transcript is unclear, we ask instead of guessing | Low text literacy (an assumption, not in the data) | Which speech-to-text service, and does it handle Hindi number words ("saade gyarah")? | Layer 3. The prototype has a hook (`type=voice`, `transcript`); speech-to-text itself is on the roadmap |
| I4 | **Dock turnover buffer.** The dock needs time to clear before the next truck: `DOCK_TURNOVER_MIN`, *assumed* 10. Slots are a fixed 1-hour grid that the warehouse owns, so the buffer must fit **inside** the slot; we don't shift the next slot to 12:40 | Decision 4 | Real turnover per facility | Core |
| I5 | **Unloads longer than one slot.** With the 10-min buffer, **13 of 21** shipments no longer fit in a 60-min slot (6 already don't without it, see A13). The schema allows only one current appointment per shipment | Decisions 4 and 6 | (a) Book the slot and **block the next slot on the same dock** in the same transaction (suggested), or (b) escalate. **Touches the state model, so both must agree** | Core |
| I6 | **Late-evening approval.** Jaipur is open 06:00–22:00. RULE005: no new unload start after 21:00 without manual approval. A start after 21:00, or a finish after 22:00 (*assumed*), needs a person. Jaipur has **no after-hours owner** (A30, A22), so: offer the earliest feasible slot tomorrow as the default, send the approval request at the same time, and keep tomorrow's slot if nobody answers. **Reefer/perishable loads skip this and go straight to urgent escalation** (SHP1015, L6) | Decisions 10 and 12 | U5 (slot start vs actual start; we read it as actual start, the stricter reading), the approval deadline, and who approves | Core |
| I7 | **Gate-to-dock time and a "reach the gate by" time.** `GATE_TO_DOCK_MIN`, *assumed* 10, per facility. Unload starts at the slot start or at (gate arrival + 10), whichever is later. The driver is told: *"Dock D4 booked. Reach the gate by 11:20. Unloading starts 11:30."* | Decisions 4 and 11 | Real gate-to-dock time per facility (Gurugram is a cross-dock) | Core |
| I8 | **Multilingual: English, Hindi and Hinglish.** Only extraction and reply wording change; the capacity code stays the same. Build a test set by translating the 12 seed driver messages and report extraction accuracy (this fills mentor weak point #11). Confirmations always give digits and the dock | Mentor weak point #11 | The seed is 100% English and there's no language field: label it an assumption | Layer 3 |
| I9 | **Driver adoption: designed so drivers need no training.** WhatsApp (no app), numbered replies, the driver's own language, never asking for facts the DB has, a 60-second Hindi explainer sent by the carrier, a cab sticker with a QR code, always a way to reach a human, and we measure the chat-vs-call share in a pilot. Chat users get **no** priority over callers (fairness). For the slides, say "limited text literacy" | Client readout and the presentation | Add an unknown (U13: drivers' phones, languages and literacy) and a discovery question | Readout and slides |

**Combined timing rule (I2 + I4 + I6 + I7)**, for discussion:

```
arrival at gate = late end of the ETA range
unload starts   = max(slot start, arrival at gate + GATE_TO_DOCK_MIN)
unload finishes = unload starts + shipments.expected_unload_min + DOCK_TURNOVER_MIN
feasible only if  unload finishes <= slot end          (else I5: block next slot, or reject)
             and  unload starts   <= slot start + no-show grace   (RULE002: 30 min at Jaipur)
             and  unload starts   <= 21:00, finishes <= 22:00     (else I6: human approval)
             and  dock type, weight (A15), outages (A10), hours, the driver's latest finish …
```

## Session log

Newest first. One entry per working session: what you did, what's left half-done, and
anything the next person must know.

### 2026-11-24 · Rishi (later)
- Discussed product ideas and logged them as I1–I9 under *Ideas under discussion*. None is decided yet.
- **Aakash:** please read I1–I9 before we write `docs/state-model.md`. I5 (multi-slot booking)
  and I6 (after-hours approval) change the state model, so we need to agree on them first.

### 2026-11-24 · Rishi
- Added this STATUS.md.
- State: audit and Problem Definition Sheet done (commits `d88eb39` … `edbd3df`). No prototype code yet.
- Created the private repo https://github.com/kashyaprishi276/setuhaul-fde and pushed `main`.
- Invited Aakash as a collaborator (write access). **Aakash:** accept the invite, then
  `git clone https://github.com/kashyaprishi276/setuhaul-fde.git && cd setuhaul-fde`,
  create `.venv` with Python 3.12, and run `make setup && make db && make test` (expect 296 passed).

---

## How we work together

1. **Start:** `git pull`, read this file, run `make db && make test`.
2. **Claim:** add your row to *In progress right now* and push it before you write code.
3. **Work:** follow [CLAUDE.md](CLAUDE.md). Write the test first, cite seed IDs, and log each
   design choice in the decision register.
4. **Finish:** `make test && make lint`, then update this file (the table, *Next up*, a session
   log entry, and clear your claim) **in the same commit as the work**, then push.
5. **Leaving something half-done?** Say exactly where it stopped in the session log: file,
   failing test, next step.

Never edit `data/setuhaul_schema_and_seed.sql` or `data/setuhaul.sqlite`.
