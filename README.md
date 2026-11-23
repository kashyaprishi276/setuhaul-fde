# SetuHaul Driver Exception Service

A conversational service that drivers message when they run late. It reschedules dock
appointments at SetuHaul facilities and proves it never double-books a slot when many drivers
compete for the same capacity. Code decides capacity; the LLM only extracts facts, picks a tool
and words replies. Brief: [docs/brief.pdf](docs/brief.pdf). Working rules: [CLAUDE.md](CLAUDE.md).
Progress and who is doing what: [STATUS.md](STATUS.md).

## Quickstart

Requires Python 3.12 in `.venv/` at the repo root and the `sqlite3` CLI.

```sh
make setup   # install pinned deps into .venv
make db      # rebuild data/setuhaul.sqlite from data/setuhaul_schema_and_seed.sql
make test    # all tests except those marked `llm`
make lint    # ruff check + ruff format --check
```

Other targets: `make audit`, `make profile`, `make test-llm`, `make integrity`, `make scenarios`, `make demo`.

## Library versions

| Library | Version | Purpose |
|---|---|---|
| pytest | 9.2.0 | test runner |
| ruff | 0.17.4 | lint and format |
| pydantic | 2.14.3 | typed contracts for domain functions and tools |
| anthropic | 2.13.0 | Claude Messages API client (extraction, tool choice, reply wording) |
| fastapi | 0.165.0 | hosted web app: driver chat and live dock board |
| uvicorn | 0.54.0 | ASGI server for the web app |
| PyYAML | 6.0.4 | scripted scenario files (`scenarios/L1–L6`) |

Transitive pins are in [requirements.txt](requirements.txt). The DB layer uses the stdlib `sqlite3`.

## Configuration

All settings come from `SETUHAUL_*` environment variables with safe defaults. See
[.env.example](.env.example). Secrets belong in `.env` (git-ignored), never in code.

---

## Deliverables

### 1. Problem Definition Sheet and data audit
Audit: done. Start with [audit/findings.md](audit/findings.md): a top-5 summary in plain
language, then 30 findings, each proved by a read-only query.

- `audit/A01_*.sql` … `A30_*.sql`: one issue each. A comment header gives the issue, why it
  matters, the brief decisions it affects, the seed IDs, severity, impact, basis and the exact
  rows the query returns.
- `audit/C01_*.sql` … `C13_*.sql`: clean checks that return no rows today.
- `audit/ladder/L1_*.sql` … `L7_*.sql`: the brief's ladder of situations, one query per level.
- `audit/profile.md`: row counts, nulls, enum values and time ranges for all 18 tables.

```sh
make audit   # regenerate profile.md and run every query read-only into audit/out/*.csv
```

Audit SQL is `SELECT`/`WITH` only, enforced by `tests/unit/test_audit_readonly.py`.
`tests/integration/test_audit.py` checks that each query returns the documented rows on a
working copy, and that `findings.md` agrees with the query headers.
`tests/integration/test_index_gaps.py` shows what the two partial unique indexes do not
prevent.

Problem Definition Sheet: done. See [docs/problem-definition.md](docs/problem-definition.md).

### 2. Decision register
TBD: `docs/decision-register.md`.

### 3. Working prototype
TBD: `src/setuhaul/` (conversation layer, tools, slot state).

### 4. Scenario run
TBD: `scenarios/`, outputs in `eval/out/` via `make scenarios`.

### 5. Integrity proof
TBD: `tests/concurrency/`, run with `make integrity`.

### 6. Client readout
TBD: `docs/client-readout.md`.

### Optional: scheduling tool
TBD.
