# M24 S11 extension proofs — report (workstream C, C2 follow-up)

**Authorization:** Uzair 2026-12-09 (S11 disposable implementation;
Decision 2: weights retention = exactly 2 epochs). **Scope:**
disposable only — local commits, no push, no hosted contact.
**Integrated against:** A `811a4d9` (design + `src/jobindex/skills/artifacts/`),
A2 `2a914fb` (two-epoch retention, design §11), and A4 `fe7dd6a`
(STOP-1/2/3 rulings + F-S11-2/3 closure). C2 integrates the A4
closures into this harness: `PgPointerStore` pointer reads carry the
PG-pinned counts/gates and implement `version_pointer`/`epoch_records`;
proof 1b asserts refusal (not the F-S11-2 finding); proof 6 folds by
`recorded_seq` on both approval keys; STOP-1/2/3 re-verified by two
added proofs. Schema under test: A's `s11/design/s11_schema.sql` at
A4. Baseline: gate3a-s1 `m24_subset.sql` + C5 41-ID plan
(`gate3-prep/M24_TEST_PLAN.md`).

**Environments (measured):** disposable loopback clusters
PostgreSQL 16.16 and 17.12, fresh `initdb` per run
(`run_proofs.py`). Hosted: **not measured**. v2 fixture is the
determinism candidate `f491ecea…`, rebuilt byte-identical in an
isolated tree, **UNAPPROVED — test fixture only**; synthetic reviewed
dictionaries v11/v12 drive flip mechanics (real v1/v2 remain
DO NOT ACTIVATE).

## Verdicts (all measured, both engines)

