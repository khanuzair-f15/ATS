# M24 Gate 3b extension Part 2 — S11+VA concurrency/provenance (disposable)

**Scope:** disposable only; local commit, no push; hosted **not
measured**. Schema under test: `s11/design/s11_schema.sql` +
`va/schema/va_schema_delta.sql` (VA: `job_occurrence.skill_ids_enc`
bytea delta-varint, decode via `skill_ids_enc_decode` / view
`job_occurrence_decoded_skill_ids`; `job.skill_ids int[]` + partial GIN
unchanged). Full 41-ID inventory: `gate3-prep/M24_TEST_PLAN.md`.
Prior evidence: gate3a-s1 subset 22/22 both engines; S11 extension
15/15 (`s11/m24/M24_S11_REPORT.md`). v2 fixture UNAPPROVED, test-only;
synthetic dict v11/v12 drive flip mechanics.

**Environments (measured):** fresh disposable `initdb` loopback
clusters, PostgreSQL **16.16** (port 55511) and **17.12** (port
55512), stopped after the run. Harness: `run_3b.py` (this directory);
results `results_pg16.json` / `results_pg17.json` — **85/85 checks
PASS on both engines, identical verdict sets**.

**Worker stand-in (read this first):** the spec schema ships no
recompute worker, so the harness implements a reference recompute
embodying the frozen M17 contract (Gate 1 freeze: canonical union =
derived union over eligible occurrences only; lock order
source/approval → job `FOR UPDATE` → occurrences `ORDER BY id`; epoch
compare-and-swap on recompute writes; every eligibility-affecting
mutation recomputes or stale-marks in the same transaction). Eligible
occurrence (harness encoding of M23 §3.2 rule 1): live, apply URL
present, extraction `success`/`success_none_recognized`, `dict_version`
= pinned active version, `skill_description_hash` = job
`description_hash`, source `skill_permission_basis='permitted'`, both
approval folds (by `recorded_seq`) = `approve`. Naive variants (no
lock, no CAS, no stale-mark, stale-mark without epoch bump) are run
deliberately to measure which properties the **schema alone** enforces
and which are **worker duties** — the F-3B findings below are exactly
that boundary. Interleavings are deterministic two-connection
barriers (lock waits measured via task non-completion, not sleeps
alone). Harness conventions needing Gate 3c confirmation:
`source_key = platform_key || '-' || tenant_key`; fingerprint =
SHA-256/128 over (pin, contributing occurrence ids + enc bytes, fold
decisions).

## New-case results (all measured, both engines)

