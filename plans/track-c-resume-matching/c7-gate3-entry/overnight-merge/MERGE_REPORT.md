# Track C overnight merge report (2026-12-10)

Branch `track-c/c7-gate3-entry`, base `e19c4f9` (checkpoint §26).
Local commits only; **no push** (preservation rides the Gate 6 batch
under fresh-consent approval). Hosted production untouched
throughout (0021, extraction off); all verification on disposable
PG16.16/PG17.12 clusters (:55581/:55582) and offline.

Mandatory skills read before work: @ponytail, @karpathy-guidelines,
@supabase, @supabase_postgres_best_practices.

## 1. Merges (previous agent, verified intact at continuation)

| # | Merge commit | Merged | Content |
|---|---|---|---|
| 1/4 | `49b1e74` | `c789d92` (track-c/overnight-sec) | Workstream E security remediation: provisional 0035 epoch-suspect atomicity + definer union re-derivation (RM-C-SEC-01/15/16/17/18/23) |
| 2/4 | `24d97b3` | `8cb3e62` (track-c/overnight-3c) | Gate 3c ingestion integration (extraction hook, recompute worker, F-3B-6/7) |
| 3/4 | `a47e34d` | `b5ff516` (track-c/overnight-gate4) | Gate 4 matching API (activation disabled) + F-3B-7 `UUID.int` cursor reconciliation |
| 4/4 | `a1bd1e9` | `4cdaf6c` (track-c/overnight-final) | Workstream F DB-suite remediation + gate6-prep |

Gate 5 perf branch (`track-c/overnight-gate5perf` @ `2850957`) was
**not** merged; recorded as pending in checkpoint §29.

## 2. Conflicts and reconciliations

- **Cursor encoding (merge 3/4, `a47e34d`):** Gate 4's UUID-text
  cursor `job_id` (RM-C-G4-01) conflicted with the F-3B-7 pin
  (`job_id = UUID.int`). Resolution: F-3B-7 governs — service mints
  via `CursorPosition.from_job_uuid`, keyset binds the decoded uuid,
  UUID-text payloads rejected. RM-C-G4-01 superseded, not forked
  (checkpoint §28).
- **(b) SEC-11..14 xfails vs F-3B-8 (`856dccc`):** all four fixed
  and un-xfailed; no xfail remains anywhere in `tests/`.
  - SEC-11: canonical b64 re-encoding check in `_parse_structure`.
  - SEC-12: payload/mint ranges under the F-3B-7 pin (`job_id`
    abuse = −1, 2¹²⁸, UUID text; 0 and 2⁶³ are valid `UUID.int`).
  - SEC-13: closed by F-3B-8 (`45a4dca`) — unbounded previous-kid
    window unconstructible (test strengthened to assert
    `ValueError` at construction).
  - SEC-14: canonicalisation failures mapped to
    `CODE_SKILL_SET_CHANGED`; int32 range-check before packing;
    new regression test for non-canonicalizable filters.
  - Evidence: `test_sec_cursor.py` + `test_cursor_hardening.py`
    83 passed, 0 xfail.
- **(c) B contract pin (`c9779ee`, then `a2cabca`):** worker-contract
  pin moved V1 → V2 (B59 `88c38d7`, `30b7a817…`), then V2 → V3
  (B70 `dd1ce47`, `9688ee29…`) on B's V3 publication. Verified:
  V3 §2A byte-identical to V2 §2A (8,234 B, diff empty), as V2 §2
  was to V1 §2 — no sizing drift; §22 alignment carries. §2B/§4B
  B53 `R_part` partitioned reserve recorded flag-OFF, adoption
  PENDING Uzair — **C does not adopt**; C sizes with §2A only.
  V3 §8: B head `0035_reconcile_sweep` (C provisional 0035
  renumbers after it at central allocation); B61 sweep lock order
  added (C paths unchanged). B 42-row acceptance matrix aligned
  to C's Gate 5 plan (checkpoint §29 + register delta). Pin
  updates to the remotely verified SHA when B's batch lands.
