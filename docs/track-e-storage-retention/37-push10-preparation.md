# 37 — Push #10 Preparation: §§51–54 Consolidated Preservation Batch (2026-12-09)

Authority: Uzair Decision 6, 2026-12-09 22:07 IST (prepare the next
consolidated preservation batch; preserve independently verified
milestones without waiting for full G5 closure). **This file prepares
push #10; it does not push.** Execution requires Uzair's approval of
the package below (one fresh-consent push-files card per
JI-PROMPT-2026-12-09-01), then `verify_tree.py` 100% blob
verification. No hosted mutation, extraction activation, deployment,
merge, PR, or frontend work is authorized by this package.

## 1. Verdicts

| Question | Verdict |
|---|---|
| Register numbering collision (§54 cited D-E-30; register D-E-30 = E-R08) | **pass** — renumbered to D-E-32 (§2) |
| Push #10 inventory complete vs local range | **pass** — 20 paths inventoried; 19 differ from remote base, 1 already identical (§3) |
| Remote base `c3da2222…` current | **pass** — re-verified via `call-read-tool list_commits` (§4) |
| No duplicate/pending approval card for this scope | **pass** — `permissions.list_pending` empty; register checked (§4) |
| Secret scan on push set | **pass** — added-lines scan clean; whole-file hits are env-var names/prose only (§4) |
| Push executed | **not measured** — prepared only; approval pending |
| G5 freeze / integration / production readiness | **partial / not claimed** — G5 partial, E-R06 armed (§6) |

## 2. Register renumber: D-E-30 → D-E-32 (audit trail)

Collision: checkpoint §54 (commit `2b0d535`, Decisions 3+4) cited
**D-E-30** for the m_event/maintenance capacity correction, but
register D-E-30 is the E-R08 Option (a) entry (§53, commit
`0a0a743`); D-E-31 is VA/E-R01 (§52). Fix executed in commit
`07cd789`:

- Register `06-decision-register.md`: new **D-E-32** row carries the
  §54 capacity correction in full (363.2 B/event; m_event central
  2,143 B/job; capacity 60,631 central / **55,655** planning posture;
  maintenance trigger 348 MiB; policy decision pending). D-E-30
  (E-R08) and D-E-31 (VA/E-R01) unchanged in substance; D-E-31's
  "coordinator renumber owed" note replaced with the renumber record.
- `IMPLEMENTATION_CHECKPOINT.md`: §54 citation now D-E-32 with the
  original `2b0d535` D-E-30 citation preserved in-line; §52's
  renumber-owed note resolved the same way. Commit `2b0d535`'s
  message itself still says D-E-30 — history is not rewritten; this
  section is the supersession record.
- File `36-change-event-maintenance.md`: header now cites D-E-32
  with the renumber note.
- What stays valid: every §54 number and verdict; only the register
  ID changed. Files 35/README citations of D-E-30 (E-R08) were
  correct and are untouched.

## 3. Inventory — local range `0f30d51..HEAD` (20 paths)

