# M24 test plan — schema / provenance / concurrency (Gate 3 entry)

**Requirement (M24):** schema, provenance and concurrency tests pass on
disposable **PG16 and PG17** before persistent ingestion integration
(Gate 3c); the matrix repeats integrated at Gate 5. This plan is the
test inventory; tests are authored at Gate 3 (3a schema parity, 3b
provenance/concurrency proof) against the Gate 3 schema — **no
persistent schema implementation before Gate 3 prerequisites pass**.
Schema-free scaffolding that exists today (Gate 2 T3 db-marked tests on
disposable PG16.15/PG17.12: admission, cursor/keyset/IDF) is reused,
not rewritten.

Environments: disposable clusters only (loopback; existing harnesses
PG16.15 / PG17.12 patterns), `JOBINDEX_DATABASE_URL` disposable DSNs,
protected-name guard intact. Every test below runs on **both** majors;
a pass on one major only is a failure. Labels: disposable-measured;
hosted not measured.

## 1. Schema parity (Gate 3a; M11/M14/M24)

| ID | Test | Pass criterion |
|---|---|---|
| S1 | Migration upgrade → downgrade → re-upgrade, explicit revision (never bare `upgrade head`) | clean cycle both majors; applied-set assertion exact |
| S2 | Model↔migration definition parity (columns, types, constraints, indexes incl. partial GIN predicate) | zero definition diffs |
| S3 | `intarray` extension ordering: install precedes GIN creation; pre-existing `smallint[]` use unaffected (OPERATOR qualification) | fresh-DB cycle green; existing search tests unchanged |
| S4 | Two-key approval metadata defaults: new source rows default-none (metadata AND skill approval false) | insert-without-flags ⇒ not eligible |
| S5 | Dictionary tables: int32 ID immutability (update of ID rejected), alias/mapping FK integrity | constraint violations raised, no silent rewrite |
| S6 | Downgrade restores pre-migration state (no orphan tables/columns/indexes) | schema diff vs pre-upgrade = empty |

## 2. Provenance correctness under concurrency (M17; Gate 3b)

Canonical materialization must stay correct under concurrent grants /
revocations, metadata changes, extraction/dictionary updates, closure /
reopening, replacement, merge/split, and Track E retention operations.
Fail closed whenever provenance cannot be proven current.

| ID | Scenario | Pass criterion |
|---|---|---|
| P1 | Grant skill-approval while extraction writes in flight | materialized set reflects exactly one consistent approval snapshot; no torn state |
| P2 | Revoke approval concurrently with match reads | no post-revocation response contains revoked skill influence (score/rank/presence/metadata) |
| P3 | Metadata approval revoked, skill approval intact (and vice versa) | eligibility false in both single-key cases (two-key AND) |
| P4 | Dictionary bump during extraction batch | rows carry the dict_version they were extracted under; `success`→`outdated` re-eligibility exact |
| P5 | Description-hash change mid-batch | stale-hash evidence never materializes as current |
| P6 | Job closure + reopening race with extraction | closed occurrence extracts nothing; reopened occurrence re-eligible exactly once |
| P7 | Replacement posting (same identity, new occurrence) | provenance points at live occurrence only; superseded evidence inert |
| P8 | Merge/split of canonical jobs | skill sets recomputed from surviving occurrences; no duplicated or orphaned evidence |
| P9 | Track E retention eviction of a job with skill evidence | evidence removed/closed per retention contract; matching never serves evicted job; tombstone semantics per E S-5 kinds |
| P10 | Provenance row corrupted/missing (fault injection) | fail closed: job excluded from matching, error surfaced, no partial materialization |
| P11 | Concurrent duplicate extraction attempts (same posting) | exactly one durable evidence write (generation fencing; stale generation cannot overwrite) |
| P12 | M23 permission withdrawal mid-flight | state → `permission_blocked` + `purge_required`; retained evidence purged; matching influence zero |

## 3. Epoch invalidation + leakage differentials (M22; Gate 3b)