- **(e) Checkpoint renumbering (`9b22107`):** drafts folded
  sequentially after §26 — §27 Gate 3c (draft §26), §28 Gate 4
  (draft §27), §29 Gate 5 pending, §30 sec-e + 0035 (draft §29),
  §31 F baseline + remediation (draft §30), §32 this merge.
  Token-level check (register IDs/numbers) confirmed no content
  loss vs drafts; drafts retained as authoring records with fold
  banners; cross-references updated (reports, READMEs, sec report
  SEC-11..14 dispositions).

## 3. Merge-induced defects found and fixed (never weakened)

- **RM-C-MERGE-01 (`63158bc`):** s11 retention tests vs 0035
  suspect triggers. 0035 suspect-marking fires during proof tests
  (skill retirement, M23 basis withdrawal), leaving unresolved
  suspects that block retention publishes (6 failures, reproduced
  isolated on a fresh 0035 DB). Production semantics correct;
  test state now resolves pre-existing suspects via M22 §4.2
  clearing (suspect → superseded; fresh publish if no current
  remains — never un-mark to serving). Assertions unchanged.
  s11_m24: 15/15 both engines (segment A).
- **RM-C-MERGE-02 (`46f0689`):** worker/definer derivation
  alignment. The Gate 3c worker (0034-era) diverged from the 0035
  SEC-18 derivation:
  - Worker recompute eligibility now mirrors
    `skill_derive_eligible_union` exactly: two-key approval fold
    (`approval_fold.eligible_sources`) + M23 basis over
    cluster-member sources (member `source_ids` fix),
    `apply_urls` non-empty, hash pin.
  - 0035 derivation defects: hash pin compared the 16-byte skill
    hash to the job's 32-byte sha256 (never equal on real paths;
    the sec battery's 16-byte synthetic job hashes masked it) →
    16-byte prefix pin; derivation now spans cluster members
    (RM-C-3C-05) with per-occurrence predicates unchanged.
  - Greenhouse persist hashed raw HTML for `job.description_hash`
    (generic path hashes normalized text) → aligned to normalized
    text so the pin is satisfiable on the GH path.
  - Regression: `test_derivation_hash_pin_is_16_byte_prefix`
    (32-byte job hash, prefix match/mismatch, cluster-member
    contribution). Gate 3c harness seeds two-key approvals.
- **RM-C-MERGE-03 (`6b9670d`):** M24 matrix harness vs 0035
  suspect triggers (same class as -01): M22 §4.2 resolution inside
  `publish_epoch` and around oracle restricted-corpus phases;
  suspect-state behaviour remains proven by KS/C8. Assertions
  unchanged.
- **Mypy-strict defects (`e666283`):** `worker.py` `Result.rowcount`
  ×2 (typed `CursorResult` cast) + `cluster_id` None-guard.
  Typing-only; runtime re-proven by the Gate 3c harness.
