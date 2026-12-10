# 42 — E2 change-event storage optimization (JI-TRACK-E-2026-12-10 §7)

Authority: overnight directive §7 (E2-A…E2-E). Register: **E-R11**
(salary/normalized-field emission asymmetry, fixed); checkpoint §58.
Evidence: `integration/evidence/storage-retention-2026-12-08/change-event-optimization/`
(`measure_policies.py`, `results_pg16.json`, `results_pg17.json`, run logs).
All policy measurements on disposable PG16.16 + PG17.12 @0026 (identical
results both engines); destructive policies measured only, **not adopted**.
Implemented: E-R11 emission parity + migration 0027 lossless index diet.
G5 remains partial; E-R06 armed; hosted untouched.

## 1. Consumer audit (E2-A) — pass

Writers (complete): `db/ingestion.py` (generic: title, company,
description_hash, location_raw, apply_urls, posted_at, status; after
E-R11 also the 11 normalized fields), `db/greenhouse_ingestion.py`
(raw fields + description_hash + 11 normalized fields + status),
retention P2 (occurrence_id unlink UPDATE), P1/G7 (capture count/max,
then DELETE), tests. Readers in production code: **retention only** —
P1 capture (`count(*)`, `max(detected_at)` per job), P1 lock/delete,
P2 unlink. Search, publication, canonicalization, closure detection,
repost-rejoin and monitoring do **not** read `change_event`; closure
evidence lives on the job row (`closure_evidence_kind/at`), repost
continuity on tombstones. The table is a write-only audit store whose
consumers are: tombstone aggregate capture, operational debugging
(run/job-scoped history queries), and historical reconstruction.

Essential information: status transition chain (closure reasoning
support), per-field before/after for content fields, fetch_run
attribution, detected_at ordering. Redundant or compressible:
`change_event_run` index (no production query by fetch_run_id; no
production fetch_run deletion for its FK checks to serve); `new_value`
text inside the idempotency unique index (98.3 of 317.6 B/event on the
E2 corpus); `old_value` duplication of the previous event's
`new_value` in contiguous chains (packet, §4); birth status event
duplicates job-row existence (packet, §4).

## 2. Policy comparison (E2-B) — pass (measured, disposable)

Method: 20,000 jobs, 104,242 events (5.21/job) with production-shaped
chains (file 36 classes; sweep-consistent run assignment — one run per
weekly sweep, ≤1 change per field per run, matching both persist
paths), loaded into a `LIKE change_event INCLUDING ALL` replica on a
0026 DB; each policy on a fresh template clone; maintained size =
VACUUM FULL basis. Corpus B/event 313.1 vs file 36 real-path 363.2
(ratio 1.160 — corpus values shorter); capacities normalize B/event to
the real basis and events/job to file 36 scenarios (low 2.2 / central
5.9 / high 17.6) in the file 39 equation. PG17 results identical to
PG16 on every size figure. Latency probes are **partial** (shared-VM
contention; status-quo history probe slower than several transforms —
not used for decisions). WAL = transform-time pg_stat_wal delta.