| Proof | PG16.16 | PG17.12 | Evidence |
|---|---|---|---|
| Baseline M24 subset regression (gate3a-s1) | 22/22 PASS | 22/22 PASS | `results_pg*.json` summary line, 0 FAIL rows |
| Offline loader proofs (8 tests) | 8/8 PASS | 8/8 PASS | same run, engine-independent |
| 1. Version skew | PASS | PASS | staged-v12 instance refuses pre-flip; stale v11 instance refuses post-flip; pinned op completes on pinned snapshot (A §4.3); real v2 honest staging guard-blocked, no row written |
| 1b. Dishonest pinned counts refused (F-S11-2 closed) | PASS | PASS | forced-zero `pending_alias_count` on real v2: pin mismatch names the pin, `stage_and_activate` flip refused (pointer stays v11); raw flip lands (PG guard trusts pins) but `load_dictionary` and `ArtifactGate.ensure_current` refuse with `pending_alias_count` mismatch; `skill_count` +1 drift on zero-gate v13 refused pre-flip by flip verification, honest pins then flip + serve |
| STOP-2. Publish blocked with 2 suspects | PASS | PASS | current + predecessor suspect: `stage_and_publish_epoch` raises `PublishBlocked` naming both suspects, staged epoch stays `building`, nothing flips; raw `flip_epoch` refused by PG publish-guard trigger; clearing one suspect (M22 §4.2) publishes the same staged epoch, was-current suspect holds predecessor slot, cleared epoch drops, cursor under suspect → `MATCH_CURSOR_EPOCH_UNSAFE` |
| STOP-1/3. Fresh servability + dict-retention | PASS | PASS | suspect marking stops serving on the very next read (PG function + Python classifier agree, no TTL window); unsafe likewise; retiring the dictionary flips its retained epoch `superseded_safe` → `retired` in `skill_epoch_cursor_state` and `classify_epoch_state(dict_retained=False)`; cursor → `MATCH_CURSOR_EPOCH_RETIRED`; suspect outranks dict-retired in both classifiers (check-order parity) |
| 2. Rollback mid-flight | PASS | PASS | pinned op completes while epoch servable; new ops serve rolled-back version; historical epoch servable; after drop, completion fails closed |
| 3. Corrupt/missing/incompatible artefact | PASS | PASS | SHA mismatch, truncation, format+1, missing files all fail closed (A exception types); PG snapshot + search/FTS probes byte-identical before/after; no partial serving |
| 4. Epoch servability with weights artefact | PASS | PASS | retained historical epoch serves exact PG-pinned weights; deleted artefact → fail-closed (503 semantics simulated at API layer); corrupt artefact → rejected; no new epoch/rows (never recomputed from current df) |
| 5. Provenance / M23 | PASS | PASS | artefact payload key allowlist = dictionary data only; restricted-source extraction leaves artefact hashes unchanged; two-key gate denies without rows / single-key / restricted basis; withdrawal → `permission_blocked` + purge (state machine); PG evidence inserts leave artefact bytes unchanged |
| 6. F-C7-1 recorded_seq fold (F-S11-3 closed) | PASS | PASS | both folds deterministic under tied stamps + adversarial UUIDs (retired `(decided_at, recorded_at, id)` ordering still demonstrated folding to `approve`); `publication_approval_record.recorded_seq` identity + fold index present, `recorded_seq` fold → `revoke`; append-only guard rejects UPDATE/DELETE on publication records |
| Retention (a) cursor window | PASS | PASS | real `validate_cursor`: cursor under E valid in 2-epoch window, scores = E's weights; E+2 publish drops E same-tx; cursor then fails `MATCH_CURSOR_EPOCH_RETIRED`, never re-scored (E+2 scores proven different); 24 h superseded-safe expiry probed via PG function time-travel |
| Retention (b) rollback window | PASS | PASS | rollback to retained predecessor works; rollback to dropped epoch raises `TransitionError`, pointer unchanged; raw flip also rejected by PG guard |
| Retention (c) reproducibility | PASS | PASS | retained epochs recompute exactly: `df_vector_hash` matches PG pin; rebuilt artefact canonical bytes + SHA equal PG-pinned SHA |
| Retention (d) stale-cache resurrection | PASS | PASS | instance holding dropped artefact bytes (cache and restored bundle file) refused by currency check and by A2 loader (`pointer.dropped`) |
| Retention (e) 5-epoch classification | PASS | PASS | epochs 1–3 of 5 dropped (state `retired`, Python classifier ≡ PG function), 4–5 retained; dropped bytes present yet unservable; `dropped_at` set-once (clearing rejected); audit pins survive drop |
| Retention (f) suspect predecessor slot | PASS | PASS | suspect epoch holds predecessor slot across a publish (retained, not dropped); cursor under it → `MATCH_CURSOR_EPOCH_UNSAFE`; serving refused while suspect; unsafe resolution drops artefact immediately |

## Findings (stop-and-report)

- **F-S11-1 — CLOSED by A.** The C5 version-guard transition table
  lacked the `superseded → active` rollback edge; A's spec schema
  includes it (guard applies identically on re-activation). No action.
