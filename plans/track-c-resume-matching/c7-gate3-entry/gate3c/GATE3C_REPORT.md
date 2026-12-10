# Gate 3c report — ingestion integration (Track C Workstream B)

**Date:** 2026-12-10. **Branch:** `track-c/overnight-3c` (base `69585f4`).
**Verification:** disposable PG16.16 + PG17.12 clusters (ports
55531/55532, scratch `gate3c-scratch`); hosted Supabase never
touched; dictionary DO NOT ACTIVATE in production (harness
activation is a disposable-cluster synthetic). Gate 3b adopted as
input: M24 39 PASS · 2 PARTIAL (X3 M25 production-shaped → Gate 5;
X4 integrated admission conformance → Gate 5) · 0 NOT-RUN.

## 1. Implementation inventory

| Component | Location | Contract basis |
|---|---|---|
| B sizing consumption (`reserve_s`, `choose_segment_size`, oversized classification, blocked backoff) | `src/jobindex/skills/sizing.py` | GATE5_CONTRACTS_V3 §2A (pin `9688ee29…`; run under V2 tasking pin `30b7a817…` — §2A byte-identical V2→V3, §2B `R_part` not adopted); GATE3C_WORKER_CONTRACT B-1…B-9, C-3 (no fork) |
| Contract v1 declarations (10-field, DEP-C-16) | `src/jobindex/skills/declarations.py` | Freeze §11; greenhouse verified entry, conservative `detail` default |
| Extraction hook + recompute worker + segment runner | `src/jobindex/skills/worker.py` | C-1 lock order, C-2 epoch CAS via `skill_recompute_write`, C-4 VA incremental recompute, F-3B-6 frozen claim protocol (Gate 3b P11) |
| Generic persist hook | `src/jobindex/db/ingestion.py` | Hook after normalization in persist tx; canonical recompute after dedup; skill counters on `IngestionResult` |
| Greenhouse persist hook | `src/jobindex/db/greenhouse_ingestion.py` | Same shared hook; listing declaration |
| F-3B-7 cursor-id pin | `src/jobindex/skills/matching/cursor.py`, `keyset.py` | §4 below |
| Dedup cluster-merge fix | `src/jobindex/db/ingestion.py` `_assign_dedup` | RM-C-3C-06 |

Worker behaviours delivered: shared extraction hook after
normalization on both real persist paths; contract v1 declaration
consumption (empty-description semantics per
`description_availability`); description-hash (16-byte skill scope)
+ dictionary-version pin checks with M19 scope resets; VA encode on
persist; canonical recompute via the SECURITY DEFINER path with
epoch CAS (0 rows = fenced, bounded re-read retry); stale
transitions via Gate 3a triggers composed in-transaction;
generation-fenced staged persistence (F-3B-6 claim CAS + fenced
write-back on generation/state/hash-pin/dict-pin); durable
checkpoints (`fetch_run` rows, `worker_id='skill-recompute'`, same
transaction as the segment) + interrupted-run recovery (rollback
leaves stale marks; next run converges); retryable vs terminal
states per M19 with ≤5 attempts per (hash, dict) scope and
re-eligibility on content/dictionary/route/permission changes;
deferred-work convergence under the shared 20/run detail budget
(`unavailable_retryable` → `DETAIL_AVAILABLE` when the budget
reaches the posting); permission-change re-eligibility
(`permission_blocked` → grant → pending, purge completed);
fail-closed deferral with B-8 structural blocking classification
and backoff accounting on checkpoints; oversized-pool liveness
bound retained (N≈18,298 simplified; classification at the B36
bound set).

## 2. Test counts (measured)

