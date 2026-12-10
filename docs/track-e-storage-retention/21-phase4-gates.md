# Track E Phase 4 — Verification Gates (JI-PROMPT-2026-12-08-02 §6 Phase 4)

Branch `ji-2026-12-08-02-storage-retention`. Phase 3 preserved @`4bb9b1b0` (push #4, base `33240db2`). Checkpoint §44. Harnesses PG16 :55436 / PG17 :55437 disposable; explicit revisions only; NO_PROXY sanitized for offline runs. No hosted change; hosted stays 0021/152 jobs/extraction off. W1–W17 latency acceptance and hosted quota accounting remain **not measured** (G9).

## Gate verdicts

| Gate | Verdict | Evidence |
|---|---|---|
| G1 constants freeze | **pass** | Every admission/pressure constant carries measured basis or explicit estimated label + re-derivation trigger; E-R01 recalibration measured (below) |
| G2 combined deadlock (X1–X8 + C1–C10) | **pass** | 23/23 PG16 + 23/23 PG17 vs B C1 advisory-lock candidate `0ec4497ed234`; deadlock delta 0 every row; I2 lock-wait sampler clean; re-run rows if C1 changes: X1,X2,X5,X7,C1,C2,C4,C8 |
| G3 Gate C fencing integration | **pass** | Rate tables in reconciliation decomposition (absent-table guard proven); advisory band helper lock-free; finalize enforced on fence path; Gate C claim-SQL itself ships after this matrix (now green) |
| G4 invariants/lifecycle | **pass** | Sweeps all 0 after P2→P1→maintenance; promotion/rediscovery green; F1 prune precision; op-record growth inside 30 d arithmetic (simulated 90 d, labelled) |
| G5 trigger finalization | **partial (blocked on M18)** | E-R06 guard enforces: planning allowance 182 B/job + C5 fixed warnings 10.91/13.06 MiB (estimated) bind capacity paths; `assert_trigger_constants_freezable()` raises until C M18 measured set lands; D-2 ceilings (8 MiB/200 B/job) binding; S5 reservation 9.28 MiB provisional @10k reconciled without double-counting (rate tables decomposed per G3); triggers remain provisional, `trigger_constants_frozen=False` |
| G6 reconciliation + rollback | **pass** | 7 crash-injection tests: zero phantom bytes on every path; drift classification boundaries unit-proven; 0025 downgrade/re-upgrade with data, 2 cycles PG16+PG17, 12/12 pre-0025 relations at parity (0025-table data dropped on downgrade by design, recorded) |
| G7 change_event audit authorization | **blocked (Uzair decision)** | Packet prepared: `22-g7-change-event-authorization-packet.md` — Options 1 authorize / 2 require retention / 3 defer; E recommends Option 1. Blocks permanent adoption, not testing |
| G8 36-failure consumption | **pass** | E5 closed pre-existing proven (36 = NO_PROXY env artifact, 2 = load flakes, zero E-introduced); NO_PROXY sanitization applied in Phase 4 runs; timing-flake monitoring via S1 at integration |
| G9 latency boundary | **pass (by record)** | W1–W17 correctness PASS stands; latency acceptance not measured (S4 not dispatched); no latency claim in Phase 4 evidence |
| G10 S1 guard patch procedure | **prepared** | E-R03 proven: frozen-HEAD DB collection 339; integrated Phase 4 tree collects 384 (339 + 2 E-R01 + 9 E-R04/G6 + 11 E-R02/G4 + 23 Gate C). Phase 5 re-measures on the integrated candidate — never summed — and Uzair pushes the workflow patch via operator route |

## Verification concerns E-R01…E-R06

- **E-R01 — pass (corrected + proven).** Pre-correction reserved/db-delta 0.694, drift +7,638,462 B (under-reserved). Causes: missing change-event term, raw-basis retained estimate. Measured: event 402.8–415.7 B at 2.0 events/update; churn 831.4 B/update permanent. Correction: `EST_CHANGE_EVENT_BYTES=416`, `EVENTS_PER_UPDATE=2`, conservative retained basis; marginal 5,519 B/posting (current-schema 5,237 covers Phase 3 slopes 4,857.856/4,927.488). Post-correction concurrent proof (8 workers): coverage 1.235/1.336/1.914, drift −5,575,996 B. Residual: lock-timeout fail-closed batches write deferred tombstones without reservation charge (bounded, absorbed at reconcile; coverage stayed >1.2×) — flagged for Gate C integration review.
- **E-R02 — pass with policy residuals for ratification.** Pre-fix unbounded/absorbing (measured 776 B/row logical; re-presentation slides horizon; over-hard pauses both freeing paths). Mechanism: deferred record cap on estimated tombstone bytes (default frozen hard cap 40 MiB; charges 930 B/deferred, 596 B/closed), refreshes always succeed, overflow is explicit exactly-once accounting (per-run + cumulative counter across epochs). Finite capacity 45,100 deferred-only rows at frozen caps; post-fix physical plateau within one page after VACUUM FULL; resumption drains oldest-first exactly-once. **Ratification items:** (1) U-6 "deferred writes still succeed" refined to "row or explicit overflow accounting"; (2) identities vanishing during overflow are counted, individually unrecoverable unless re-presented while listed; (3) physical band exit needs VACUUM-class maintenance; (4) expired audit rows occupy cap until 30 d prune.
- **E-R03 — pass (proven by counts).** 339 = `tests/db` at frozen HEAD; 349 = `tests/db` + admission units on the pre-4cf8a4f tree; file 14's label was a selection mislabel. No commit collects 349 for tests/db alone; no duplicate node IDs.
- **E-R04 — pass.** Latent wipe bug found (history reset to ≤1 record per evaluation) + unbounded-growth risk behind it. Measured before: 1.82 MB column / 109.8 MB relation / 1,426 ms mean append @1000. Fix: carry history across `_s2` replacement; bound to 12 full records + summary (trigger/band counts, ≤12 decisions, SHA-256 hash chain); newest + pending decision never pruned. After: 22.8 KB column flat, ~97 ms append, O(1) in N. WAL figures are cluster-wide upper bounds (contaminated), labelled.
- **E-R05 — pass (hole real, fixed).** Pre-fix true-up fenced only on the reservation-row token; post-reserve steal persisted (reproduced). Fix: `validate_persist_claim` (`SELECT … FOR SHARE` on `serverless_task_queue`) at the merged-order position before job locks; abort → rollback → `finalize_admission(committed=False)` → `LostFence`. C1/C2a/C2b/C8 pass with fix; C8 M28 window measured (3/3 H4 hits, steal 0.018–0.18 s, stale worker persisted 0 jobs every hit).
- **E-R06 — pass (guard enforced; G5 partial by design).** `SKILL_BYTES_PER_JOB=0` is a measured slot only; planning allowance 182 B/job charges capacity paths; hard guard raises on freeze attempts while M18 unmeasured or D-2 breached. No trigger/production claim uses the zero allowance.

## Integrated verification

- Units (admission/artifact/controller/parity): 57 passed.
- Phase 4 DB suites on integrated HEAD (PG16 fresh @0025): 49 passed (admission, quota, pressure, crash, boundedness, G4, artifact).
- Gate C matrix: 23 passed PG16 + 23 passed PG17 (integrated schema 0024→0025→0026→0027→0028 provisional; RLS parity f|f|f|f all roles both engines; renumbering: B 0026 down_revision override in test copy only, final numbers at central allocation after 0025).
- Integration break found + fixed: 0027 drops `serverless_task_one_live_per_source`, breaking `ON CONFLICT (source_id) WHERE …` arbiter inference — both inserts now bare `ON CONFLICT DO NOTHING` (both-schema safe).
- Full `tests/db` regression (PG16 fresh @0025, search DSN pointed at the disposable DB): **359 passed / 2 failed** of 361 (gatec file excluded — run separately both engines). Both failures (`test_budget_state_seed`, `test_t_s1_04_drift_detected_and_epoch_reset`) pass on a fresh solo DB (21/21 schema+reconciliation) — cross-suite state pollution, the pre-existing ordering-sensitivity class documented since Phase 3; no Phase 4 regression evidenced. An earlier 44-failure run was an environment artifact (search DSN defaulting to a non-running 55432 cluster → HTTP 503), dispositioned by rerun with correct DSN. S1 at integration remains timing authority.
- 41 named safeguard tests: T-S1/T-S2/T-S3/T-S4/T-S5 suites executed across Phases 1–4 with complete-set accounting in checkpoint §§41–44; s3_06 fake-clock hardened (5/5 repeated runs pass under load).

## Push #5 request

Milestones integrated locally: `dff7eef` (E-R registration), `f33e1ec` (E-R04/G6), `4c4a499`+`2041d7a`+`5563b50` (E-R01/E-R03/E-R06/G1), `2b91740` (E-R02/G4), `0307695` (G2/E-R05/G3), `93f46c2` (integration test fixes), + §44 commit. Requesting preservation push #5 onto `ji-2026-12-08-02-storage-retention-e1` (base `4bb9b1b0`, re-verified before execution). Manifest = diff vs `94a249e`. Labelled preservation snapshot, not an integration release.

## Decisions pending Uzair

1. Push #5 approval.
2. G7 `change_event` authorization (packet 22; E recommends Option 1).
3. E-R02 U-6 refinement ratification (overflow accounting semantics + residuals above).
4. C M18 measured set → G5 trigger finalization (C Gate 3a; measured fixed >8 MiB triggers C stop-and-decide).
5. B C1 candidate finalization → re-run Gate C rows X1,X2,X5,X7,C1,C2,C4,C8 if candidate changes from `0ec4497ed234`.