- **F-S11-2 — CLOSED by A4, re-verified by C2 (proof 1b).** A4
  carries PG-pinned counts/gates in pointer reads and compares them
  against recomputation at load/gate/flip verification. C2 integrated
  the pins into `PgPointerStore` (`current_version` SELECT +
  `version_pointer`). Measured at C2: staging the real v2 candidate
  with `pending_alias_count` forced to 0 is refused at flip
  verification, and after a raw flip (PG guard trusts pins) both
  `load_dictionary` and `ArtifactGate.ensure_current` refuse —
  design §8.1(a) ("a dishonest staging write produces a version no
  honest instance will serve") is now enforced. `skill_count` drift
  ±1 is likewise refused pre-flip. Staging is no longer a trusted
  operator action for counts/gates.
- **F-S11-3 — CLOSED by A4 (spec), re-verified by C2 (proof 6).**
  A's A4 spec schema adds `recorded_seq` identity, the
  `(platform_key, tenant_key, source_key, recorded_seq DESC)` fold
  index, and the append-only guard to
  `publication_approval_record`; both two-key folds now order by
  `recorded_seq` and fold tied-stamp approve(high UUID)+revoke(low
  UUID) deterministically to `revoke`. Migration-scope note stands:
  the production 0022 table is unchanged by the spec; the reserved
  migration must add/backfill `recorded_seq` and switch the
  production publication fold (no migration authored here).
- **F-S11-4 — CLOSED by A2.** Rollback to a dropped epoch previously
  landed an unservable current epoch; A2's `epoch_dropped` gate +
  PG guard (`dropped_at` set-once, dropped-not-current CHECK,
  retention trigger) reject it at both layers. Asserted in
  retention (b).

## M22 / cursor / rollback compatibility

No incompatibility found between the 2-epoch retention window and
M22: cursor servability is decided by A's PG
`skill_epoch_cursor_state` (dropped/retired/expired → `retired`),
which the real `validate_cursor` turns into
`MATCH_CURSOR_EPOCH_RETIRED` (restart, never re-score). Rollback
within the window is a pointer flip to the retained predecessor;
beyond the window it fails closed and recovery is publishing a fresh
epoch (A2 semantics). Suspect epochs hold the predecessor slot until
M22 resolution; unsafe epochs drop immediately. One operational
consequence to note: a superseded-safe epoch serves cursors for at
most 24 h after supersession (freeze age cap), so the effective
cursor window can be shorter than the retention window — by design,
and probed above.

## STOP-1/2/3 resolutions re-verified (A4 rulings, C2)

- **STOP-1 (fresh-read servability):** suspect/unsafe markings stop
  serving from their commit — the next `epoch_state`/classify/serve
  read reflects them with no TTL window (stop1_stop3 proof). Pointer
  TTL scope is dictionary-version propagation for staging only,
  never servability.
- **STOP-2 (publish blocked with unresolved suspects):** with two
  unresolved suspects, publish is refused pre-flip by
  `PublishBlocked` and, bypassing Python, by the PG publish-guard
  trigger; resolving one suspect publishes the same staged epoch
  (stop2 proof). Single-suspect slot-holder semantics unchanged
  (retention f).
- **STOP-3 (dict-retention in cursor state):** retiring a dictionary
  retires its epochs in `skill_epoch_cursor_state`; Python
  `classify_epoch_state` parity holds incl. check order (suspect/
  unsafe outrank dict-retired), and cursors fail
  `MATCH_CURSOR_EPOCH_RETIRED` (stop1_stop3 proof).

## Not-run items (with reasons)

- **41-ID matrix items requiring the authored migration / recompute
  worker / B fencing / F integration** (S1/S6, P1/P2/P5/P8 races,
  P11/X4, E3–E5/E7/E8 differentials at scale, C1–C5/C7/C8, X3):
  not run — same exclusions as the gate3a-s1 baseline; they need
  components outside this workstream's disposable scope. The S11
  proofs cover the artefact-residency extensions of S3/S4/S5, P3,
  P10/P12 shapes, E1/E2/E6, C6, X1/X2, R1/R3 via the baseline subset
  plus proofs 1–6 above.
- **Hosted behaviour:** not measured (no hosted access authorized).
- **TTL pointer-cache window** (design §4.1, STOP-1 scope): not
  measured as an operational parameter — proofs read pointers and
  servability fresh per operation; per STOP-1 a TTL may cover only
  dictionary-version propagation for staging, never servability, so
  no servability window exists to measure.
- **Concurrent multi-instance flip races:** not run — single-instance
  pinning/flip interleavings are proven; true concurrent writers
  need the ingestion integration (Gate 3c).

## Reproduction

```
~/workspace/jobindex-q22/venv/bin/python stage_fixtures.py
~/workspace/jobindex-q22/venv/bin/python run_proofs.py
```

Scratch: `~/workspace/jobindex-q22/s11m24-scratch/` (clusters,
fixtures, junit). Results: `results_pg16.json`, `results_pg17.json`.