| Policy | Events | B/event | m_central | N central | N low | N high | Field recon | Status chain |
|---|---|---|---|---|---|---|---|---|
| status quo | 104,242 | 313.1 | 2,144 | 54,734 | 74,119 | 29,958 | 100% | 100% |
| time 30d | 41,005 | 323.0 | 870 | 72,764 | 84,719 | 50,312 | 15.8% | 14.2% |
| time 60d | 64,137 | 321.6 | 1,355 | 64,657 | 80,345 | 39,974 | 33.3% | 31.0% |
| time 90d | 80,139 | 319.9 | 1,684 | 60,115 | 77,628 | 35,085 | 50.6% | 48.1% |
| bounded 3 | 49,115 | 315.7 | 1,019 | 70,072 | 83,329 | 46,619 | 42.0% | 40.9% |
| bounded 5 | 71,205 | 316.7 | 1,481 | 62,831 | 79,278 | 37,941 | 59.1% | 55.7% |
| bounded 10 | 97,311 | 313.8 | 2,005 | 56,247 | 75,140 | 31,334 | 91.7% | 91.5% |
| compaction | 76,801 | 299.6 | 1,511 | 62,411 | 79,028 | 37,486 | 100% | 100% |
| hybrid (compact >90d) | 101,871 | 312.7 | 2,093 | 55,284 | 74,493 | 30,453 | 100% | 100% |
| lossless: drop run index | 104,242 | 305.8 | 2,094 | 55,272 | — | — | 100% | 100% |
| lossless: md5 unique | 104,242 | 319.1 | 2,185 | 54,297 | — | — | 100% | 100% |
| lossless: delta old_value | 104,242 | 302.6 | 2,072 | 55,513 | — | — | 100% | 90.4%* |
| lossless: partial unique | 104,242 | 282.4 | 1,934 | 57,064 | 75,679 | 32,098 | 100% | 100% |
| **lossless combined (adopted)** | 104,242 | **275.1** | **1,884** | **57,649** | 76,061 | 32,654 | 100% | 100% |
| birth-event elimination | 84,242 | 329.3 | 1,822 | 58,389 | 76,539 | 33,369 | 9.6%† | 0%† |

\* delta-old chain metric is naive contiguity (old=NULL breaks it);
under delta semantics the chain remains walkable via new_values, but
NULL becomes ambiguous with birth — packet (§4).
† birth elimination: current status still on the job row; events alone
no longer prove the chain start — packet (§4).

Index decomposition (status quo, corpus): heap 148.1 B/event;
idempotent unique 98.3; job_time 40.9; pkey 22.7; run 7.6 (sum 317.6
with alignment). Transform WAL: deletes 0.4–3.0 MB per 20k-job corpus
(one-time; steady-state maintenance cost is the recurring delete +
VACUUM/REINDEX cadence already governed by the 348 MiB trigger);
partial-unique rebuild 6.2 MB; delta-old UPDATE 20.8 MB (row-version
amplification — a further argument against delta-old).

Audit consequences: time/bounded policies destroy field-history
reconstruction proportionally (measured above) and break status-chain
contiguity for most jobs — incompatible with the G7-accepted audit
posture for live jobs. Compaction preserves current-state
reconstruction and the full status chain but loses intermediate field
values (history becomes latest-only per field). Hybrid preserves 90 d
of full detail. All three remain **decision packets**, not adopted.

## 3. Implemented lossless improvements (E2-C) — pass

Migration **0027_change_event_index_diet** (provisional number;
central allocation renumbers at integration) + model + schema docs:

1. `change_event_idempotent` UNIQUE(occurrence_id, field, new_value,
   fetch_run_id) → two partial unique indexes:
   `change_event_idempotent_content` (occurrence_id, field,
   fetch_run_id) WHERE field <> 'status', and
   `change_event_idempotent_status` (occurrence_id, new_value,
   fetch_run_id) WHERE field = 'status'. Production-equivalent:
   both persist paths compare each content field at most once per
   (occurrence, run); the only same-run multi-event field is status
   (open→stale→closed), which keeps new_value in its key. Measured
   −30.7 B/event corpus (−9.8%).
2. Drop `change_event_run`: no production reader (audit §1).
   −7.3 B/event corpus. Run-scoped audit queries remain correct
   (sequential scan; table is budget-bounded).

Combined measured: **275.1 vs 313.1 B/event (−12.1%)**, reconstruction
100%/100% both engines. Real-basis m_event central 2,143 → **1,884
B/job**; capacity 54,741 → **57,649** central (estimated; low 76,061 /
high 32,654). Downgrade restores the original constraint and cannot
fail on partial-index-written data (content key is stricter, status
key equivalent). Verification: upgrade/downgrade/re-upgrade PG16+PG17;
idempotency + status-double-transition tests pass both engines;
schema-parity updated (partial indexes registered; unique-constraint
expectation moved). md5-expression unique measured **worse**
(319.1 B/event) and rejected.