| Case | M24 IDs | Result |
|---|---|---|
| setup_va (12 checks) | S2p S3 S4 S5 C6 | VA backfill `decode(encode(x))=x` per seeded row; occ `int[]` dropped; partial GIN predicate intact; `&&` executes; defaults deny-by-default; registry immutability/FK/append-only rejections; IDF extremes `df=0→10311, df=N→1`; epoch formula CHECK pins `idf1000_ln_v1` |
| 1. Grant/revoke during recompute (9) | P1 P2 P3 | Compliant revoke: stale-mark blocks on recompute job lock; after commit job is `stale` and absent from `match_eligible_job`; post-revoke materialization = `{}`. Grant race: materializations only ever `{}` or `{1,2}` (one consistent snapshot, no torn set). REPEATABLE READ in-flight recompute still reads pre-revoke folds (snapshot frozen) — safety comes from stale-mark serialization, not isolation level. Naive revoke (insert only): revoked skills served until next recompute → **F-3B-1**. P3: metadata-revoke alone excludes (two-key AND) |
| 2. Dictionary bump mid-recompute (7) | P4 | Pinned recompute completes on v11, single-version union `{1,2}` (no mixed write); post-flip the v11 job remains in `match_eligible_job` → **F-3B-2**. Pin-recheck variant aborts to `stale` (fail closed). Post-bump recompute excludes `outdated` v11 evidence; registry trigger rejects skill retired in v12; re-extracted v12 union `{1,3}` |
| 3. Merge/split with VA evidence (4) | P8 | Merged VA-decoded union `{1,2,4}` equals int[]-path reference union; enc bytes unchanged by repoint; loser excluded (CHECK `eligible_implies_canonical_open` forces ineligible+stale in the same write — fail-closed shape, measured); evidence conserved; split restores `{1,2}` / `{2,4}` exactly |
| 4. Track E retention interaction (5) | P9 | FK RESTRICT blocks job delete before occurrences; eviction blocks behind in-flight recompute locks, then proceeds; recompute after eviction: row absent → clean skip; eviction-first: CAS write 0 rows, no resurrection. Tombstone kinds (E S-5) are not represented in the spec schema — that portion is not-run |
| 5. Reader non-bypass / VA decode (15) | R1 R2 R3 P10 | `search_reader` denied: `job_occurrence` (enc unreachable), decode view (no grant — verified), `job.skill_ids`, `skill_approval_record`, `source.skill_permission_basis`. Restricted (`restricted_retain_no_use`) evidence excluded from union; reader match view shows no skill-9 rows. Owner-forced eligible flag **is** served by the view → **F-3B-3**. Malformed enc (truncated / overlong varint, zero delta, out-of-registry skill) rejected by trigger, no row written. Decode fn executable by reader on literals only (pure fn, no data path). No GUC state in schema (R2). Skill labels absent from `search_tsv_approved` (R3). Superuser trigger-disable bypass: out of threat model, not tested |
| 6. Concurrent recompute, same job (3) | P1/P8 oracle | Locked variant: final union = union of both evidence sets, no lost update. Naive (no lock/CAS): lost update measured → **F-3B-4**. CAS variant: stale writer 0 rows, retry converges |
| 7. Epoch publish during recompute (5) | E5 E1 | Union unchanged by mid-recompute publish (epoch-independent); pinned-epoch score stable, current-epoch score differs; predecessor `superseded_safe` in 2-epoch window; E+2 publish drops epoch 1 → cursor state `retired`; df input over eligible jobs only (restricted skill 9 absent) |
| 8. Revocation purge with VA (5) | P12 P2 | Purge shape CHECK: `permission_blocked` + retained enc + no purge pending unrepresentable. Compliant withdrawal blocks behind occ share-locks; post-purge enc NULL, recompute `{}`. Pre-purge in-flight recompute fenced by epoch-bump stale-mark (CAS 0 rows, no reintroduction). Stale-mark **without** epoch bump reintroduces purged skills → **F-3B-5** |
| 9. Hash change / close-reopen / replacement (5) | P5 P6 P7 | Hash change: stale-hash evidence excluded, restored after re-extraction; closed occurrence contributes nothing; reopened re-eligible exactly once; replacement: union from live occurrence only |
| 10. Duplicate extraction (2) | P11 | CAS on `(state, attempts)`: exactly one durable write, stale generation fenced. Unfenced direct write overwrites (no generation column) → **F-3B-6** |
| 11. Provenance corruption (3) | P10 | Fingerprint mismatch detected → stale-mark fail-closed, excluded until recompute; `current` without fingerprint unrepresentable (CHECK) |
| 12. Extraction states (6) | X1 X2 | Skip rule exact (success+unchanged skip; outdated re-eligible); bogus state, attempts>5, success-without-enc, `success_none_recognized` NULL-enc all rejected (VA shapes) |
| 13. Differential mini-oracle (4) | E3p E4p E7p E8p | B vs B+R (3 restricted jobs, unique skill 9 + df-inflation): responses byte-identical, df vector identical, ordering identical, unknown-epoch cursor state identical. **Partial** evidence only — full ≥50-query API oracle not-run |

## 41-ID mapping

Status: **PASS** = run here, both engines · **PASS-PRIOR** = proven
in gate3a-s1 / S11 reports · **PARTIAL** = run here in part, remainder
named · **NOT-RUN** = not run, reason named.

