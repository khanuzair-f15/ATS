# Track C — VA background-performance verification + Gate 3b M24 extension (2026-12-09)

**Authorization:** Uzair directive 2026-12-09 (S11 + VA acceptance;
register the 2.3–3.6× union-recompute slowdown as an
integration-performance risk; disposable only). **Labels:**
disposable PG16.16 + PG17.12 **measured** unless labelled
estimate/projection/simulated; hosted **not measured**; integrated
(Step 6 / Gate 5) verification retained. Matching-query latency
parity is **not** treated as proof ingestion is unaffected — Part 1
measures the ingestion/recompute path directly.

Evidence: `bgperf/BGPERF_REPORT.md` + `bgperf_results_pg16.json` /
`bgperf_results_pg17.json` + `remediation_*.json` (Part 1, local
commit `f29b1fa`); `m24-3b/M24_3B_EXTENSION.md` +
`results_pg*.json` (Part 2, `d492a80`); `bgperf/app/APP_SIDE_MEASUREMENTS.md`
+ `results.json` (app-side, `aa4a2ea`). Frozen C7+S11 manifest
`965bef70…` untouched; this milestone rides the next consolidated
batch with VA (§17).

## Part 1 — VA union-recompute slowdown: per-item verdicts

**Structural finding (both encodings, measured):** the S11 spec
schema has no index on `job_occurrence(job_id)`, so segment
recompute seq-scans all ~55k occurrence rows — cost is O(corpus),
not O(segment) (single-job recompute median 74–148 ms). VA decode
is secondary at segment scale. This, not the varint decode, is the
dominant recompute cost driver.

| Item | Verdict vs accepted limit (measured, both engines) |
|---|---|
| (a) B reserve (R formula, 12 s ceiling, 15 s budget) | VA segment-500 recompute p95 2.78 s PG16 / 1.50 s PG17 (W1, SQL path; Python codec 526/377 ms median) fits inside R and the 15 s budget in all 9 scenarios; refresh+recompute p95 ≤3.0 s. **12 s ceiling FAILS at N≥5,000** (R = 13.5–36.2 s) — formula-side and encoding-independent (OLD identical; VA adds ≤1.0 s PG16 combined p95). N=1,500: R ≤7.9 s, R+combined ≤10.9 s PASS. The ceiling failure is a Track B reserve-formula property at large pool sizes, **not a VA regression**; it is registered for B/coordinator (see register delta), not silently absorbed. |
| (b) Large-board throughput (500/2,000/10,000; 20/run; S_skill=20) | Per-run DB time 0.14–0.42 s (20 jobs); recompute <1% of the 15 s budget — the 20/run detail budget binds, never recompute. Cycles to full coverage 25/100/500; f≈0.19 needs 5/19/95 runs/cycle. Tier convergence unaffected by VA. PASS. |
| (c) Concurrent recomputation (2/4 workers) | 0 deadlocks in all 20 configs (disjoint/overlapping × VA/OLD × PG16/17). Disjoint speedup 1.4–2.7× @4 workers; overlapping 0.9–1.3× (lock-serialized; wait in 89–97% of samples, ≤3 ungranted). PASS. |
| (d) Tx duration + locking | Medians 1/20/500 jobs: PG17 VA 74/99/304 ms, OLD 81/105/273 ms (PG16 ~1.6× higher, contention-labelled). Adversarial opposite-order updates → 40P01 deadlock detected in all 4 cells (expected; detection works); ordered access → both commit (wait 0.12–0.29 s). Deadlock-free under ordered access: PASS; worker must use ordered (job_id) lock acquisition — carried into Gate 3c worker contract (F-3B-4). |
| (e) CPU + WAL per 1,000 jobs refreshed | WAL VA 1.17 MB vs OLD 1.22 MB (PG16 W1); CPU VA 1.15 s vs OLD 1.04 s. **+2.2 MB WAL delta mechanism: NOT reproduced.** VA−OLD WAL delta negative in all 14 controlled cells (−0.19…−0.64 MB), including a no-checkpoint replication of the VA-report conditions (−0.20 MB @5.911). Full-page-write state swings absolute WAL ~9.2 MB for both encodings; trigger-write hypothesis rejected (trigger-off ≈ same WAL). Verdict: the VA report's +2.2 MB is consistent with uncontrolled background WAL (autovacuum/checkpoint timing in a cluster-wide LSN diff), **not a VA cost — VA writes less WAL under matched conditions.** The §17 "mechanism not isolated" flag is closed by this isolation. |
| (f) Dictionary-version reprocessing (50k jobs) | VA total 192 s PG16 / 55 s PG17 vs OLD 166/43 s → 13/4 invocations @15 s budget (VA); recompute segments dominate (scan-bound); Python-codec recompute 50.5/23.7 s; 0 mismatches. Fits the budget via segmented invocations; no limit violated. PASS with remediation headroom (below). |
| (g) Deferred work + convergence | 125 cycles both encodings/engines (detail-budget-bound); 2,480 deferred after cycle 1 → 0 remaining; 0 mismatches; re-eligibility verified (deferred jobs remain retry-eligible, no state corruption). PASS. |
| (h) Cancellation + recovery | `statement_timeout` 5 ms → SQLSTATE 57014 both encodings/engines; state hash unchanged after cancel (zero partial union state); retry completes, 0 mismatches. PASS. |