E-R01 interaction: the 416 B/event reservation charge remains
conservative against the reduced 319 B/event real-basis cost
(363.2 × 275.1/313.1); no charge change (recalibration at E-R10/E4).

## 4. Decision packets (not adopted)

- **Delta old_value elision** (−3.4% alone): needs a sentinel/schema
  change to disambiguate elided-NULL from was-NULL, adds an
  insert-time chain lookup under the job lock, and one-time WAL
  amplification measured 20.8 MB/corpus. Lossless in principle;
  complexity/benefit does not justify adoption now.
- **Compaction / hybrid / bounded / time-based**: priced in §2
  (compaction 62,411; hybrid 55,284; bounded-5 62,831; time-90d
  60,115 central). Compaction is the strongest packet: current-state
  reconstruction and status chains stay 100%, intermediate field
  values are lost. Requires Uzair's audit-contract decision.
- **Birth-event elimination** (−15% events): removes the chain-start
  proof from events alone; job row retains first_seen_at/status.
  Audit-contract change; packet only.
- **description_hash base64** (64→44 chars, lossless): not measured
  separately; bounded by description-event share (~30% × 40 B ≈
  12 B/event upper bound, estimated). Fold into a future encoding
  pass only if a packet is approved.

## 5. E-R11 salary/normalized-field asymmetry (E2-D) — fixed

Permanent problem ID **E-R11** (confirmed implementation defect,
audit-coverage): the generic path updated salary_min/max/currency/
period/is_estimated, company_normalized, city_raw, region_raw,
country_code, remote_status and employment_type silently, while
Greenhouse emitted per-field events (its D5 backfill contract).
Intended semantics: per-field audit events for normalized-field
changes (Greenhouse behavior + test
`test_salary_metadata_change_records_events`). Consumers: audit
reconstruction/debugging only (no production reader branches on
salary events), so completing the generic path is audit-preserving
and behavior-compatible: jobs_updated counting already included
salary changes via content_hash.

Fix: generic persist loop emits the same 11 normalized-field events
with identical audit rendering (`_audit_text` mirrored). Regression
test `test_salary_only_change_emits_salary_events` (salary-only update
→ exactly {salary_min, salary_max} with correct before/after) passes
PG16+PG17; full generic suite 14/14 PG16.

Storage cost (estimated, hosted mix not measured): central e_upd
1.5 → 1.9–2.3 if generic sources dominate updates, m_event
2,143 → 2,579–3,015 pre-diet, 2,266–2,649 post-diet; capacity
53,464–49,838 post-diet (vs 57,649 at e_upd 1.5). The E-R01 charge
(416 × 2/update) already prices two events per update, so admission
accounting needs no change. The diet offsets roughly half the
E-R11 emission increase at e_upd 1.9. Planning posture: retain
54,741-era conservatism until E-R10 measures the integrated mix;
record post-diet central estimate **57,649 at file-36 emission
basis, 53,464 at e_upd 1.9 sensitivity** (both estimated).

## 6. Verdicts and limits

- E2-A consumer audit: **pass**. E2-B comparison: **pass**
  (measured disposable, both engines; latency partial).
- E2-C lossless implementation: **pass** (0027 + tests; affected
  suites in §58 record — one pre-existing eviction timing flake root-caused to EWMA prediction under load, reproduced at baseline; collection 407). E2-D E-R11: **pass** (fixed + regression).
- E2-E fallback: destructive policies remain packets; status-quo
  history policy retained for live jobs.
- Not measured: hosted emission mix (generic share, salary-change
  frequency), multi-occurrence event multiplication, production-paced
  insert latency delta of the narrower indexes (E-R10 scope),
  PG17 latency (sizes identical; latency partial both engines).
- G5 partial; E-R06 armed. Freeze blockers unchanged except m_event
  basis improved (1,884 central post-diet at file-36 emission).
