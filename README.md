# SetuHaul Driver Exception Service

A conversational service that drivers message when they run late. It reschedules dock
appointments at SetuHaul facilities and proves it never double-books a slot when many drivers
compete for the same capacity. Code decides capacity; the LLM only extracts facts, picks a tool
and words replies. Brief: [docs/brief.pdf](docs/brief.pdf). Working rules: [CLAUDE.md](CLAUDE.md).

## Quickstart

Requires Python 3.12 in `.venv/` at the repo root and the `sqlite3` CLI.

```sh
make setup   # install pinned deps into .venv
make db      # rebuild data/setuhaul.sqlite from data/setuhaul_schema_and_seed.sql
make test    # all tests except those marked `llm`
make lint    # ruff check + ruff format --check
```

Other targets: `make test-llm`, `make integrity`, `make scenarios`, `make demo`.

## Library versions

| Library | Version | Purpose |
|---|---|---|
| pytest | 9.2.0 | test runner |
| ruff | 0.17.4 | lint and format |
| pydantic | 2.14.3 | typed tool inputs/outputs (not used yet) |

Transitive pins are in [requirements.txt](requirements.txt). The DB layer uses the stdlib `sqlite3`.

## Configuration

All settings come from `SETUHAUL_*` environment variables with safe defaults. See
[.env.example](.env.example). Secrets belong in `.env` (git-ignored), never in code.

---

## Deliverables

### 1. Problem Definition Sheet and data audit
TBD: `docs/problem-definition.md`, `audit/` (numbered SQL queries + `findings.md`).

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
