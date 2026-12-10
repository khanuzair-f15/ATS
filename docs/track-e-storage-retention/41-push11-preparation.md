# 41 — Push #11 preparation (§§55–56 preservation)

Prepared 2026-12-10 (Uzair directive: issue push #11 after push #10
landed and its remote SHA verified). Push #10 landed
`468a2ecb10a78db7031e1fb6ffe2bd26bc602f6c` (verify_tree 19/19);
this package is prepared against that base. Preservation snapshot
only — not integration, CI, or hosted anything. G5 partial,
E-R06 armed.

## 1. Scope

Range `f14dd74..HEAD` (frozen local HEAD `95354f3` at prep start;
this file's commit extends it):

- `26cdd06` — `refresh_lone_footprint` implementation (B55
  cadence resolution) + 4 new DB regression tests in
  `tests/db/test_lone_board_admission_db.py` (verified PG16+PG17
  8/8, file 38).
- `eea0ec3` — checkpoint §55 records (D-E-33), prefix-index term
  recompute 54,574 (file 36 §3.3), docs sync + MANIFEST 47.
- `95354f3` — checkpoint §56 (D-E-34): G5 Gate-3a storage
  consumption, capacity 54,741 central planning estimate
  (54,547 charge-basis), charge 189 B/job retained, docs sync
  + MANIFEST 48.

**§57 excluded (rides push #12):** at prep time the §57
integration-safeguards work existed only as uncommitted working-
tree changes (`src/jobindex/db/retention.py`,
`tests/test_admission_units.py`, untracked
`tests/db/test_storage_safeguards_db.py`) — no §57 commit, no
file 40. Uncommitted/unverified work is never mixed into a
verified batch; §57 + file 40 + the change-event policy review
ride push #12 once committed and verified.

## 2. Inventory (pass)

`git diff --name-only f14dd74..95354f3` = **11 paths**:

| Class | Paths |
|---|---|
| Implementation (2) | `src/jobindex/db/retention.py` (refresh_lone_footprint), `src/jobindex/db/README.md` (B55 contract) |
| Tests (1) | `tests/db/test_lone_board_admission_db.py` (+224 lines, 4 refresh tests) |
| Checkpoint (1) | `IMPLEMENTATION_CHECKPOINT.md` (§§55–56) |
| Documentation (7) | `docs/track-e-storage-retention/06-decision-register.md` (D-E-33/34), `12-resume-handoff.md` (§§55–56 addendum), `36-change-event-maintenance.md` (§3.3/§3.4), `38-refresh-lone-footprint.md` (new), `39-gate3a-storage-consumption.md` (new), `MANIFEST.txt`, `README.md` |

Prep commit adds: this file (41) into
`docs/track-e-storage-retention/`, README §§40–56 + file-41 row,
MANIFEST regenerated (49 entries, verified vs HEAD blobs).

Docs-sync verdict: **pass** — workspace copies of 06/12/25/36/
38/39 byte-identical to repo copies at `95354f3` (cmp clean);
25 unchanged in range (already synced at push #10).

## 3. Reproducible measurement evidence

- File 38 (refresh): evidence is the 4 named DB tests in
  `tests/db/test_lone_board_admission_db.py` (in this package) —
  reproducible on disposable PG16/PG17 @ explicit 0026; no
  separate evidence directory exists or is needed.
- File 39 (Gate-3a consumption): arithmetic consumption of C's
  migrated-schema set; C's measurement evidence
  (`run_storage.py`, `STORAGE_REMEASURE.md` @ `69585f4`) lives
  on Track C's branch and rides C's preservation batches —
  recorded here as the evidence path, not duplicated.
- Capacity arithmetic: file 36 §3.3/§3.4 + file 39 §2 (controls
  reproduced exactly: 54,574 / 59,454 / 55,224).

## 4. Checks

- **Base (pass):** `call-read-tool list_commits` on
  `ji-2026-12-08-02-storage-retention-e1` → HEAD
  `468a2ecb10a78db7031e1fb6ffe2bd26bc602f6c`, parent
  `c3da2222…` — no sibling landing since push #10.
- **Pending cards (pass):** `permissions.list_pending` empty;
  `PENDING_APPROVAL_REGISTER.md` last E entry = push #10
  ALLOWED/landed; no push #11 card exists.
- **MANIFEST (pass):** regenerated 49 entries; every entry
  verified equal to the HEAD git blob.
- **Secret scan (pass):** added-lines credential-pattern scan
  over `f14dd74..HEAD` — zero hits.
- **Push set (pass):** **12 paths** (the 11 of §2 + this file);
  every path differs from the remote base content by
  construction (remote base = push #10 snapshot of `f14dd74`);
  blob list in `PUSH11_MANIFEST.txt` (SHA-256 in its sidecar).

## 5. Execution sequence on approval

1. Re-verify remote HEAD via `call-read-tool list_commits`
   (expect `468a2ecb…`); reconcile any sibling landing.
2. Stage the manifest paths from the frozen prep HEAD
   (`git show <rev>:<path>`), explicit paths only.
3. One `push-files` card (raw bytes) to
   `ji-2026-12-08-02-storage-retention-e1`.
4. `verify_tree.py --ref <landed> --manifest PUSH11_MANIFEST.txt`
   — 100% match is a hard stop.
5. Read back ancestry (direct successor of `468a2ecb…`), main
   `58ba693e…` + final-backend-integration `e17b5633…`
   unchanged, zero Vercel deployments; record in
   PENDING_APPROVAL_REGISTER.

## 6. Approval-ready summary

Push #11: §§55–56 preservation (refresh_lone_footprint +
4 tests, Gate-3a consumption, D-E-33/34, reports 38/39/41,
capacity 54,741 planning estimate), base `468a2ecb…`, manifest
`PUSH11_MANIFEST.txt` (SHA-256 in the sidecar). Collection 401
milestone reference. G5 partial, E-R06 armed. §57 rides #12.

## 7. Addendum — §57 included; manifest regenerated

**Supersession (visible):** §1 "**§57 excluded (rides push
#12)**" and §6 "§57 rides #12" are superseded. At §1 prep time
§57 existed only as uncommitted working-tree changes; it is
now committed and verified, so the exclusion rationale no
longer holds and §57 joins this batch. The 12-entry
`PUSH11_MANIFEST.txt` (SHA-256 `cde4e3ca…`) is superseded by
the regenerated 16-entry manifest below.

§57 commits (over `d94a1e8`):

- `31db379` — integration safeguards implementation: separate
  full-reconcile clock (3600 s bound, refresh-proof),
  epoch-reset conservation, combined-operations ledger
  (prefix-index backfill / REINDEX maintenance reservations);
  tests PG16+PG17 22/22, collection 405.
- `1705530` — §57 records: D-E-35 (§§55–56 acceptance, drift
  interpretation accepted, change-event policy review
  executed), file 40, E-R10 S1–S3 checks, docs sync +
  MANIFEST 50.

### Inventory (pass)

`git diff --name-only f14dd74..HEAD` = **16 paths**:

| Class | Paths |
|---|---|
| Implementation (2) | `src/jobindex/db/retention.py` (refresh + §57 safeguards), `src/jobindex/db/README.md` (B55 + safeguards contract) |
| Tests (3) | `tests/db/test_lone_board_admission_db.py` (4 refresh tests), `tests/db/test_storage_safeguards_db.py` (new, §57), `tests/test_admission_units.py` (§57 units) |
| Checkpoint (1) | `IMPLEMENTATION_CHECKPOINT.md` (§§55–57) |
| Documentation (10) | `06-decision-register.md` (D-E-33/34/35), `12-resume-handoff.md`, `25-phase5-preparation.md` (E-R10 S1–S3), `36-change-event-maintenance.md` (§3.3/§3.4), `38-refresh-lone-footprint.md`, `39-gate3a-storage-consumption.md`, `40-safeguards-policy-review.md` (new), `41-push11-preparation.md` (this file), `MANIFEST.txt`, `README.md` |

### Checks (pass)

- **Push set (pass):** **16 paths**; every path's HEAD blob
  differs from the remote base tree at `468a2ecb…` (468-file
  cached tree comparison; 5 paths absent remotely: docs
  38/39/40/41 + `tests/db/test_storage_safeguards_db.py`).
  No no-op paths.
- **MANIFEST (pass):** 50/50 entries verified equal to HEAD
  git blobs (re-verified after this addendum).
- **Docs sync (pass):** workspace copies of 06/12/25/36/38/
  39/40/41 byte-identical to repo copies (cmp clean).
- **Base (pass):** re-verified fresh via `call-read-tool
  list_commits` on `ji-2026-12-08-02-storage-retention-e1` →
  HEAD `468a2ecb10a78db7031e1fb6ffe2bd26bc602f6c`, parent
  `c3da2222…` — no sibling landing since push #10.
- **Pending cards (pass):** `permissions.list_pending` empty;
  `PENDING_APPROVAL_REGISTER.md` last E entry = push #10
  ALLOWED/landed `468a2ecb…`; no push #11 card exists.
- **Secret scan (pass):** added-lines credential-pattern scan
  over `f14dd74..HEAD` — hits are prose ("secret scan",
  "atomic token") and synthetic `claim_token` test fixtures
  only; no credential values.
- **Manifest (regenerated):** `PUSH11_MANIFEST.txt` now lists
  the 16 push-set blobs; SHA-256 in its sidecar and in the
  approval report (not embedded here, to avoid a circular
  hash). Supersedes `cde4e3ca…`.

### Approval-ready summary (supersedes §6)

Push #11: §§55–57 preservation (refresh_lone_footprint + 4
tests, Gate-3a consumption, §57 safeguards + change-event
policy review, D-E-33/34/35, reports 38/39/40/41, capacity
54,741 central planning estimate / 54,547 charge-basis),
base `468a2ecb…`, 16 files, manifest `PUSH11_MANIFEST.txt`
(SHA-256 in the sidecar). Collection 405 milestone
reference. G5 partial, E-R06 armed. Execution sequence: §5,
with verify_tree hard stop at 16/16.
