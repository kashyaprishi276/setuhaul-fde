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

## Session log

Newest first. One entry per working session: what you did, what's left half-done, and
anything the next person must know.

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
