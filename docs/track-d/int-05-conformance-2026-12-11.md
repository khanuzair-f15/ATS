# INT-05 conformance evidence — 2026-12-11 (JI-PROMPT-2026-12-11-02)

Worktree `ji11-02-int-d`, base candidate `9a4f44d`. Verification-focused;
code changed only for reproduced defects (ERR-D-2026-208) and the
D-resume deltas the 207-entry register depends on (ERR-144/044/153/207
fixing commits, absent from the candidate D slice).

Environment (all DB runs): disposable loopback PostgreSQL 16.16
(127.0.0.1:55436) + 17.5 (127.0.0.1:55437), explicit revision
`0045_c_epoch_suspect_atomicity`, shared_buffers 128MB, fsync on,
1.5 shared CPUs (nproc=4), search role `search_reader` via
JOBINDEX_SEARCH_DATABASE_URL, proxy env fully unset
(http/https/NO_PROXY sanitization — the ambient NO_PROXY `[::1]`
entries break httpx client construction), PYTHONPATH=<tree>/src,
venv ~/workspace/jobindex-q22/venv. Heavy runs serialized.

## 1. V3.1 → V3.2 re-pin

Candidate pinned V3.1 (SHA-256 9747214c…). V3.2 fetched from local B
history (`git show 64b16a7:…/GATE5_CONTRACTS_V3.md`, B78; remote
@d659d051 per ceb71ff read-path verification). SHA-256
ad028552009c589d86cf2ab143808dd5e872b22fe5320f8310f8789e2121c882 —
matches the 8ac2ea7/ceb71ff pin.

Diff V3.1→V3.2 (266 diff lines, +6,103 B): amendment notes (V3.1
marked superseded), B53 disposition PENDING→approved-preserved-
experimental (§2B/§4B + 7 adoption prerequisites), §1 Retry-After
quarantine (B77: >86,400 s valid values persist in full fail-closed,
migration 0036 provisional; malformed → 1.0 s bounded), B76
restart-spacing harness verdict, base-state (B60–B74 @2fbe7437
runnable), matrix 31/11/1/3/0, §8/§9 updates. **§7 byte-identical**
(6,186 chars, SHA-256 prefix 45b7a779 both) and **§2A byte-identical**
(8,271 chars incl. heading, prefix a048e550 both) — M1–M20 cells and
sizing unchanged. Candidate file replaced with V3.2; pin recorded in
GATE5_CONFORMANCE_PLAN §11 and skills/sizing.py docstring.

## 2. D register refresh 187/206 → 207 (+208 INT-05)

Candidate register was the 206-entry D-O3 state; STEP6_HANDOFF cited
the historical 187-entry acceptance. Authoritative 207 state @a597c5c
integrated: ERROR_AND_DEFECT_REGISTER.md, error_register.json,
node-id baselines (connectors-3269, broad-3940, shared-security-306),
README. The register's fixing code was absent from the candidate, so
the narrow D-owned deltas were integrated with their regression tests
(never wholesale): EnumerationCache + SharedDocumentCache
(sitemap_engine; jobiqo/niceboard/smartjobboard/werecruit/dover —
ERR-144/044), pre-group robots binding in 10 evaluators (ERR-153),
iCIMS carried-id revalidation (ERR-207), freshteam/niceboard/
html_engine/runtime_compat/taleo test pins, test_sitemap_caches.py
(10 tests). Candidate-ahead files (connectors/context.py B merged
context, test_ratelimit.py B math tests) were NOT overwritten.
Register after INT-05: **208 entries** (ERR-208 filed+FIXED, below;
ERR-153/202 VERIFIED; ERR-144/044/207 FIXED; ERR-183 OPEN).

Node-ID check: connectors collection 3,272 = baseline 3,269 + 3
candidate B TestDistributedLimiterMath nodes, 0 removed (additive).
tests/db collection re-measured on this tree: **851** (integrated
guard basis; D-candidate 383 never reused).

## 3. §7 / §2.6 merged-context matrix (V3.2 §7.1)