- Harness defects (previous agent's unfinished runners): cluster-
  global role creation made idempotent; partial results persisted
  on failure; `assemble35` chain-validation order; `rr.SCRATCH`
  distinct from `rc.SCRATCH`.

## 4. Merged-tree verification (exact counts)

Environment labels: disposable local PG16.16/PG17.12, assembled
integrated chain incl. provisional 0035 (0035 upgrade → downgrade
0034 → re-upgrade lifecycle asserted per migrated DB); hosted not
measured. Cell contended by sibling tracks during several runs
(load 4–12); timing failures are labelled, bounds never loosened.

| Suite | PG16 | PG17 | Baseline | Delta explanation |
|---|---|---|---|---|
| Offline canonical `-m "not db"` | 1,894 passed / 0 failed / 1 skipped / 303 deselected | — | 1,709/1/1/265 @ `69585f4` | +185 passed, +38 deselected: merged branches' tests (Gate 4 offline, sec battery, Gate 3c, SEC un-xfails, new sec regression test). Baseline's 1 load-timing failure passed. First run without proxy-env sanitization failed 36 connector tests (cell `NO_PROXY` bracketed `[::1]` rejected by httpx) — environmental, not merge-induced; canonical run uses sanitized proxy env as the DB harness does. |
| DB segment A (canonical `-m db` minus Gate 4/sec harness files) | 265 passed / 0 failed | 265 passed / 0 failed | 264/1 each @ 0034 | +1 passed: new sec regression test is segment C; segment A delta = merged branches' db tests net of harness exclusions. Earlier runs: 264/1 both engines, the 1 = `test_1500_posting_parse_and_ingest_bounds` wall-clock (66.0 s/60.6 s vs 60 s bound under contention) — passed isolated and in the final runs; load-timing class, bound unchanged. |
| DB segment B (Gate 4: `test_match_api_db` + `test_quota_pg`) | 17 passed | 17 passed | Gate 4 branch 15/15 | 15 Gate 4 + 2 quota PG tests. |
| DB segment C (sec PG battery `test_sec_pg`) | 21 passed | 21 passed | 20/20 post-0035 | +1: `test_derivation_hash_pin_is_16_byte_prefix` (RM-C-MERGE-02). |
| Gate 3c harness (`run_gate3c.py`, 40 checks) | 40/40 | 40/40 | 40/40 branch-local @ 0034 | Re-proven on merged 0035 tree after RM-C-MERGE-02. |
| Gate 3b full M24 matrix (121 checks) | 121 passed / 0 failed | 121 passed / 0 failed | 121/121 @ 0034 | Re-proven on merged 0035 tree after RM-C-MERGE-03; M24 mapping unchanged (PASS 39 / PARTIAL 2 / NOT-RUN 0). |
| Ruff (`src/jobindex/skills`, `src/jobindex/api`) | clean | — | clean | — |
| Mypy strict (`skills` + `api`, 41 files) | clean | — | clean | After `e666283` + RM-C-MERGE-02. |
| SEC cursor tests (`test_sec_cursor` + `test_cursor_hardening`) | 83 passed, 0 xfail | — | 14 xfailed (SEC-11..14) | All un-xfailed, §2(b). |

Evidence files: `merged_db_results_pg{16,17}.json` (this
directory), `gate3c/results_pg{16,17}.json`,
`m24-3b-full/results_pg{16,17}.json`, harness copies
`gate3c_results_pg{16,17}.json` / `matrix_results_pg{16,17}.json`.

## 5. Remaining xfails and open items

- **Remaining xfails: none.** No `xfail` marker remains in
  `tests/` (SEC-11..14 all fixed; §2(b)).
- Gate 5: pending branch, not merged (§29) — PG17 run, remaining
  corpora, security_barrier/GIN disposition, X3/X4 remainders,
  C7 at 125K, realized-density authority, integrated re-proof;
  B53 `R_part` adoption pending Uzair (C does not adopt).
- 0035 landing: central number allocation (renumbers after B
  `0035_reconcile_sweep`) + renumber re-run; B V3 pin → remotely
  verified SHA when B's batch lands; remote B tree not yet
  runnable (stale 0033/0034 deletions blocked).
- Activation-phase BLOCKED_APPROVAL items stand (checkpoint §30):
  kill-switch live re-proof, production-secret vector re-runs,
  salt rotation drill, epoch-manager resolution automation proof
  (harness resolutions above are manual M22 §4.2 clearing, not
  the automation proof), Gate 4 worker proof, integrated
  definer re-verification after 0035 lands.
- Dictionary DO NOT ACTIVATE; Gate 4 activation disabled; quota
  numerics `not_frozen`; V6 hosted benchmark remains the
  production gate. Integration accepted: no. Production ready: no.

## 6. Commit list (this continuation)

`856dccc` (b) SEC-11..14 · `c9779ee` (c) pin V2 · `9b22107` (e)
checkpoint 27–31 · `e666283` mypy fixes · `63158bc` RM-C-MERGE-01
· `a2cabca` (c2) pin V3 · `46f0689` RM-C-MERGE-02 · `6b9670d`
RM-C-MERGE-03 · `682eb3c` + `ff5e8bf` sec-test follow-ups · §32 +
this report (final commit). No push.