| ID | Description | Status | Evidence / reason |
|---|---|---|---|
| S1 | Migration upgrade→downgrade→re-upgrade | NOT-RUN | No Alembic migration authored (central reservation pending); spec-build apply is not an upgrade cycle |
| S2 | Model↔migration definition parity | PARTIAL | Run: VA apply, backfill verify, column/GIN-predicate inventory post-VA. Model↔migration parity needs the migration |
| S3 | intarray ordering + GIN | PARTIAL | Run: `&&` executes, partial GIN predicate intact post-VA. Fresh-DB install ordering + existing search tests = migration/integration (gate3a S3 PASS on C5 schema) |
| S4 | Two-key defaults deny-by-default | PASS | setup_va (S11+VA); gate3a prior |
| S5 | Dictionary ID immutability, FK integrity | PASS | setup_va (slim registry guard); activation guard PASS-PRIOR (S11) |
| S6 | Downgrade restores pre-migration state | NOT-RUN | Needs migration (as S1) |
| P1 | Grant during extraction/recompute | PASS | case1 (contract recompute); integrated worker re-proof at Gate 3c/5 |
| P2 | Revoke vs match reads | PARTIAL | case1+case8: compliant path passes; schema-alone enforcement absent → F-3B-1, closure = Gate 3c mutation hooks |
| P3 | Single-key revocation (two-key AND) | PASS | case1; gate3a + S11 proof 5 prior |
| P4 | Dictionary bump during batch | PARTIAL | case2: pin behaviour, outdated exclusion, registry rejection run; batch-scale row versioning = worker (3c); F-3B-2 |
| P5 | Description-hash change mid-batch | PASS | case9 |
| P6 | Closure/reopening race | PASS | case9 (schema+recompute level; extraction-worker race re-proof 3c) |
| P7 | Replacement posting | PASS | case9 |
| P8 | Merge/split canonical jobs | PASS | case3 |
| P9 | Track E retention eviction | PARTIAL | case4: FK order, lock behaviour, no resurrection run; E tombstone kinds (S-5) absent from spec schema → tombstone semantics NOT-RUN |
| P10 | Corrupted/missing provenance | PASS | case5 (malformed enc) + case11 (fingerprint); gate3a shape prior |
| P11 | Concurrent duplicate extraction | PARTIAL | case10: CAS fencing proven; no generation column → F-3B-6; B fencing integrated = Gate 5 |
| P12 | M23 withdrawal mid-flight | PASS | case8 (F-3B-5 contract requirement) |
| E1 | Revocation bumps epoch, df excludes | PASS | case7 df exclusion; S11 epoch mechanics prior |
| E2 | Historical cursor after bump | PASS-PRIOR | S11 Retention (a): `MATCH_CURSOR_EPOCH_RETIRED`, never re-scored; case7 cursor-state adjacency |
| E3 | Differential leakage oracle, current epoch | PARTIAL | case13 mini-oracle (SQL level, probe corpus) identical; full ≥50-query + walks + error paths needs serving stack/F |
| E4 | Oracle vs every servable historical epoch | PARTIAL | Identical df ⇒ identical weights per epoch by frozen formula (case13+case7); per-epoch response oracle at scale not-run |
| E5 | Epoch recomputation under concurrent revocation | PASS | case7: publish atomic, union epoch-independent, pinned score stable; mixed weights table unrepresentable (artefact-side, S11) |
| E6 | Suspect epoch 503 semantics | PASS-PRIOR | S11 STOP-2 + proof 4 (PG/classifier level; API 503 simulated there, not re-run) |
| E7 | Ordering-only leakage | PARTIAL | case13 ordering identical; full oracle not-run (as E3) |
| E8 | Error-path leakage | PARTIAL | case13 cursor-state shape identical; API error bodies not-run (F) |
| C1 | Cursor field tampering | NOT-RUN | Integrated serving/F re-proof (QF-11(b)); cursor crypto is app-layer |
| C2 | Cross-session fingerprint inequality | NOT-RUN | As C1 |
| C3 | Kid rotation windows | NOT-RUN | Serving ops; as C1 |
| C4 | Keyset pagination NULL sort_at | NOT-RUN | Integrated walk; Gate 2 T3 schema-free tests are adjacent evidence, not an M24 pass |
| C5 | Cursor stability under concurrent updates | PARTIAL | Epoch-snapshot half: case7 + E2 prior. Mid-walk eviction interplay NOT-RUN |
| C6 | IDF integer arithmetic | PASS | setup_va extremes + formula CHECK; stored-weights match gate3a (C5), artefact recompute S11 Retention (c) |
| C7 | Deep-page cost parity | NOT-RUN | Scale/benchmark (Gate 5) |
| C8 | Admission interplay (503 vs cursor) | NOT-RUN | B admission + F integration |
| X1 | Retryable/terminal transitions | PARTIAL | case12: vocabulary + VA shape CHECKs run; transition-edge table is worker logic (3c) |
| X2 | Skip rule | PASS | case12 |
| X3 | Budget-deferred convergence | NOT-RUN | Production-shaped capacity case = Gate 5 (M25) |
| X4 | Limiter rejection ⇒ budget_deferred | NOT-RUN | B Gate 5 contract; state vocabulary covered under X1 |
| R1 | Reader non-bypass | PASS | case5 (F-3B-3 trust boundary) |
| R2 | No provenance state in GUCs | PASS | case5 schema inventory; app-side GUC review remains a 3c code duty |
| R3 | Skills never in search_tsv_approved | PASS | case5 |

