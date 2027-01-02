# Orpaq AI manual review queue: local read-page latency

**Question:** Are existing stable keyset pages a material latency bottleneck for a local manual review queue containing thousands of records? This measures the existing read path, not legacy discovery, scoring or outreach.

## Scope and method

Exact reviewed master `8166479bc1ccd260df62993a0e6596f787cdcc7a`; manual API route blob `73f1de99fcae1004d3fed4eb7ca8bfa2a8b99743`, SQLite storage blob `df78ae041e88c5a2cee7b1abc29b039b13c4b5d8`, app entrypoint blob `daf196caacec36e2c28edaebd4eaf08d62807efe`, all equal to the cached previously reviewed checkout. Prior #12/#13 tests measured correctness with 533 and 203–204 fictional records, not page latency.

- Existing Python 3.12.16, SQLite 3.55.0, FastAPI 0.141.1, HTTPX 0.28.1, Pydantic 2.13.4; shared Linux 6.18.64 x86_64 / Intel Xeon Platinum 8573C. No dependency installation.
- Actual local manual GET API, through HTTPX ASGITransport in one process; no listener or app lifespan. Explicit database init and close only. Socket connections, binding, resolution and process execution forbidden by audit guard: zero attempts.
- Temporary SQLite fixtures of 100, 1,000, 5,000, 10,000 fictional records, each 599-byte stored JSON body, varied revisions, tied timestamps and fixed seed `0x07b83a21`. Source fields hold **non-URL placeholders**, no contact references, organizations or customers. Direct fixture insertion isolates the read path; this is not create-validation performance.
- Default page size 100. First, next and last full pages at 1k–10k; the 100-row case has first and empty-end continuation (no duplicate tail measurement). No unsupported filter. Full untimed traversal verified all 16,100 distinct fixture records against independent expected timestamp/ID order, valid cursors, complete response data and zero duplicate IDs.
- Per cell: 8 warmups and 40 warm measurements using the same initialized connection, plus 12 first requests after reopening the existing SQLite connection. Deterministic shuffled case order. The timed API path includes complete in-process response and JSON decoding, but no browser, network transport, UI render or validation overhead outside the timer. Database reopen initialization recorded separately.
- Reopen is **not disk-cold or process-cold**: OS filesystem caches were not flushed. Nearest-rank observed quantiles; n=12 reopened p95 is the maximum sample and a very limited tail estimate. Logical row fingerprints before/after match, and all unrelated table counts remained zero.

## Results (ms)

| Rows | Page | Results | Warm p50 / p95 | Reopened first-GET p50 / p95 | Reopen init p50 / p95 |
|---:|:---|---:|---:|---:|---:|
| 100 | first | 100 | 4.845 / 6.599 | 5.204 / 7.038 | 0.376 / 0.487 |
| 100 | empty end | 0 | 1.227 / 3.166 | 1.279 / 3.600 | 0.361 / 0.964 |
| 1,000 | first | 100 | 5.255 / 6.763 | 5.131 / 8.106 | 0.373 / 1.599 |
| 1,000 | next | 100 | 5.092 / 6.526 | 5.569 / 7.957 | 0.396 / 0.751 |
| 1,000 | tail | 100 | 5.111 / 7.632 | 5.421 / 9.171 | 0.438 / 3.369 |
| 5,000 | first | 100 | 5.020 / 6.608 | 5.316 / 7.395 | 0.505 / 3.313 |
| 5,000 | next | 100 | 4.954 / 7.208 | 5.424 / 7.183 | 0.376 / 0.743 |
| 5,000 | tail | 100 | 5.105 / 7.119 | 5.653 / 6.996 | 0.426 / 1.958 |
| 10,000 | first | 100 | 4.616 / 6.363 | 5.850 / 7.373 | 0.379 / 0.505 |
| 10,000 | next | 100 | 4.509 / 6.489 | 4.924 / 6.514 | 0.499 / 0.977 |
| 10,000 | tail | 100 | 4.416 / 7.459 | 5.025 / 7.546 | 0.374 / 1.720 |

**Interpretation:** Across 100-result pages, observed warm p50 was 4.416–5.255 ms and p95 6.363–7.632 ms; the 10k-row tail was not materially slower than the first page. Reopened first-read p50 was 4.924–5.850 ms for 100-result pages. On this synthetic workload there is no demonstrated scaling bottleneck that justifies a new schema/index or pagination redesign. The variation across sizes and small samples should not be read as a speedup with more rows. If real users report delays, measure the actual React rendering and request path before optimizing storage. No native UI, deployment, real-device SLA or workload beyond 10k is certified.

## Reproducibility

Use an isolated exact source checkout and the already-installed matching Python runtime. The harness `bench-manual-page.py` expects the sibling reviewed checkout and validates the three source Git blobs above before importing. It uses a fresh temporary HOME/cwd/database, an environment stripped of provider variables, a process/network denial guard, and does not run app lifespan. It writes a new `measurements.json` only if absent; preserve prior records before repeating.

88 warmups, 440 warm timed requests and 132 reopened timed requests (11 cells); all page data, logical fingerprints and quantiles independently rechecked. No actual service, real lead data, URL fetching, source/schema modification, worker, release or publication.

Harness SHA-256: `b29fbc49677e2dad357944ab1a3373e382555fec30e7fa5817529c7fdf87fad0`.
Raw measurements SHA-256: `2655452de2a677f9ece85869b825c5008d54f511ff940da9d7cd421e4bb54131`.