Commands (serialized):
- Offline: `pytest tests/connectors/test_gate5_conformance.py
  tests/connectors/test_gate5_traces.py
  tests/connectors/test_sitemap_caches.py -q` → 301 passed, 9 skipped
  (the 9 D-era integrated-only admission halves; executed below).
- DB PG16: `pytest tests/db/test_gate5_int05_db.py -q` → **75 passed**
  (loadavg 2.58/2.49/1.60).
- DB PG17: `pytest tests/db/test_gate5_int05_db.py
  tests/db/test_ratelimit_db.py tests/db/test_ratelimit_gate5_db.py
  -q` → **101 passed** (loadavg 3.75/3.21/2.03).
- PG16 combined int05+ratelimit_db+ratelimit_gate5 → 34 passed
  (pre-§7.2-parametrize run).

| Cell | Verdict | Evidence |
|---|---|---|
| M1 A21 oversized | pass | int05 test_m1 (dispatches==1, ResponseTooLargeError) PG16+PG17; send-path shared-security |
| M2 decompression bomb | pass | int05 test_m2 PG16+PG17 |
| M3 declared-length mismatch | pass | conformance M3 ×4 real-wire + admission via M1 path (ERR-208 fix) |
| M4 live-gzip | pass | conformance M4 ×5 real-socket (decode-once) + int05 test_m4 gzip decode-once admission-once PG16+PG17 |
| M5 redirect bound + per-hop re-admit | pass | ratelimit_db test_redirect_hop_re_admits_new_host; traces redirect probes ×66 |
| M6 cross-origin credential strip | pass | ratelimit_db public_read/cross-origin; conformance M8 303 strip |
| M7 307/308 cross-origin refusal | pass | conformance M7 ×3 + int05 test_m7 (308 surfaced, dispatches==1) |
| M8 301/302/303 bodyless | pass | conformance M8 ×5 (ERR-194) + int05 test_m8 (destination host domain provisioned) |
| M9 public_read 3xx passthrough | pass | ratelimit_db test_public_read_3xx_passthrough_and_cross_origin_rules |
| M10 A24 rebinding blocked, consumes nothing | pass | ERR-208 pre-validation before acquire; int05 test_m12 seam (dispatches==0); traces rejected-destination ×66 |
| M11 A24 pinning Host+SNI | pass (local) | _pin_destination in distributed path post-ERR-208; shared-security pinning tests; hosted not measured |
| M12 private IP literal | pass | int05 test_m12 PG16+PG17 |
| M13 POST single-attempt | pass | int05 test_m13 (1 call, 1 dispatch) PG16+PG17 |
| M14 POST read-only retries | pass | conformance M14 ×3 + ratelimit_db test_retry_re_admits_and_429_cooldown (fresh reservation per retry) |
| M15 429/Retry-After composition | partial | Base composition pass (ratelimit_db cooldown + long-Retry-After composition; int05 cap-fact test). **B77 quarantine cells (>86,400 s, >30 d review flag, cross-worker quarantine persistence): NOT RUN — awaiting INT-02 merge (0046)**. Current-tree fact pinned: 200,000 s → capped at 86,400 s |
| M16 deadline rejection byte-identical | pass | ratelimit_db test_deadline_rejection_consumes_nothing |
| M17 strict spacing at transport | partial | ratelimit_db strict-spacing tests pass locally; contended-cell timing — S1 is timing authority (B76 basis) |
| M18 claim fencing | pass | ratelimit_db test_stale_worker_fencing |
| M19 fairness RR+aging | pass | ratelimit_db test_round_robin_fairness |
| M20 crawl-delay floor | pass | conformance M20 ×5 + int05 test_m20 (talenetic host min_spacing 10.0, rate 0.1) + gate5 talenetic provisioning |

§7.2 admission traces (66 connectors): offline traces pass
(10 pass / 55 partial-stub / 1 not-measured Comeet token-blocked, per
harness verdicts). Distributed accounting now executed:
`test_s72_distributed_accounting_per_connector` ×66 — every recorded
send produced exactly one PgRateLimiter dispatch (65 connectors;
Comeet 0 dispatches, token-blocked by design) PG16+PG17. Route-aware
cells: gate5_db jazzhr/jobvite/self-hosted/pending-caps/public-429
isolation — pass both engines.