2 s matching timeout: not re-measured; unaffected by construction
(`job.skill_ids` int[] + GIN untouched by VA; VA-report parity
stands). Hosted behaviour not measured.

### Remediation package (triggered by (a) ceiling context + scan-bound cost)

1. **Python-codec incremental recompute (no contract change):**
   segment 526 vs 1,431 ms PG16 (2.7×); dictionary-bump recompute
   50.5 vs 136.6 s. Recommended as the Gate 3c worker default
   (decode in the worker via `occurrence_codec.py`, recompute only
   touched jobs). No Uzair contract decision needed — same schema,
   same semantics; recorded here as the measured worker-path choice.
2. **`job_occurrence(job_id)` index prototype (schema + storage —
   adoption flagged for Uzair):** segment SQL VA 1,040→285 ms
   PG16, 652→162 ms PG17; single-job 89→26 / 61→19 ms; Seq Scan →
   Bitmap Index Scan. Cost: index 33.59 B/job — consumes most of
   VA's 36.9–44.7 B/job marginal saving (s(1) would move
   159.4→≈193 @5.911, 188.3→≈222 @W1 — **W1 would re-breach the
   ≤200 ceiling**; labelled arithmetic on measured components).
   **Not adopted.** If Gate 3c profiling shows segment recompute
   binding at integrated scale, the index needs a storage decision
   (e.g. paired with VD hash truncation −25.7 B/job, priced in §16,
   also unadopted) — decision package for Uzair at Gate 3c, not now.
3. Full-view recompute (`job_occurrence_decoded_skill_ids` over the
   whole corpus per segment): **rejected** (10.7 s/segment).

**Risk register entry (per directive):** the 2.3–3.6× union
recompute slowdown is registered as an integration-performance
risk, now bounded: at segment scale VA adds ≤1.0 s p95 (PG16,
contention-inflated) inside a 15 s budget whose binding constraint
at N≥5,000 is the B reserve formula itself (encoding-independent).
The residual risks carried to Gate 3c/5: (i) reserve-ceiling
behaviour at N≥5,000 pools (B-owned formula; C consumes published
contract); (ii) scan-bound recompute without the job_id index
(worker must use incremental touched-job recompute; full-corpus
recompute only for dictionary bumps, segmented); (iii) hosted
CPU/WAL not measured (Gate 5 / V6).

## Part 2 — Gate 3b M24 extension (S11+VA, pre-ingestion)

85/85 harness checks PASS on both disposable engines, identical
verdict sets (`m24-3b/M24_3B_EXTENSION.md`). 41-ID mapping:
**PASS 17 · PASS-PRIOR 2 (E2, E6) · PARTIAL 12 (S2, S3, P2, P4,
P9, P11, E3, E4, E7, E8, C5, X1) · NOT-RUN 10 (S1, S6 — no
migration authored; C1–C4, C7, C8 — serving/F; X3, X4 — Gate 5/B
contract)**, each not-run/partial with reasons in the report.
All 8 required VA/S11 concurrency cases run on both engines:
grant/revoke during recompute (stale-mark serializes on job lock;
post-revoke union `{}`; safety = stale-mark, not isolation —
RR snapshot measured), dict bump mid-recompute (pinned v11
single-version completion; pin-recheck variant fails closed; no
mixed union), merge/split (VA union = int[] reference; split
restores exactly), E retention eviction (FK RESTRICT ordering;
CAS 0-rows, no resurrection), reader non-bypass (reader denied
enc table, decode view, `job.skill_ids`, approvals, permission
basis; 4 malformed-enc shapes rejected by trigger), concurrent
recompute (locked: final = union of both; naive lost update
measured; CAS fences), epoch publish mid-recompute (union
epoch-independent; E+2 drop → `retired`), VA purge (enc NULL;
pre-purge in-flight recompute fenced by epoch-bump CAS).

**Findings F-3B-1…6 (schema/worker boundary; Gate 3a/3c duties):**
- **F-3B-1 (high):** no stale-mark trigger in spec schema — a bare
  revoke serves revoked skills until recompute runs. Gate 3a
  schema must add the stale-mark trigger (or equivalent) so
  revocation marks affected jobs stale in the same transaction.
- **F-3B-2 (med):** `match_eligible_job` lacks a
  dictionary-currency predicate. Add to Gate 3a view definition.
