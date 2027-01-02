# Orpaq AI manual evidence workspace

Reviewed at [`709f421`](https://github.com/ziuus/orpaq-ai/tree/709f4219ea37d0482f46490f081ea6ec25c02c12). This diagram describes the local **manual evidence review queue** only. It is separate from the legacy worker, discovery, scoring and outreach paths.

![Orpaq manual evidence: local access, saved revisions, read-only pagination, and local brief export](architecture.svg)

| Component | Responsibility and boundary |
| --- | --- |
| [Local workspace gate](../frontend/src/lib/local-workspace.tsx) and [research client](../frontend/src/lib/research-api.ts) | Mount only when dashboard and API origins are loopback, validate responses, omit credentials and refuse redirects. This is a local-use safeguard, not authentication. |
| [Evidence review queue](../frontend/src/components/dashboard/research-queue.tsx) | Human-reviewed organization-level evidence, draft and saved-record view. Source and optional contact-page references are not fetched; the reviewer attests to their evidence. Contact reference is not a verified recipient, and benefit is an unmeasured hypothesis. |
| [Manual API](../backend/app/api/v1/routes.py) and [research validation](../backend/app/models/research.py) | Additional local peer, Host and Origin checks; validate manual evidence, return confirmed create/correction records and list pages. Invalid or conflicting evidence is rejected. No URL fetching or automatic factual/PII verification. |
| [SQLite persistence](../backend/app/services/database.py) | Separate manual evidence table; normalized identity makes an identical create retry return the same record. An explicit correction compares the expected revision, preserves business identity and creation time, and increments the revision on success. Records remain `needs_review`. |

## Reads, recovery and handoff

- The [pagination contract](../MANUAL_RESEARCH_PAGINATION.md) reads a live queue ordered by immutable creation time and ID. Read-only pages return the current total and a continuation cursor; it is not a frozen export snapshot. The client validates continuation and merges by ID/revision.
- A failed or repeated continuation does not discard earlier pages. Saving new evidence or correcting an older record preserves loaded records; an explicit refresh starts a new traversal. A rejected correction preserves its draft and requires re-opening the latest revision before retry.
- A downloaded brief is a plain-text working note from one displayed saved revision, never an unsaved draft. It makes no requests and does not create a scored lead or send anything. Previously superseded revisions are not archived; no delete or complete revision-history feature is provided.

Keep the unauthenticated workspace on loopback; never expose it through a shared service or proxy. Legacy workers, automated discovery, external providers, website analysis, scoring and outreach are outside the manual path and its verification.

## Verification and limits

See the [measured local manual-page benchmark](../benchmarks/manual-page-2027-01-02/MANUAL_PAGE_BENCHMARK.md) for actual in-process latency and workload limits.

Prior [backend pagination](https://github.com/ziuus/orpaq-ai/pull/12) used 533 fictional rows and 15/15 in-process API/SQLite tests. The [dashboard pagination change](https://github.com/ziuus/orpaq-ai/pull/13) passed three browserless React/ASGI interaction regressions (203 records, then 204 after a new save) and 15 backend tests, with TypeScript/Next build checks and zero scored leads. These are existing synthetic development receipts, not a native browser, real organization, external worker or production deployment test.

Actual browser layout/accessibility, durable revision history, deployment security and formal release acceptance remain separate. No real contacts or provider data are needed for the manual queue.
