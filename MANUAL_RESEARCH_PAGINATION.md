# Local evidence queue pagination

The organization-level manual evidence queue can contain more than the 100 records in its default view. The local-only API now returns a keyset continuation so older records remain retrievable. The existing first-page request and `candidates` array are retained; `total` now counts all stored manual research records, rather than just the returned page.

## Read the queue

`GET /api/v1/research-candidates?limit=100` (limit 1–500) returns:

- `total`: count of all stored manual evidence at the time this page was read;
- `candidates`: up to `limit` entries, newest creation timestamp first, with UUID string descending as the stable equal-time tie-breaker;
- `next_cursor`: the last displayed record ID if another page is available, or `null` when this traversal reaches the end.

Pass the unchanged `next_cursor` as the next request's `cursor` query parameter, with the desired page size. A malformed cursor returns HTTP 422; an unknown cursor returns HTTP 404 and a refresh instruction. A valid cursor at the end returns an empty page with the current total and null continuation. The local request guard is unchanged. The API does not expose a new network service or fetch source URLs in stored evidence.

The queue is **live**, not an immutable exported snapshot. Evidence corrections retain the creation timestamp and ID, so revision updates do not shift page boundaries. Existing rows are not repeated or skipped when another record is inserted. A record inserted before an already-read boundary will appear after starting a fresh first page; a record inserted below the current boundary may appear in later pages, including equal-time insertions. The latest total can therefore differ from the count traversed before a refresh. Keep paging until `next_cursor` is null; do not calculate page numbers from a previously read total. A first-page refresh intentionally starts a new traversal and captures newer records.

The source adds an index on `(created_at DESC, id DESC)` and reads metadata, cursor validity and page from one SQLite statement. This avoids offset shifts and mismatched count/page snapshots. The index is created on the normal local initialization path; the evidence data, revision history behavior and lead-scoring/discovery paths are unchanged.

## Native regression

Run from `backend` with the existing FastAPI/Pydantic dependencies:

```bash
python -m unittest discover -s tests -p 'test_*research*.py' -v
```

On native Python 3.12.16 / FastAPI 0.141.1 / SQLite 3.55.0, the 11 existing tests passed on the old and updated source. The new four tests failed on the old source and all passed on the updated source. They exercise the actual in-process HTTP handler and temporary SQLite database with 533 separately identified fictional organizations; page sizes 1, 100, 500; equal timestamps; inter-page insertions; cursor and record corrections; total and end handling; local guard, reopen, index existence and unchanged row data after reads. No real organization, contact discovery, provider, outbound HTTP, email or browser was involved.

## Load older research in the dashboard

The Evidence review queue starts with the newest 100 saved records. **Load older research** appends another page without losing what is already shown. Failed page requests leave the previous records visible and can be retried. Correcting an older record or saving new evidence does not discard loaded pages. **Refresh research** intentionally starts over at the newest page. Research stays separate from scored leads; no discovery, scoring or outreach runs here.

The browserless React regression exercises the actual queue and local API over an offline ASGI bridge, including a second-page correction, a new save, and an unchanged continuation after both. With pinned frontend dependencies installed, an isolated `jsdom@26.1.0` on the Node module path, and the backend dependencies present, run:

```bash
node --test frontend/tests/*.test.cjs
```

No installed browser, network listener, provider, real evidence, or production deployment is exercised by these tests.