§7.3 suites: ratelimit_db + ratelimit_gate5 + connector_ingestion +
enrichment green (below); shared-security subset within connectors
regression (below).

## 4. PERF-02/03/04 (G6/G7/G8) + C-3 corpora

Command per engine: `pytest tests/db/test_dedup_opa_db.py
tests/db/test_dedup_conflict_free_db.py
tests/db/test_dedup_adversarial_db.py
tests/db/test_connector_ingestion.py tests/db/test_enrichment_db.py
-q` → PG16 **81 passed** (load 3.40/3.37/2.30); PG17 **80 passed, 1
failed** (test_variant_dense_pool_pairs_adequacy, suite-context
timing; solo re-run PG17 **passed** 25.35 s at load 5.07 — B35-class
contention, recorded partial for the suite run).

- PERF-02 (union completeness/abort): pass — opa canonical-flip,
  untouched-identical pull-in, transitive-chain completeness.
- PERF-03: pass at threshold **0.85 unchanged** — sub-threshold 0.80
  pair stays unclustered (organic harness expectation exceeds C-3
  semantics; disposition stands, threshold not chased); 03b atomic
  union pass (cross-cluster union test).
- PERF-04 (Greenhouse dedup invocation): pass — connector_ingestion +
  greenhouse paths in suite.
- C-3 conflict-freedom: pass — conflict_free 5/5 + adversarial
  bridge/hard-negative/remote-waiver cases (permutation-deterministic
  partitions, hard negatives never cluster).

## 5. ERR-D-2026-183 (60 s ingest bound)

Controlled serialized rerun, assertion unweakened:
`pytest tests/db/test_greenhouse_scale.py::test_1500_posting_parse_and_ingest_bounds`
- PG16 (loadavg 3.98/4.42/3.24): parse 3.11 s, ingest_new **75.69 s**
  FAIL, ingest_unchanged 60.18 s.
- PG17 (loadavg 2.47/3.76/3.18): parse 2.12 s, ingest_new **68.89 s**
  FAIL, ingest_unchanged 51.21 s.
Functional assertions passed both. Integrated-tree ingest is slower
than the D-resume reps (48–53 s) — C/E/B persist-path additions ride
this tree; measured, not estimated. Verdict: **partial (contended
cell), ERR-183 stays OPEN**; S1 is the timing authority. Occurrences
27→29.

## 6. Defects found + fixed

- **ERR-D-2026-208 (high, FIXED):** distributed send path bypassed
  A21/A24 (see register). Fix: `_send_once` via
  `_send_with_redirect_policy(follow=False)`; `_pin_destination`
  pre-validation before admission; non-429 errors raise into retry
  loop. Regression: test_gate5_int05_db.py (75 nodes).
- PG17 suite-context timing failure (variant_dense pairs): no code
  defect reproduced solo; recorded under B35/ERR-183 contention
  class, no bound changed.

## 7. Deferred to post-merge (coordinator re-runs)

- M15 B77 quarantine cells — awaiting INT-02 (0046): >86,400 s
  persistence, >30 d review flag, quarantine GREATEST composition,
  cross-worker/restart re-verification on merged tree.
- M17 hosted spacing re-measurement; ERR-183 S1 disposition.
- Full tests/db guard confirmation at S1 (851 re-measured here).

## 8. Connectors regression

`pytest tests/connectors -q` (proxy env unset): first run 3,257
passed / 6 failed / 9 skipped — all 6 failures Dover sitemap-cache
cross-test leakage: the D-resume `clear_shared_sitemap_cache` autouse
fixture (tests/conftest.py) had not been integrated with the cache
code. Fixture integrated; Dover+o4_o5+caches 93/93; full re-run
**3,263 passed, 9 skipped** (the 9 D-era integrated-only skips whose
admission halves are executed in test_gate5_int05_db.py above).
Collection 3,272 = 3,269 baseline + 3 candidate B nodes, 0 removed.