| Suite | Result |
|---|---|
| Gate 3c real-path harness PG16 (`run_gate3c.py`) | 40/40 PASS (run19; earlier runs' failures all traced to harness defects — stale identity-map reads, X12 precondition — fixed and re-proven) |
| Gate 3c real-path harness PG17 | 40/40 PASS (run19) |
| Offline unit/regression (gate3c units, cursor encoding, cursor, extraction, ingestion units, dedup) | 149 passed |

Harness: `run_gate3c.py` + `results_pg16.json` / `results_pg17.json`
in this directory; README documents E's re-run route against the
isolated integration candidate (`JOBINDEX_GATE3C_SRC`).

## 3. Seam X1–X14 real-path verdicts (DEP-E-I7)

Re-proven on the real persist path (generic `ingest_listing` +
Greenhouse `persist_greenhouse_posts`), triggers enabled
(`tgenabled='O'` asserted), `session_replication_role='origin'`
asserted, same-row-write eligibility clearing asserted:

- X5/X8 bulk close via complete-listing absence: eligibility
  cleared + stale in the same write; closed after the 72h closure
  grace (harness backdates `stale_since_at`, labelled).
- X6 merge loser: cleared + non-canonical; winner serves after
  recompute.
- X7 reopen: no auto-eligibility; recompute restores serving.
- X10 races: close-then-recompute and recompute-then-close both
  fence correctly; no resurrection.
- X11 recompute on closed job: clamped `eligible=false`, no
  exception.
- X12 rolled-back close: no partial stale/epoch state.
- X13 epoch exactness: exactly +1 for a current job (seam+guard,
  no double bump).
- X14 mixed persist ordering: occurrence→canonical and
  canonical→occurrence both commit.
- X1–X4/X9 pre-seam shapes remain spec-schema evidence (the seam
  ships in 0034; the real path cannot reproduce the pre-seam
  failure because the trigger is in the schema). E re-proves
  DEP-E-I7 on the integration candidate with this harness.

## 4. F-3B-7 pinned uuid↔cursor-id encoding

**Pin:** cursor payload `job_id` = `UUID.int` (128-bit unsigned
integer value of `job.id`). Encoding is a pure function of the
uuid — independent of dictionary version and weights epoch — so a
cursor's keyset position is unambiguous across dictionary/epoch
transitions. Implemented as `encode_job_id` / `decode_job_id` in
`matching/cursor.py` with payload range validation
(`0 ≤ job_id < 2**128`, bools rejected) in `_parse_payload`, and
`keyset_predicate_uuid` in `matching/keyset.py` binding the id
parameter as a PostgreSQL `uuid` (never a bare integer).
Regression: `tests/skills/matching/test_cursor_job_id_encoding.py`
(round-trip incl. boundaries, injectivity, order equivalence,
MAC-valid out-of-range rejection, dict/epoch-transition stability)
+ harness check `F3B7-pg-uuid-order-eq-int-order` (200 uuids:
`ORDER BY uuid` == `ORDER BY uuid.int` on PG16/PG17 — PG uuid
ordering is bytewise over the same 16 big-endian bytes).

## 5. Recompute-cost measurements (measured, disposable)

Adaptive sizing consumed per B V2 §2 (`choose_segment_size`
largest-feasible search; pairs 0.001; 12 s ceiling / 15 s budget;
T=S fallback; 64 MB admission; fail-closed deferral).

| Measurement | PG16 | PG17 | Reserve | Verdict |
|---|---|---|---|---|---|
| Segment N=44, S=500 (300-posting backlog → 40 canonical) | elapsed 1.42 s | elapsed 2.40 s | 4.39 s | inside reserve |
| Pool 1,044, S=500 | elapsed 4.92 s | elapsed 7.02 s | 11.41 s | inside reserve |
| Pool 6,044, S=134 | elapsed 1.93 s | elapsed 3.01 s | 11.99 s | inside reserve |
| Segment peak memory (tracemalloc) | 1.09 MB | 1.09 MB | 64 MB admission | far below |
| Deadline-starved segment (2 s remaining) | deferred `budget_deferred`, checkpoint written | same | — | fail-closed ✓ |
| VA decode, 2,000 occurrences | 10.3 ms | 99.6 ms (shared-VM contention) | — | ≤4% of segment elapsed; segment cost is dominated by DB round-trips, not the codec |
| Convergence | 40/40 canonical drained, 1 segment at N=44; interrupted (rolled-back) segment leaves 300 stale, next run drains | — | M25-shaped at this scale; production-shaped arrivals remain Gate 5 (X3 PARTIAL) |

VA slowdown note: the 2.3–3.6× figure from S11 pricing compared VA
decode against the SQL `int[]` path; measured here against a
Python list-copy baseline the ratio is 15× (PG16) to 45× (PG17,
shared-VM contention) but the absolute cost (10–100 ms per 2,000
occurrences) is immaterial against the
segment reserve. The C-4 claim (Python-codec incremental recompute
faster than SQL recompute) is consistent with segment elapsed
inside reserve at every measured scale; Gate 5 realized-density
re-measurement remains the final authority. Memory: decode working
set bounded by segment (tracemalloc peak recorded in results
JSON); no whole-corpus materialization. Locking: CAS fences
observed and retried (G9); F-3B-6 claim races resolve to exactly
one winner per generation (G8).

## 6. Problem register (RM-C-3C-01…)

| ID | Severity | Defect | Root cause | Fix | Regression evidence | Disposition / remaining risk |
|---|---|---|---|---|---|---|
| RM-C-3C-01 | medium | Artefact `context_rule_ref` had no engine mapping; context-required aliases would emit unconditionally | Loader carried refs as strings; engine needs `ContextRule` data | Ref-level mapping in `worker._context_rule` (tech-neighbour → req-vocab + any-tech-skill; go-language → capitalized; unknown → req-vocab, fail-closed) | Harness G1 extraction ids stable; unit suite green | Per-alias curated neighbour sets remain dictionary-activation scope; ref-level mapping is the Gate 3c bound |
| RM-C-3C-02 | high | Dictionary artefact path resolved against process cwd; worker launched outside repo root silently deferred all extraction | `DEFAULT_DICTIONARY_DIR = Path("data/...")` | Resolve against repository root via `Path(__file__).parents[3]` | Harness run from harness cwd extracts (G1 PASS) | Closed |
| RM-C-3C-03 | low | Identical refresh churns epoch (+2: stale-mark + recompute) | Gate 3a occurrence stale-mark trigger fires on `apply_urls` writes even when unchanged | No 3c fix (schema-owned); extraction skip + fingerprint stability preserved; recompute no-op skip when evidence unchanged and state current | G2 PASS (skipped=3, union stable, epoch 3→5 recorded) | Trigger column refinement is a Gate 5 / E-budget schema decision; cost bounded by segment sizing |
| RM-C-3C-04 | medium | 3 artefact token-mode aliases (`C/C++` etc.) normalize to multiple tokens; `AliasRecord` construction raised | Artefact match_mode vs engine token-shape invariant | Retry as NGRAM at load; skip only if still invalid (0 skipped, 3 reclassified of 32,576) | Loader probe + G1 extraction | Dictionary v2 should emit ngram (T1 finding carried) |
| RM-C-3C-05 | high | Canonical recompute unioned only the canonical job's own occurrences; merge losers' evidence dropped | Recompute loaded occurrences by canonical job_id only | Expand locked set to cluster members; union over members' live occurrences (C-1 order preserved) | G1 union == occurrence ids after dedup merge | Closed |
| RM-C-3C-06 | high | Dedup cluster merge violated `job_cluster_canonical_job_id_key` with ≥3 duplicates in one run | `_assign_dedup` absorbed one cluster only; the other cluster row kept a stale `canonical_job_id` | Merge all touched clusters; delete absorbed cluster rows before repointing canonical | X-block 5-identical-posting ingest passes; dedup unit suite green | Pre-existing defect (not 3c-introduced); fixed as real-path blocker |
| RM-C-3C-07 | medium | `unavailable_retryable` records could never converge | Hook never emitted `DETAIL_AVAILABLE`/`ROUTE_AVAILABLE` | Availability re-eligibility transitions in the hook | G4 convergence PASS | Closed |
| RM-C-3C-08 | medium | Permission grant write violated purge-shape CHECK | `PERMISSION_GRANTED` left `purge_required=true` outside `permission_blocked` | Compose `PURGE_COMPLETED` with the grant (evidence already purged at block) | G5 PASS | Closed |
| RM-C-3C-09 | low | Harness defects (seed FK order, `allocated_in` key, stale identity-map reads, G8 self-deadlock, SCALE seed NOT NULL, X12 precondition after X13) | Harness-only | Fixed in harness; each fix re-proven by rerun | Run19 40/40 both engines | Closed; no product-code impact |

Escalations: none (no issue reached 3 failed remediation attempts).

## 7. Remaining blockers / retained verification

- Gate 5: X3 M25 production-shaped convergence and X4 integrated
  admission conformance (Gate 3b PARTIALs carried); realized-density
  storage + recompute cost at integrated scale; pairs coefficient
  with real title-skew distributions (B-3); hosted re-measurement.
- E integration candidate: DEP-E-I7 re-proof with this harness
  (README route); B-side fencing integration (Gate 5).
- Dictionary activation: still prohibited (C2 human review
  outstanding); production extraction remains deferred
  (`budget_deferred:no_active_dictionary`) until activation.
- B Gate 5 contract pin: sizing consumed per V2 §2 as tasked;
  remote pin verification rides B's preservation batch
  (worker contract §8 item 1).
- F-3B-8 (KeyRing previous-kid window): fixed in Gate 3b on a
  newer base; not re-fixed here — coordinator merges.
- Landing: permanent migration numbers, renumber + lineage
  re-verification (Gate 3a carry-over); no push from this branch.

## 8. Checkpoint §27

Folded into `PRESERVATION_CHECKPOINT_2026-12-08.md` §27 at the overnight merge (§32); authoring draft: `CHECKPOINT_26_DRAFT.md` in this directory.
