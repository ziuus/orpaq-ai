# Orpaq AI

> **Local lead management and research dashboard** — Stores business research, website assessments and heuristic lead scores. Automated discovery requires a separately installed worker.

> Building this in the open — if it saves you time, a star helps others find it.
> Found a bug, or have an idea? [Open an issue](https://github.com/ziuus/orpaq-ai/issues).
> New here? Start with a [good first issue](https://github.com/ziuus/orpaq-ai/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).
> New lead sources and scoring ideas welcome.

## What it does

1. **Discovers** businesses from Google Maps (name, phone, website)
2. **Analyzes** websites for quality (PageSpeed, mobile-friendliness)
3. **Scores** leads (HOT/Medium/Low) based on upgrade opportunity
4. **Outreach** — generates personalized messages for each lead
5. **Dashboard** — Clean, performant, and minimal UI to view, filter, export leads, and trigger WhatsApp outreach directly via local bridge (port `10086`).

The SQLite dashboard and scoring algorithm run locally. The current discovery endpoint delegates to a separately installed research worker; it is not bundled in this repository. The legacy API-provider discovery and website-analysis services may require external services and credentials. This checkout alone does not establish free, standalone discovery.

## Quick start

```bash
# 1. Start the backend
cd backend
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2. Start the frontend
cd frontend
npm run dev

# 3. Discover leads
python3 ~/.hermes/scripts/orpaq-research.py full "Kochi" "gyms" --max 20
```

Open http://localhost:3001 (frontend) or hit http://localhost:8000/api/v1 (API).

### Local research worker contract

The dashboard's `POST /api/v1/run-pipeline` requires an independently installed
`~/.hermes/scripts/orpaq-research.py` supporting the existing `full` command and
`--run-id`. A missing worker returns HTTP 503 rather than creating a successful
run. The API starts the worker with the resolved `SQLITE_PATH` and expects that
worker to update the **same** pipeline run ID in that SQLite database, setting
its final status to `completed` or `failed` and reporting actual counts. A
nonzero process exit, timeout, or absent terminal acknowledgment is marked
failed. A zero-lead result may be legitimate; do not infer a lead was generated
from a completed status. Existing separate fetch/analyze endpoints are not
covered by this completion contract. The worker itself is not supplied or
validated here; do not start external discovery or paid providers solely on the
basis of this API response.

Offline regression (no external requests or discovery worker required):

```bash
cd backend
python -m unittest tests.test_pipeline_status -v
```

This test uses a temporary SQLite file and harmless child processes. A
background process interrupted by API shutdown can still leave a running row;
durable restart/reconciliation is not implemented by this change. The current
API has no effective server-side authentication and should not be exposed to
untrusted networks.

## Tech Stack

- **Backend**: FastAPI + SQLite
- **Frontend**: Next.js 16 + Tailwind CSS
- **Discovery**: Playwright (Google Maps scraping)
- **Analysis**: Playwright performance API
- **Scoring**: Local algorithm (no AI API needed)

## How it works

```
Google Maps (Playwright) → SQLite DB → FastAPI → Next.js Dashboard
         ↓
   Place page extraction (phone, website, rating)
         ↓
   Website analysis (PageSpeed, mobile check)
         ↓
   Lead scoring (HOT if no website)
```

## Data

- Database: `~/.orpaq/leads.db` (SQLite, auto-created)
- Suggestions auto-generated from your existing data
- Stored records and heuristic scores are local; discovery and analysis depend on the selected worker/provider

## Pipeline

```bash
# Full pipeline: discover + analyze + score
python3 ~/.hermes/scripts/orpaq-research.py full "Kochi" "dentists" --max 20

# Discover only (just scrape Maps)
python3 ~/.hermes/scripts/orpaq-research.py discover "Kochi" "gyms" --max 10

# Check what needs enrichment
python3 ~/.hermes/scripts/orpaq-research.py needs-enrich

# Save a lead manually
python3 ~/.hermes/scripts/orpaq-write.py lead '{"business_id":"<id>","lead_score":95,"priority":"hot"}'
```

## Environment

The local database does not require API keys. A worker or external analysis provider may have separate requirements.

| Variable | Default | Purpose |
|----------|---------|---------|
| `SQLITE_PATH` | `~/.orpaq/leads.db` | Database location |
