# DEP-E-I7 seam verification — canonical-change hook in the persist transaction

**Origin:** E-R01 re-proof seam finding (E file 34 §6, `34-va-final-consumption-er01.md`): stale/closed status transitions violate `ck_job_skill_eligible_implies_canonical_open` unless `skill_match_eligible` clears inside the persist transaction; production integration must run the DEP-E-I7 canonical-change hook in-transaction or the constraint blocks persist.

**Labels:** disposable PG16.16 + PG17.12 **measured** (fresh `initdb` per engine, spec schema `s11_schema.sql` + VA delta + `gate3a-duties/duties_schema.sql`, then `seam_schema_delta.sql`); hosted **not measured**; integrated (Gate 3c/Step 6) re-proof retained. Harness: `run_seam.py`; results `results_pg16.json` / `results_pg17.json` — **37/37 checks PASS on both engines**.

## 1. The seam, precisely (pre-delta measurements)

`ck_job_skill_eligible_implies_canonical_open` (`NOT skill_match_eligible OR (is_canonical AND status='open')`) is an **immediate, non-deferrable CHECK**: PostgreSQL evaluates it at every statement boundary, not at commit. Measured consequences on the Gate 3a duties schema (which stale-marks approvals/occurrences/hash/dict-flips but has no trigger on `job.status`/`job.is_canonical`):

| Case | Shape | Measured result |
|---|---|---|
| X1 | Bare `UPDATE job SET status='closed'` on an eligible job | **CHECK violation** (`ck_job_skill_eligible_implies_canonical_open`); job unchanged |
| X2a | One tx: close, then clear eligibility | **Aborts at the close statement** — "same transaction" alone is **insufficient**; in-tx ordering is load-bearing |
| X2b | One tx: clear eligibility (+stale+epoch+1), then close | Passes every statement boundary |
| X3 | Single statement: close+clear+stale+epoch+1 | Passes |
| X4 | Bulk `UPDATE … WHERE id = ANY(…)` complete-listing close (E persist shape), bare | **CHECK violation**; no partial close (statement atomicity) — E persist blocked |
| X11pre | `skill_recompute_write(eligible=true)` on a closed job | Raises CHECK (defense in depth, but exception-shaped) |

**Refinement of E's wording (measured):** E's "clears in the same transaction" is necessary but not sufficient. The binding requirement is: eligibility clears **in the same row write as the canonical transition, or in an earlier statement of the same transaction**. A hook that runs after the canonical write within the same transaction still aborts.

## 2. Seam design (C-owned, `seam_schema_delta.sql`)

Two objects, both absorbed into the reserved Gate 3a migration:

1. **`trg_a_job_canonical_seam`** — `BEFORE UPDATE OF status, is_canonical ON job`. When the new canonical shape is not servable (`NOT (is_canonical AND status='open')`), the trigger, **in the same row write**: sets `skill_match_eligible=false`; if the job was `current`, sets `skill_provenance_state='stale'` and `skill_provenance_epoch = OLD+1` (R1+R2 composition). The name sorts before `trg_job_epoch_guard`, so the guard sees the already-bumped epoch and does not double-bump (X13: exactly +1; no spurious bump when closing an already-stale job).
2. **`skill_recompute_write` clamp** — eligibility is clamped to `p_eligible AND (is_canonical AND status='open')` inside the definer function, so a recompute against a closed job materializes the union with `eligible=false` instead of raising the CHECK (X11). Epoch CAS + active-pin behaviour unchanged.

E's persist code needs **no change**: it writes canonical transitions as today; the C-owned trigger fires inside E's statement. The hook is therefore in-transaction by construction — it cannot be deferred, reordered after the write, or skipped by a writer that forgets it.

## 3. Required in-transaction ordering and ownership

```
E persist transaction (E-owned writes, M17 lock order: job rows by id)
  ├─ occurrence lifecycle writes ──► C occurrence stale-mark triggers
  │                                  (AFTER, in-tx; stale-mark UPDATE is
  │                                   itself CHECK-safe: clears eligibility
  │                                   in the same UPDATE)
  └─ canonical writes (status / is_canonical; close, merge-loser,
     promotion, reopen, eviction, tombstone rejoin)
        └─► trg_a_job_canonical_seam (BEFORE, C-owned)
              clears eligibility + stale-marks + epoch+1 in the same
              row write, BEFORE the CHECK is evaluated
        └─► trg_job_epoch_guard (BEFORE, C-owned) validates epoch shape
  COMMIT ──► serving view excludes the job from this commit onward
```

