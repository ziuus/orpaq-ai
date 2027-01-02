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

## Quick start: local manual research

Start from a fresh checkout. Use two terminals and a local Python environment.
The default SQLite file is `~/.orpaq/leads.db` (override with `SQLITE_PATH`).
Do not open the legacy worker, audit or outreach actions merely to try the
manual review queue.

In the backend terminal (Python 3.12 tested):

```bash
cd backend
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
bash run.sh
```

In a separate frontend terminal, from the checkout root:

```bash
cd frontend
npm ci --ignore-scripts
bash run.sh
```

Open `http://127.0.0.1:3001` for the dashboard, or
`http://127.0.0.1:8000/docs` for local API documentation. The launchers resolve
their own locations and bind only to loopback; no Bun or author's home path
is required. The backend launcher uses an active virtual environment, then
a local `.venv` or `venv`, then the system Python. On a platform without Bash,
run the equivalent commands from the respective directories:
`python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` from your
activated backend environment and
`npm run dev -- --hostname 127.0.0.1 --port 3001` from the frontend.
Those platform variants are documented, not device-tested.

Manual review needs only the base requirements. Legacy browser audit imports
its optional integration only when explicitly requested; if unavailable it
fails rather than fabricating a result. No browser package, worker, model or
API key is needed for local review. Do not use the legacy Docker Compose
configuration for the local workflow; it has broader port publishing and is
not covered by these safeguards. The dashboard opens directly as a local workspace; there is no account,
password, sign-up or confirmation email. Old `/login` bookmarks show an
explanation and a link to the local dashboard. The UI refuses to mount
workspace data when either the page origin or configured API is not loopback.
This is a local-use safeguard, not authentication; never proxy or share the app.

Startup regressions with a clean venv and no browser package:

```bash
cd backend
venv/bin/python -m unittest tests.test_local_startup tests.test_manual_research tests.test_pipeline_status tests.test_research_correction -v
```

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

### Manual evidence-based research (offline)

The dashboard now includes an **Evidence review queue** above the existing
scored-lead and discovery sections. Start both processes bound to loopback.
For example, run `npm run dev -- --hostname 127.0.0.1 --port 3001` in
`frontend` and the backend's loopback Uvicorn command above. Open
`http://127.0.0.1:3001`; the manual form records evidence locally and shows
recent saved candidates. A duplicate retry is identified separately; a conflict
or invalid record leaves the form intact. Correct evidence on a saved record
opens its current revision for explicit re-review. Empty, unavailable and loading states
are shown explicitly. The research client refuses remote dashboard/API origins,
credentials and redirects. No evidence URLs are loaded automatically.
The API documentation remains at `http://127.0.0.1:8000/docs`. This separate review queue needs no discovery
worker, model, website visit or external service. Submit only public
**organization-level records you have personally reviewed**, not personal
names, phone numbers, addresses or individual email accounts. Example below
uses fictional data and reserved example domains:

```json
{
  "name": "Fixture Workshop",
  "location": "Fixture City",
  "category": "repair",
  "source_url": "https://workshop.example/services",
  "observed_on": "2026-01-02",
  "observation": "Service page lists repair options without a quote request form.",
  "proposed_service": "Structured quote request form",
  "benefit_hypothesis": "May reduce repetitive calls by collecting job details upfront.",
  "contact_page_url": "https://workshop.example/contact",
  "reviewed_public_business_record": true
}
```

- POST `/api/v1/research-candidates` → 201 for a new candidate, 200 for an
  exact normalized retry, 409 for conflicting research sharing the normalized
  business name/location (use a distinct branch location when appropriate).
- GET `/api/v1/research-candidates?limit=100` → recent stored candidates,
  including their integer `revision`.
- PUT `/api/v1/research-candidates/{id}` → correction of current evidence. Send
  the complete validated research input plus `expected_revision` from the
  record you opened. The business name/location is immutable. A successful
  correction increments the revision, keeps the same ID and original
  creation time, and remains `needs_review`. A stale revision or different
  identity returns 409 without changing the record; invalid evidence is 422,
  unknown ID 404. Existing databases initialize old records at revision 1
  without changing their evidence. Superseded evidence is not archived.
  Refresh and reopen the latest revision after a conflict; the UI retains
  your draft until you explicitly discard it. Re-review is required on every
  correction. No delete operation is included.
- URLs are not fetched or DNS-verified. Use clean canonical public pages with
  no credentials, query strings, fragments, IPs or local hosts. An optional
  contact page is a reference, not a verified recipient. No raw email/phone
  fields are accepted. Free-text evidence relies on the reviewer's attestation;
  this is not automatic PII detection or factual verification.
- **Download saved brief** on a record saves a plain-text copy of the displayed
  revision, including its dated evidence and proposed service. It uses only
  that saved record (never an unsaved correction), makes no requests, and does
  not turn the hypothesis into a result, the contact page into a recipient, or
  the record into a lead. Refresh to check for changes made in another tab.
  Treat exported briefs as local working notes; review them before sharing.
- Every record is labeled `needs_review`; benefit is a hypothesis rather than
  a measured result. The queue never scores, generates messages, sends
  outreach, or adds to the existing lead/pipeline statistics. It is not a
  CRM, does not deduplicate against legacy leads, and does not offer record deletion or revision history yet.
- Keep the unauthenticated backend on loopback, never proxy it to other users.
  The new routes additionally reject non-loopback peers/hosts and external
  browser origins; this is not a general authentication boundary.

Offline tests, with synthetic SQLite only:

```bash
cd backend
python -m unittest tests.test_manual_research tests.test_pipeline_status tests.test_research_correction -v
```

Browserless UI-to-API regression (requires the backend's Python dependencies
and Node/npm). The DOM harness is test-only and separate from the app dependency
tree; the test bridges directly to local FastAPI ASGI using stdin/stdout, with
temporary SQLite, no HTTP listener, no browser tools and no external requests:

```bash
cd frontend
npm ci --ignore-scripts
DOM_TEST_DIR="$(mktemp -d)"
npm install --prefix "$DOM_TEST_DIR" --no-save --ignore-scripts jsdom@26.1.0
NODE_PATH="$DOM_TEST_DIR/node_modules" node --test tests/local-workspace.test.cjs tests/research-queue.test.cjs
```

These tests verify fresh dashboard access without login redirects, the former
login bookmark without credential fields, nonlocal origin/configuration
blocking before data requests, and the form round-trip with evidence persistence,
exact retry, correction, stale conflict/validation errors with preserved
draft, and zero scored leads. Separate backend tests race two writes to
one revision, verify migration and prevent an old revision from becoming valid
after evidence is reverted. It is an actual React DOM interaction test, not a visual
browser or device-layout certification.


## Tech Stack

- **Backend**: FastAPI + SQLite
- **Frontend**: Next.js 16 + Tailwind CSS
- **Discovery**: Playwright (Google Maps scraping)
- **Analysis**: Playwright performance API
- **Scoring**: Local algorithm (no AI API needed)

## How it works: manual evidence workspace

See the [architecture diagram and boundaries](docs/architecture.md) for the local
manual review queue, persisted revisions, read-only pagination and saved-brief
handoff. Legacy discovery, scoring and outreach are outside that documented
manual workflow.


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