- **F-3B-3 (med):** eligibility view trusts the eligibility flag;
  no worker role in spec schema (decode-view denial is
  creation-order dependent). Reserved migration must create
  explicit worker/reader roles + grants (extends QF-14(a)
  privilege re-proof to VA decode surface).
- **F-3B-4 (med):** lock/CAS discipline unenforced in schema;
  lost update measured under naive concurrent recompute. Gate 3c
  worker contract: ordered job_id lock acquisition + CAS on
  `skill_provenance_epoch` (proven fencing in harness).
  **Addendum (B §39.48, 2026-12-09): the F-3B-4 contract gains
  adaptive segment sizing** — the worker sizes each segment via
  B's `choose_segment_size` (S≈230–250 @N=10,000; B publishes it
  in the Gate 5 contract) so every segment stays inside the
  DEP-C-32 reserve; fixed S=500 at N≥5,000 is outside the
  approved operating point and its formula exceedance is expected,
  not a reserve failure. Segment re-proof at Step 6/Gate 5
  retained.
- **F-3B-5 (high):** stale-mark **must** bump
  `skill_provenance_epoch` or purged skills reintroduce via
  in-flight recompute (measured). Binding on F-3B-1's trigger.
- **F-3B-6 (low):** no occurrence generation column; ordering
  relies on timestamps. Candidate for Gate 3a schema (recorded_seq
  analog), not blocking.

Worker in the harness is the frozen M17-contract reference
recompute; integrated re-proof of PARTIAL/NOT-RUN IDs remains
Gate 3c/5. v2 fixture unapproved, test-only.

## App-side measurements (consolidated, fresh, local only)

`bgperf/app/APP_SIDE_MEASUREMENTS.md` (6 fresh subprocesses/format;
host loadavg 4.24→7.82, contention-labelled; Vercel serverless
**not measured**):

- **Cold load+verify → first lookup:** raw median 3,793 ms
  (p95 5,085), gz 5,066 ms (p95 7,578); spawn→first lookup
  7.42 s / 8.61 s. Stage split: SHA-256 401 ms, JSON parse
  1,327 ms, `load_dictionary` total 3,712 ms, picker-index rebuild
  191 ms, weights 89 ms, gz decompression +494 ms. Supersedes
  S11's 2.7–2.9 s as a contention band, not a regression.
- **Memory:** dictionary +109 MB staged (arena-retention caveat;
  S11's cleaner +64–66 MB noted), weights ~0, trigram index
  +98 MB; steady-state 228 MB with trigram / ~80 MB without.
- **Bundle:** confirmed identical to S11 — gz9 1,618,975 B =
  1.544 MiB. Estimates only: minified JSON −1.5% (negligible);
  columnar lower bound 357,057 B gz9 (metadata omitted, no
  adoption).
- **Picker (38,885 forms):** linear p50/p95 ≈ 79/123 ms prefix,
  95/173 substring, 97/178 typo; trigram prototype 15/84, 9/82,
  106/203 (build 3.9 s, +98 MB). Typo recall: trigram top-1 1.00
  vs linear 0.00. Verdict: linear scan is a typeahead risk at
  this scale and cannot answer typos; unpruned trigram wins
  prefix/substring but needs candidate pruning for typos. No
  picker target is frozen — numbers only; picker-index choice is
  a Gate 4/frontend-adjacent decision (frontend itself not
  authorized), recorded not adopted.
- **VA codec (app-side):** encode ~42.5k rows/s (23.5 µs/row =
  extraction write-path cost), decode 34.2k/28.8k rows/s;
  full-corpus decode ≈1.6–1.9 s (synthetic 55k rows/density;
  SQL-path figures in Part 1 are the DB-side authority).
- **Cold-start composition (local):** 0.50 s interpreter + ~1.9 s
  imports/probes + 3.71 s load + 0.09 s weights ≈ 7.4 s. Hosted
  cold start remains V6 scope.

## Remaining dependencies (unchanged boundaries)

Central migration reservation (R-a/R-b after E 0025 + B chain);
Gate 3a authoring must absorb F-3B-1/2/3/5 (+F-3B-6 candidate);
Gate 3c worker contract absorbs F-3B-4 (incl. adaptive
`choose_segment_size` per B §39.48, 2026-12-09) + Python-codec
incremental recompute; the DEP-C-32 ceiling addendum is closed by
B §39.48 (adaptive sizing; fixed S=500 at N≥5,000 outside the
approved operating point; DEP-C-32 locally supported under
adaptive sizing; integrated re-proof Step 6/Gate 5 retained;
`job_occurrence(job_id)` index 33.59 B/job via E budget process if
Gate 3c profiling requires);
Gate 5 realized-density storage authority (D-2) unchanged;
dictionary DO NOT ACTIVATE; v2 unapproved; no hosted
mutation/publication/deployment; C2 human review still blocked on
reviewer confirmation.