**Counts:** PASS 17 · PASS-PRIOR 2 · PARTIAL 12 · NOT-RUN 10 · total 41.
Both engines identical verdicts for every run-here check.

## Findings (permanent IDs F-3B-n)

- **F-3B-1 (high) — schema does not stale-mark on approval/permission
  mutation.** A bare `skill_approval_record` revoke (no stale-mark)
  leaves `match_eligible_job` serving revoked-skill influence until
  the next recompute (measured, case1 RR+naive). P2's criterion holds
  only under the frozen mutation-hook contract. Closure: Gate 3c hook
  enumeration must stale-mark (with epoch bump, F-3B-5) in the same
  transaction as every approval/permission write; consider a
  defence-in-depth PG trigger as belt-and-braces (design decision for
  the reserved migration).
- **F-3B-2 (medium) — `match_eligible_job` has no dict-currency
  predicate.** After a dictionary flip, a v11-materialized job remains
  in the view until recomputed (measured, case2). Serving must pin
  `skill_dict_version` = pinned version on every match query (M16
  pinned-version candidates), or the migration adds a currency
  predicate to the view. Decide at Gate 3a/3c; until then the view
  alone does not fail closed across a bump.
- **F-3B-3 (medium) — view trusts the eligibility flag; worker role
  undefined.** An owner-forced `skill_match_eligible=true` on a
  restricted-source job is served by the view (measured, case5).
  Non-bypass therefore rests on recompute correctness + grants. The
  spec schema defines no worker role (harness ran as owner); the
  migration must define least-privilege worker grants and re-assert
  the reader grant surface **after** VA objects are created (the
  decode view is currently ungranted to `search_reader` — verified
  denied — but that is creation-order dependent, not asserted).
- **F-3B-4 (medium) — recompute lock/CAS unenforced by schema.**
  `skill_provenance_epoch` is a plain column; a lock-free,
  CAS-free recompute loses updates (measured, case6). The frozen lock
  order + epoch CAS are worker duties; the migration could enforce
  epoch monotonicity (+1 per current-write) by trigger.
- **F-3B-5 (high) — stale-mark must bump the CAS token.** A stale-mark
  that sets `stale` without incrementing `skill_provenance_epoch`
  lets a pre-purge in-flight CAS recompute reintroduce purged skills
  (measured, case8). Contract requirement (add to Gate 3c hook
  spec): every eligibility-affecting mutation's stale-mark increments
  `skill_provenance_epoch` in the same transaction — or recompute
  holds occurrence `FOR SHARE` locks (harness compliant path does
  both; either alone sufficed in the measured interleavings).
- **F-3B-6 (low) — no occurrence generation column.** Duplicate-
  extraction fencing relies on the `(state, attempts)` CAS predicate
  convention (proven, case10). Freeze the fencing predicate
  (retryable state AND attempts = expected AND hash/dict pins) in the
  worker spec, or add a generation column in the reserved migration.

Measured schema strengths (no action): merge CHECK forces
ineligible+stale in the same write as `is_canonical=false`; purge
shape makes blocked-with-retained-evidence unrepresentable without a
pending purge; VA registry trigger rejects malformed/out-of-window
encodings on write; FK RESTRICT enforces eviction ordering.

## Reproduction

```
~/workspace/jobindex-q22/venv/bin/python run_3b.py            # both engines
~/workspace/jobindex-q22/venv/bin/python run_3b.py --engine 16
```

Scratch: `~/workspace/jobindex-q22/m24-3b-scratch/` (clusters,
removed/recreated per run; clusters stopped after). Labels:
disposable-measured (PG16.16/PG17.12); hosted not measured; v2
fixture unapproved, test-only. Gate 5 repeats the full matrix
integrated; F re-runs M22 behaviours at activation (QF-11(b)).