Range commits (oldest→newest): `b1fc261` (§51 E-R09), `4fa63f9`
(VA re-base 189 B/job), `9b0150d` (E-R01 correction #2), `270729c`
(§53 E-R08 implementation), `0a0a743` (§53 docs), `2b0d535` (§54
m_event/maintenance), `92d48ed` (§52 VA/E-R01), `07cd789` (D-E-32
renumber + docs sync), plus the file-37/MANIFEST commit carrying
this file. Diff vs `0f30d51`: 20 files (19 at `07cd789` + this
file). Blob comparison is against the remote base tree
`c3da2222…` (cached tree `trees/c3da2222….json`, 462 files).

### 3.1 Implementation (5 paths — verified milestones, not WIP)

| Path | Blob (HEAD) | vs remote base | Evidence |
|---|---|---|---|
| `src/jobindex/db/retention.py` | `5aabf95c…` | differs | VA re-base (`4fa63f9`, units 16/16), E-R01 correction #2 (`9b0150d`), E-R08 lone-board functions (`270729c`; units 21/21, DB 4/4 PG16+PG17) |
| `tests/db/test_lone_board_admission_db.py` | `abc4837c…` | new | E-R08 matrix 25k–100k × resident sizes, both engines (file 35) |
| `tests/db/test_storage_admission_db.py` | `466fbf46…` | differs | E-R01 re-proof expectations (file 34) |
| `tests/test_admission_units.py` | `9db6bf21…` | differs | 189 B/job re-base + lone-board units (files 34/35) |
| `src/jobindex/db/README.md` | `92de7141…` | differs | E-R08 contract for B (`storage_footprint_snapshot`, lock order 1→4) |

### 3.2 Checkpoint + permanent register (2 paths)

| Path | Blob (HEAD) | vs remote base | Evidence |
|---|---|---|---|
| `IMPLEMENTATION_CHECKPOINT.md` | `a192184b…` | differs | §§51–54 + D-E-32 renumber notes |
| `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` | `900b75a9…` | differs | E-R08/E-R09/E-R10 register entries (§§51–54) |

### 3.3 Documentation (13 paths)

| Path | Blob (HEAD) | vs remote base | Evidence |
|---|---|---|---|
| `docs/track-e-storage-retention/06-decision-register.md` | `58cccd10…` | differs | D-E-29…D-E-32 |
| `docs/track-e-storage-retention/12-resume-handoff.md` | `ddf8f1dd…` | differs | §§49–54 addendum (push #10 prep) |
| `docs/track-e-storage-retention/25-phase5-preparation.md` | `1d933398…` | differs | §0 ground truth refreshed; E-R10 spec §6.5 |
| `docs/track-e-storage-retention/30-g5-s11-consumption.md` | `174035f7…` | differs | §7 B30 + §8 S11 addenda |
| `docs/track-e-storage-retention/31-va-approval-record.md` | `80cdd823…` | **identical** — already on remote from push #9; restored locally in `07cd789`; excluded from the push set as a no-op (blob equality verified) | D-E-27 |
| `docs/track-e-storage-retention/32-g5-b37-consumption.md` | `dfbaee54…` | differs | B37 consumption (D-E-28) |
| `docs/track-e-storage-retention/33-er08-er09-er10.md` | `e2f950e3…` | new | E-R09 reconciliation (D-E-29) |
| `docs/track-e-storage-retention/34-va-final-consumption-er01.md` | `5647fc56…` | new | VA + E-R01 re-proof (D-E-31) |
| `docs/track-e-storage-retention/35-er08-storage-aware-lone-cap.md` | `eca634aa…` | new | E-R08 Option (a) E side (D-E-30) |
| `docs/track-e-storage-retention/36-change-event-maintenance.md` | `4a768a6b…` | new | m_event + maintenance (D-E-32) |
| `docs/track-e-storage-retention/37-push10-preparation.md` | see external manifest | new | this file |
| `docs/track-e-storage-retention/MANIFEST.txt` | see external manifest | differs | regenerated (all docs-dir files except itself; 31/36/37 now included) |
| `docs/track-e-storage-retention/README.md` | `24467ee9…` | differs | index §§40–54, D-E-01…32, files 36/37 |

Inventory completeness check: `git diff --name-only 0f30d51..HEAD`
= the 20 paths above (pass). Nothing in the range is excluded
except the verified no-op `31-…` (already byte-identical on the
remote). No unverified/WIP content is mixed in: implementation
paths are the verified §52/§53 milestones (units + DB suites on
both engines, files 34/35); documentation paths are their records.

Docs-sync state: workspace copies of 06/12/25/36 were re-synced
byte-identical from the repo after the renumber edits; 33/34/35
were already byte-identical; 31 restored from the workspace copy
(blob `80cdd823…` = push #9 remote blob, verified).

## 4. Base, approval-card, and secret-scan checks

- **Base (pass):** `github call-read-tool list_commits` on
  `ji-2026-12-08-02-storage-retention-e1` (2026-12-09 late IST):
  HEAD `c3da222261268dffe3cf682f9a9da2dfd05520ef` (push #9), parent
  `366dcee4…` (push #8), then `187e911e…` (push #7). No sibling
  landing since push #9; no base reconciliation owed.
- **Approval cards (pass):** `permissions.list_pending` returned
  zero pending approvals at preparation. `PENDING_APPROVAL_REGISTER.md`
  checked: last E entry is push #9 ALLOWED/landed `c3da2222…`; no
  E push #10 card exists. One card will be issued on Uzair's
  approval and recorded in the register with this manifest.
- **Secret scan (pass):** added-lines scan over
  `git diff 0f30d51..HEAD` for credential-value patterns
  (password/secret/api-key assignments, private-key blocks,
  token formats, credentialed DSNs, bearer tokens): **zero hits**.
  Whole-file keyword hits are env-var names (`JOBINDEX_CRON_SECRET`
  etc.) and prose about secret handling — no values; most already
  exist on the remote base.
- **Remote tree cache:** `trees/c3da2222….json` present (462 files);
  post-push verification will walk the new commit fresh via
  `verify_tree.py` (100% manifest comparison, hard stop).

## 5. Push manifest (approval-ready)

External manifest file (workspace, following the PUSH9 precedent):
`PUSH10_MANIFEST.txt` in
`~/workspace/goals/jobindex-q22-q23-cloud-experiments/files/track-e-consolidation-2026-12-08/`,
format `<git blob SHA>  <repo path>`, **19 entries** (the §3 paths
minus the verified no-op `31-…`). Its SHA-256 is recorded in
`PUSH10_MANIFEST.txt.sha256` alongside it and in the approval
request; it is not embedded here because the manifest includes
this file's own blob. Execution on approval:

1. Re-verify `-e1` HEAD is still `c3da2222…` (`list_commits`); stop
   and reconcile if it moved.
2. Stage the 19 paths from the frozen local HEAD via
   `git show <HEAD>:<path>` into a staging dir; confirm each staged
   blob equals the manifest.
3. One `push-files` call (raw bytes) to
   `ji-2026-12-08-02-storage-retention-e1`; record the card in
   `PENDING_APPROVAL_REGISTER.md`.
4. `verify_tree.py --ref <new SHA> --manifest PUSH10_MANIFEST.txt`
   — 19/19 required, hard stop on any mismatch.
5. Read back ancestry (direct successor of `c3da2222…`), confirm
   `main` `58ba693e…` and `final-backend-integration` `e17b5633…`
   unchanged, zero Vercel deployments; report landed SHA to Uzair
   and the main chat.

Approval requested: **push #10, 19 files, base `c3da2222…`,
preserving §§51–54 (E-R09 reconciliation, VA consumption + E-R01
re-proof, E-R08 Option (a), m_event/maintenance capacity
correction D-E-32), collection 397 milestone reference, G5
partial.** Preservation snapshot only — not an integration
release, not CI-verified, no merge/workflow/deployment authorized.

## 6. What remains open after this package

- **Uzair decision pending:** change_event retention policy vs
  capacity (accept 55,655 planning posture / authorize policy
  review / defer to hosted telemetry) — D-E-32.
- E-R08 closes at integration + E-R10 (B49 B-side reported complete
  locally; cadence alignment 120 s vs 300 s owed at integration).
- E-R10 integrated physical-headroom run (file 25 §6.5) at Phase 5
  assembly; Gate 5 realized density (C) remains final authority
  for criteria 2/4; drift-interpretation confirmation owed at
  freeze (file 34).
- G5 **partial**; E-R06 armed; no constants frozen. Hosted
  untouched (0021, 152 jobs, extraction off); hosted quota and
  W1–W17 latency **not measured**.

Skipped (ponytail): no push executed; no test re-run (milestones
already verified in files 34/35 — re-running would duplicate
evidence); no checkpoint §55 (this preparation is recorded here +
register D-E-32 note; §55 belongs to the push #10 landing or
E-R10, whichever lands first). Risk to know: blob values in §3
are HEAD-at-preparation; if any §3 file changes before approval,
the external manifest must be regenerated and re-approved.
