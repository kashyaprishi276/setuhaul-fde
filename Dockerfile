# Hosted demo image (decision D12). Builds the seed DB from the committed .sql at build time;
# each container start makes a fresh migrated working copy from it.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ src/
# Read-only UI data (D17): the integrity report, the recorded L4 replay, the Hindi "try saying" line.
# The endpoints fall back (404, the page says so) if any of these is missing.
COPY eval/results/integrity.json eval/results/integrity.json
COPY eval/results/demo-run2/demo.json eval/results/demo-run2/demo.json
COPY eval/datasets/extraction_gold.json eval/datasets/extraction_gold.json
COPY scripts/build_db.py scripts/build_db.py
COPY data/setuhaul_schema_and_seed.sql data/setuhaul_schema_and_seed.sql
RUN python scripts/build_db.py data/setuhaul_schema_and_seed.sql data/setuhaul.sqlite \
    && useradd --create-home app && mkdir -p var && chown -R app /app/var
USER app

EXPOSE 8000
CMD ["python", "-m", "setuhaul.web"]
