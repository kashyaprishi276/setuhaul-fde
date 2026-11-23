# Scheduler spec (P11, decision 8): the work order for a fresh agent

Build `src/setuhaul/scheduling/` (`propose_sequence`, stub in place) on a branch `p11-scheduler`
from `main`, **after Track A is merged** (it reuses `repo`, `domain.eta`, `domain.feasibility`).
Read CLAUDE.md, [state-model.md](state-model.md), [decision-register.md](decision-register.md)
§8 and brief p. 10 first. Don't change `contracts.py` (`SequenceProposal` is already defined).
Never merge to `main`: push the branch and report.

## What it is
The chat agent handles one driver. The scheduler looks at **one facility and every live truck at
once**, and **proposes** an order. It reads structured data only (never driver text), and it
**never books**: a proposal goes to a person (the hand-off record) or to the planner.

## The model (brief p. 10)

| Business | Model | Source |
|---|---|---|
| Live truck for the facility, not COMPLETED, CANCELLED or IN_DOCK | job | `repo` |
| Dock | machine. Compatible docks come from `domain.feasibility`, never re-derived | `FacilitySnapshot.docks` |
| Arrival | release `r`: gate-in + gate-to-dock if checked in, otherwise `eta.latest` + gate-to-dock, and never before `now` | `domain.eta`, settings |
| Unload | processing `p` = `expected_unload_min` + `dock_turnover_min` | shipment, settings |
| Promise | due `d` = the current live appointment's slot start + no-show grace; with no appointment, `original_eta` + gate-to-dock | appointments |
| Truck already unloading (SHP1002, IN_PROGRESS) | **fixed**: its claims stay, and it's never moved | slot_claims |

Assignments stay **on the warehouse's slot grid**, so every assignment is a `SlotOption` from
`feasibility.evaluate_options` with verdict FEASIBLE. Before planning, build a *planning
snapshot*: the facility snapshot with the planned jobs' own claims removed. Keep the claims of
fixed work and of trucks outside the set. Add each assignment's claims as you go, so two
assignments can never share a slot.

## The objective, in plain words
**Less waiting, fewer missed appointments, fewer changes to slots already promised to drivers.**

```
total = waiting_min + 60 × missed + 30 × changed + 240 × unassigned
  waiting_min  Σ (unload_start − r) over assigned jobs
  missed       jobs whose unload_start > d
  changed      jobs with a promise whose assigned first slot ≠ their promised slot
  unassigned   jobs with no FEASIBLE option today (they become escalations, NEEDS_APPROVAL listed)
```

The weights are **our assumption**: missing an appointment costs as much as an hour of waiting,
breaking a promise costs half an hour, and leaving a truck with no answer costs four hours. They
are module constants with this explanation, recorded in decision 8 as a question for the planner.
**Don't tune the weights to win the comparison.**

## Two rules to compare
1. **`FCFS` (baseline):** jobs in order of release `r` (tie: shipment_id). Each takes its
   earliest FEASIBLE option.
2. **`SCORED_DISPATCH`:** order the jobs by
   1. **protected first:** a job whose promised slot is still FEASIBLE keeps it, which costs
      nothing to keep and nothing to change
   2. **fewest compatible docks first:** reefer and heavy trucks have the fewest choices
   3. **least slack, weighted by priority:** `(d − r − p) − 30 × prio`, with CRITICAL=3,
      HIGH=2, NORMAL=1, LOW=0
   4. **release `r`**

   Then each job takes its earliest FEASIBLE option.

Both are greedy and transparent. Move to CP-SAT **only** if you can explain the gain over this
in one sentence (brief p. 10). Otherwise, don't.

## Deliverables
1. `scheduling/__init__.py` `propose_sequence(snapshot, trucks, now, settings, rule)` returning
   `SequenceProposal` (assignments, unassigned, `score` = the four terms + total). Pure: no I/O,
   no clock.
2. A loader `scheduling/run.py`: build the jobs for a facility from the DB (repo + eta), run both
   rules, and write **`eval/results/scheduling.json`** for:
   - Jaipur at **10:15** (D0): all live trucks
   - the L7 subset: SHP1002 (fixed), SHP1003, SHP1004, SHP1006
   - the L4 subset: SHP1006, SHP1009, SHP1012, SHP1013, SHP1014

   Plus `make schedule`.
3. Tests (cite seed IDs):
   - SHP1002 is never moved
   - no two assignments share a slot, and no assignment lands on an already-claimed slot
   - every assignment is FEASIBLE
   - unassigned jobs are listed
   - deterministic output
   - the score arithmetic is checked by hand on a 3-truck case
   - the comparison numbers are asserted as computed, not as "scored beats FCFS". If FCFS wins
     somewhere, report it honestly
4. Tool wiring: `tools.propose_sequence` (Track B left a stub) calls it. **Add it to the allowed
   tools in `IDENTIFIED` and `OPTIONS_SHOWN`** (agent/state.py), used when `search_options` finds
   nothing FEASIBLE. Its proposal goes into the hand-off record's `recommended_action`. Update
   state-model §3 to match.
5. Decision register §8: answer, evidence links and the comparison table. Update the readout's
   ⏳ scheduler row.

**Done when:** `make test && make lint && make schedule` are green, `eval/results/scheduling.json`
is committed, and the branch is pushed.