| ID | Scenario | Pass criterion |
|---|---|---|
| E1 | Revocation bumps weight epoch | new epoch excludes revoked skill from df/weights; old epoch unservable |
| E2 | Historical cursor presented after epoch bump | fail closed: restart contract error, no page served from stale epoch |
| E3 | Differential leakage oracle, current epoch: corpora B vs B+R (unique-skill, df-inflation, top-rank, boilerplate probes), ≥50 frozen queries + full walks + error paths | byte-identical responses AND identical weights tables |
| E4 | Same oracle against **every servable historical epoch** | byte-identical per epoch; restricted skills influence no epoch |
| E5 | Epoch recomputation under concurrent revocation | recompute either completes on pre-revocation snapshot (then immediately superseded) or aborts — never a mixed-epoch weights table |
| E6 | Suspect/unsafe epoch (recompute failed) | page-1 503 `MATCH_EPOCH_RECOMPUTING` semantics; no partial/leaky page-1 results (QF-13(a)) |
| E7 | Rarity-weight leakage via ordering only | result order identical B vs B+R (weights included in oracle, not just scores) |
| E8 | Error-path leakage: invalid cursor/epoch errors | error bodies identical with/without restricted probes present |

## 4. Cursor / keyset / IDF (M16; extends Gate 2 T3 db tests)

| ID | Scenario | Pass criterion |
|---|---|---|
| C1 | Tamper each bound field independently (version, kid, dict_version, weights_epoch, keyset key, fingerprint, filter hash, sort mode) | every single-field tamper rejected; unbound result-affecting parameter = defect (parameter-enumeration test) |
| C2 | Cross-session fingerprint inequality (per-session salt, domain-separated key) | same skill set, different sessions ⇒ different fingerprints; unsalted construction absent |
| C3 | Kid rotation: dual-verify window ≤24 h, then retired kid rejected; salt rotation invalidates prior cursors | window behaviour exact; compromise revocation ⇒ immediate restart |
| C4 | Keyset pagination with NULL `sort_at` (`sort_at DESC NULLS LAST`) | full walk = reference order incl. NULL block; no duplicates/skips at NULL boundary |
| C5 | Cursor stability under concurrent updates/evictions mid-walk | walk either completes on its epoch snapshot or restarts cleanly; never mixes epochs |
| C6 | IDF integer arithmetic: `w = floor(1000×ln((N+1)/(df+1))) + 1` at N/df extremes | no overflow (64-bit intermediate), rounding/version pinned (`idf1000_ln_v1`), df=0 and df=N defined |
| C7 | Deep-page cost parity (page after rank 4,000) | per-page budget = first-page budget (rows/buffers criteria, M21) |
| C8 | Admission interplay: rejected request (503) does not invalidate cursor/epoch | same cursor succeeds on retry |

## 5. Extraction-state + convergence hooks (M19/M25; schema-side)

| ID | Scenario | Pass criterion |
|---|---|---|
| X1 | Retryable vs terminal state transitions (each re-eligibility rule: dict bump, permission grant/withdrawal, hash change) | transition table exact; terminal states have no retry edge; attempts bounded per (hash, dict_version) |
| X2 | Skip rule: success + unchanged (hash, dict_version) ⇒ skip; any change ⇒ re-eligible | skip/extract decisions exact across repeated refreshes |
| X3 | Budget-deferred postings remain eligible next run; oldest-first priority | convergence under stated capacity/arrival assumptions (M25 production-shaped case at Gate 5) |
| X4 | Limiter rejection ⇒ `budget_deferred` only (never terminal) | state mapping exact vs B Gate 5 contract (see ADMISSION_DESIGN conformance plan) |

## 6. Privilege / exposure (QF-14(a), SEC-08 lesson)

| ID | Scenario | Pass criterion |
|---|---|---|
| R1 | Reader roles cannot bypass provenance predicates (direct table reads vs API views) | restricted evidence invisible to reader roles; RLS/grant assertions green |
| R2 | No provenance-critical state in reader-readable GUCs | GUC inventory assertion; epoch/approval state read from tables only |
| R3 | Skills never enter `search_tsv_approved` | tsvector content assertion on approved jobs with skills |

## Execution order at Gate 3

3a: S1–S6 (+ C6 arithmetic, schema-independent). 3b: P1–P12, E1–E8,
C1–C5/C7–C8, X1–X2, R1–R3 — all green on PG16+PG17 before 3c
ingestion integration. Gate 5: full matrix repeated integrated +
X3/X4 production-shaped + admission conformance (ADMISSION_DESIGN).
F re-runs M22 behaviours integrated at activation (QF-11(b)); test IDs
above are the stable handles for F's re-proof.