Ownership split:

- **E owns:** canonical transition writes and persist-transaction composition (which jobs close/promote/merge, occurrence lifecycle, lock order by job id, transaction boundaries). E must not suppress triggers (`session_replication_role` is prohibited on persist paths) and must not write C's skill columns directly.
- **C owns:** the seam trigger, epoch guard, stale-mark machinery, recompute CAS write-back, and the serving predicate. C's hook runs inside E's statement — there is no C code in E's call path and no cross-transaction handoff.
- **Ordering freedom (measured, X14):** occurrence writes and canonical writes compose in **either order** within the persist transaction; every statement boundary is CHECK-safe because each C trigger clears eligibility within its own row write.

## 4. Post-delta verification (all measured, both engines)

| Case | Verdict |
|---|---|
| X5 bare E close | Passes; eligibility cleared + stale + epoch exactly +1 in the same write; excluded from serving at commit |
| X6 merge loser (`is_canonical→false`) | Cleared+stale+epoch+1. Promotion (`false→true`) does **not** auto-eligible — stays stale until recompute, then serves |
| X7 reopen (`closed→open`) | Does not auto-eligible; recompute restores serving |
| X8 bulk close (5 jobs, one statement) | All cleared+stale+epoch+1 atomically; none serving |
| X10 race A (close commits during recompute) | Epoch bump fences in-flight CAS (0 rows); no resurrection |
| X10 race B (recompute commits, then close) | Close clears; epoch = write+1 |
| X10 reader visibility | Uncommitted close invisible to readers; after commit no closed+eligible state is observable; snapshot boundary as recorded in §20 (serving reads must be short) |
| X11 recompute on closed job | Clamped `eligible=false`, union materialized, no exception; still excluded from serving |
| X12 interrupted (rolled-back) close | No partial stale/epoch state |
| X13 epoch exactness | Exactly +1 for current jobs (seam+guard, no double bump); no spurious bump for already-stale jobs |
| X14 mixed persist tx | Occurrence-write→close and close→occurrence-write both pass |

## 5. Negative control — deferred/async hook (X9)

With the hook deferred to post-commit/async (i.e. the pre-delta schema, where E would close now and C would clear later):

- The close statement itself violates the CHECK and the persist transaction **aborts** — the async hook is unreachable, because the state it was meant to repair can never commit.
- Consequence measured: persist is **blocked** (E cannot close the job at all) and the pre-close eligible state **keeps serving** — the failure mode is both an availability block on E's write path and stale serving, strictly worse than the in-tx hook.
- No committed closed+eligible state exists for any later repair pass (count = 0, enforced by the CHECK itself). **Conclusion: an async/post-commit DEP-E-I7 hook is not a viable design; the hook must be in-transaction at or before the canonical write.** This confirms E's §6 requirement and strengthens it with the X2 ordering refinement.

## 6. Gate 3c integration requirements (binding)

1. The reserved Gate 3a migration absorbs `seam_schema_delta.sql` (seam trigger + recompute clamp) alongside `duties_schema.sql`.
2. E persist paths run with triggers enabled; `session_replication_role` suppression on job/occurrence writes is prohibited (would re-open the seam and silently break R1/R2).
3. E writes canonical transitions in M17 lock order (job id order) — unchanged from the Gate 3c worker contract.
4. Integrated re-proof at Gate 3c/Step 6 on the real persist path (B staging + E promotion/eviction + C schema): X1–X14 shapes re-run against production persist code, incl. promotion/eviction/tombstone-rejoin/merge-split (DEP-E-I7 full surface). Spec-schema PASS here does not upgrade integrated status.
5. M24 mapping unchanged by this seam work (no 41-ID status movement claimed); joint M17 cases 9–10 remain integrated-verification scope.

## 7. Findings

- **F-SEAM-1 (closed by delta):** pre-delta `skill_recompute_write(eligible=true)` on a closed job raised the CHECK instead of failing closed cleanly. The clamp makes the definer path exception-free; the CHECK remains as defense in depth against non-definer writers.
- **F-SEAM-2 (wording, for register):** "eligibility clears in the same transaction" must read "in the same row write as the canonical transition, or an earlier statement of the same transaction" wherever the seam requirement is stated (X2a measured abort).
- No other seam defects found. The Gate 3a stale-mark design (R1/R2) composes with E's constraint **once the seam trigger is absorbed**; without it, E persist is blocked on any eligible-job canonical transition.
