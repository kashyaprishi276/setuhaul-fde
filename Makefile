PY      := .venv/bin/python
# Real-model targets read secrets from .env (never committed). Used by test-llm, accuracy, demo.
LOAD_ENV := set -a; [ -f .env ] && . ./.env; set +a;
SEED_SQL := data/setuhaul_schema_and_seed.sql
SEED_DB  := data/setuhaul.sqlite

.PHONY: setup db test test-llm accuracy rescore integrity scenarios demo lint profile audit web schedule

setup:
	@test -x $(PY) || { echo "error: $(PY) not found; create the .venv in the repo root first"; exit 1; }
	$(PY) -m pip install -r requirements.txt

db:
	rm -f $(SEED_DB).tmp
	sqlite3 -bail $(SEED_DB).tmp < $(SEED_SQL)
	mv $(SEED_DB).tmp $(SEED_DB)
	@sqlite3 $(SEED_DB) "SELECT type, COUNT(*) FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' GROUP BY type ORDER BY type;"

test:
	$(PY) -m pytest -m "not llm"

# Exit code 5 = no tests collected; acceptable until LLM tests exist.
test-llm:
	$(LOAD_ENV) $(PY) -m pytest -m llm; rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 5 ]

# Read-only profile of every table (row counts, nulls, enum values, time ranges).
profile:
	@test -f $(SEED_DB) || { echo "error: $(SEED_DB) not found; run 'make db' first"; exit 1; }
	$(PY) scripts/profile_db.py --db $(SEED_DB) --out audit/profile.md

# Run every audit query against the seed DB opened read-only (sqlite3 -readonly).
# Results go to audit/out/ (git-ignored), one CSV per query, mirroring audit/'s layout.
# Stale CSVs (e.g. from a renamed query) are cleared before each run.
audit: profile
	@mkdir -p audit/out
	@find audit/out -name '*.csv' -delete
	@for f in audit/[AC][0-9][0-9]_*.sql audit/ladder/*.sql; do \
	  [ -f "$$f" ] || continue; \
	  out="audit/out/$${f#audit/}"; out="$${out%.sql}.csv"; mkdir -p "$$(dirname "$$out")"; \
	  sqlite3 -readonly -bail -header -csv $(SEED_DB) < "$$f" > "$$out" \
	    || { echo "FAILED: $$f"; exit 1; }; \
	  printf '%5s rows  %s\n' "$$(tail -n +2 "$$out" | wc -l | tr -d ' ')" "$$f"; \
	done

lint:
	$(PY) -m ruff check . && $(PY) -m ruff format --check .

# Integrity proof (decision 13): concurrent races, 100 runs per race type (50 drivers: 10 runs;
# retries: 25), invariants checked after every run, results in eval/results/integrity.json.
integrity:
	SETUHAUL_INTEGRITY_RUNS=100 SETUHAUL_WRITE_INTEGRITY=1 $(PY) -m pytest -m concurrency -q

# Replay scenarios/L1–L6 offline (scripted FakeLLM, real domain + DB). Writes
# eval/out/transcripts/*.md and eval/out/scenarios.json; exits non-zero if any scenario fails.
scenarios:
	@test -f $(SEED_DB) || { echo "error: $(SEED_DB) not found; run 'make db' first"; exit 1; }
	PYTHONPATH=src $(PY) -m setuhaul.scenarios

# Facility scheduler (decision 8): FCFS vs SCORED_DISPATCH for Jaipur at 10:15, L7 and L4.
# Proposes only, never books. Writes eval/results/scheduling.json.
schedule:
	@test -f $(SEED_DB) || { echo "error: $(SEED_DB) not found; run 'make db' first"; exit 1; }
	PYTHONPATH=src $(PY) -m setuhaul.scheduling.run

# Extraction accuracy per language: 36 real calls -> eval/results/multilingual.json (costs money).
accuracy:
	$(LOAD_ENV) PYTHONPATH=src $(PY) -m setuhaul.evaluation.extraction

# Re-score the stored accuracy report offline (free): eval/results/multilingual-rescored.json.
rescore:
	PYTHONPATH=src $(PY) -m setuhaul.evaluation.extraction --rescore eval/results/multilingual.json --out eval/results/multilingual-rescored.json

# Replay scenarios/L1–L6 against the REAL model (costs money; needs .env). The YAML's facts and
# choices are ignored; outcomes, invariants, calls, tokens and reply-check failures are recorded in
# eval/out/demo/transcripts/*.md and eval/results/demo.json. `make demo ARGS=--dry-run` only
# prints the call count; `ARGS="--only L4"` runs one scenario.
demo:
	@test -f $(SEED_DB) || { echo "error: $(SEED_DB) not found; run 'make db' first"; exit 1; }
	$(LOAD_ENV) PYTHONPATH=src $(PY) -m setuhaul.demo $(ARGS)

# Hosted demo locally: driver chat at /chat, live dock board at /board.
web:
	@test -f $(SEED_DB) || { echo "error: $(SEED_DB) not found; run 'make db' first"; exit 1; }
	PYTHONPATH=src $(PY) -m setuhaul.web
