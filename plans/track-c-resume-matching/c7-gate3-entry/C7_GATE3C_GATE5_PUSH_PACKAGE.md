# Track C consolidated preservation package — Gate 3c → Gate 5 integration + §34 final-completion reconciliation (2026-12-10, REGENERATED)

**Status: PREPARED, NOT PUSHED.** Hash-bound package for Uzair's approval
(JI-PROMPT-2026-12-10). No GitHub write has been issued for this batch.

**SUPERSESSION:** this package was regenerated 2026-12-10 to include
checkpoint §34 (final-completion reconciliation) in the same single
batch (write-optimization: one batch, not two). It **supersedes the
previous package — manifest `dab53fe8…`, snapshot `72d79473…`, 147
push files, parent `257bd70b…` — which MUST NOT be pushed.** The old
manifest/package commits (`06a1516`, `3a4b417`) remain in local
history, but their package is void; this regenerated package is the
sole hash-bound approval target for the Gate 3c–Gate 5 batch.

## Hash-bound approval values

- **Manifest:** `plans/track-c-resume-matching/c7-gate3-entry/C7_GATE3C_GATE5_PRESERVATION_MANIFEST.json`
- **Manifest SHA-256:** `cbf5c5107f2d32b34db5f71baa57177a7945deb45c3f0ff629678bc3d88da797`
- **Snapshot HEAD (payload source):** `ceb71ff102c20c4f2573daa2b6b616783419ef84`
- **Manifest commit (local):** `421129edf42a16071dc100400ac46a170be711a3`
  (on top of `3a4b417`, which differs from snapshot `ceb71ff` only by
  the superseded package doc; payload bytes are identical)
- **Package doc:** this file (rides the batch; its SHA-256 is reported with the
  approval request — a file cannot carry its own hash)
- **Destination:** branch `track-c/c7-gate3-entry`, repo `khanuzair-f15/ATS`
- **Expected remote parent:** `257bd70b000130a05b1eb99a0da8eed925840b66`
  (re-verified via `call-read-tool list_commits` at regeneration time,
  2026-12-10 ~18:57 IST: remote HEAD = `257bd70b…`, parent `a6b8dcc6…`,
  no drift. MUST be re-verified immediately before the push; any drift
  = stop and reconcile, do not push.)

## Contents

- **149 files in one `push-files` call** = 147 payload files (manifest-listed,
  each with SHA-256 + byte count + git blob SHA-1) + the manifest file +
  this package doc (neither self-listed, by construction).
- **Payload:** 83 added + 64 changed vs remote `257bd70b…`, 0 deletions
  (push-files cannot express deletions; none required).
  Breakdown: `plans/` 93, `src/` 28, `tests/` 24, `migrations/` 1
  (`0035_c_epoch_suspect_atomicity.py`), `docs/` 1.
- **Payload total:** 1,766,300 bytes (within the 16 MiB / 2,000-file
  push-files caps). All 147 payload files valid UTF-8. **No payload file
  over 1 MB** (largest: checkpoint, 138,882 B).
- **Work covered:** Gate 3c ingestion, Gate 4 matching API (activation
  DISABLED), Workstream E security + 0035 epoch-suspect atomicity,
  Workstream F regression/DB fixes, overnight merges 1/4–5/5, Gate 5
  integration (X3/X4), checkpoint §§26–34, plus 3 carried-over records
  that never rode a batch (`CHECKPOINT_S13_PUSH_RECORD.md`,
  `DEPC33_PUSH_RECORD.md`, `gate3-prep/ARTIFACT_PRESERVATION_PACKAGE.md`).
- **§34 delta vs the superseded package (exactly 6 payload files):**
  checkpoint §34 added (final-completion reconciliation); B pin
  V3.1→V3.2 in `gate3a-duties/GATE3C_WORKER_CONTRACT.md` and
  `src/jobindex/skills/sizing.py` (docstring-only pin comment, §2A
  byte-identical 8,365 B, V3.2 remotely verified @ `d659d051`, blob
  `c671da0…`); migration lineage 0042–0044 + head-relative renumber
  procedure (§34.2, files NOT renumbered now; 0044 third slot =
  coordinator decision D-1) in the checkpoint and
  `migration-reservation/RESERVATION_PACKAGE.md` addendum (new payload
  entry); gate status table (§34.3) and dependency register
  DEP-C-FIN-01…10 (§34.4); `DECISIONS_PACKET.md` added (D-1…D-6);
  `c7-gate3-entry/README.md` directory record. Manifest diff vs the
  superseded manifest: 2 entries added, 4 entries changed, 141
  unchanged — nothing else moved.
- **Verification labels (local disposable PG16/PG17 only):** Gate 3c 40/40;
  Gate 4 Shape A 5/5; 0035 lifecycle PASS; Gate 5 integration X3 13/13 +
  X4 9/9 + E2E PASS, M24 41/41 local; regression offline 1895/0, DB A
  264/265 (RM-C-G5I-03 contended ceiling). §34 ran no new tests
  (reconciliation/docs + pin comment only; B pin verified by remote
  read-path). V1 simulated only; production NOT MEASURED; dictionary
  v1 NOT ACTIVATED; hosted Supabase untouched; integration accepted:
  no; production ready: no.

## Delta basis and ancestry

Remote `257bd70b…` is a push-files snapshot commit, not a local git object.
Its local snapshot `3617a65b2124619712109759a98bf7c7f9aa21ca` is verified
an ancestor of snapshot HEAD `ceb71ff…` (33 commits). Delta computed as
snapshot-tree blob SHAs vs the Gate 3 post-push remote tree cache
(`trees/257bd70b….json`, 725 files): 90 added, 64 changed, 0 deleted.
Reconciliation: `git diff 3617a65..ceb71ff` = 146 = 144 payload + 1
already-remote Gate 3 manifest (byte-identical, excluded) + 1 manifest
file itself (the superseded `dab53fe8` manifest present at `ceb71ff`
via `06a1516`; the regenerated manifest rides separately, not payload);
remote delta 154 = 144 + 9 never-pushed files at `3617a65` (6 excluded
below + 3 carried-over records now in payload) + 1 manifest file
itself; payload 147 = 144 + 3 carried-over.

## Exclusions (not in this batch)

| Path | Reason |
|---|---|
| `.muse-github-snapshot-sync.json` | Snapshot sync metadata — mandatory exclusion per snapshot-push guide |
| `data/skill_dictionary/build/dictionary_v1.json` (21,661,302 B) | Build artefact; exceeds 16 MiB snapshot cap. Canonical v1 preserved remotely as `esco_skills_v1.2.1.jsonl.gz.b64` @ `10e2ff58`; dictionary v1 NOT ACTIVATED |
| `data/skill_dictionary/upstream/esco/esco_concepts_v1.2.1.jsonl.gz` (1,015,909 B) | Binary gzip upstream source; push-files is UTF-8 only |
| `data/skill_dictionary/upstream/esco/esco_skills_v1.2.1.jsonl.gz` (1,588,303 B) | Binary; already remote as `.b64` @ `10e2ff58` |
| `data/skill_dictionary/upstream/onet/Software Skills.txt.gz` (283,050 B) | Binary gzip upstream source |
| `data/skill_dictionary/upstream/onet/db_31_0_text.zip` (13,183,034 B) | Binary zip upstream source |
| `C7_GATE3_PRESERVATION_MANIFEST.json` | Already remote at `257bd70b…` byte-identical (SHA-256 `72390e8b…`) |
| Gate 5 perf/storage results (`track-c/overnight-gate5perf` worktree) | **NOT in this batch** — checkpoint §29 records them PENDING (§34.3: PG16 partial, PG17 pending on the gate5perf chain); they ride the next consolidated batch after merge |

## Secret + restricted-data scan

Re-run at regeneration on the full 147-file payload set: scanned the
frozen snapshot-HEAD (`ceb71ff`) tree bytes of all 147 payload files
against 10 credential patterns (private-key header, AWS key, GitHub
token, OpenAI key, bearer token, password assignment, Postgres DSN
password, JWT, Supabase key, generic secret assignment): **0 hits**;
0 suspicious filenames. Secret-adjacent mentions triaged benign:
env-var names, `config_no_secrets` constraint name,
`0026_scheduler_secret` migration name, HMAC derivation code,
synthetic test fixtures (`b"\xaa"*32`, `b"s"*32`, `SECRET_A=b"A"*32`,
published test `VECTOR_SECRET`). The §34 additions add no
secret-adjacent hits (`DECISIONS_PACKET.md`, `RESERVATION_PACKAGE.md`
addendum and the `sizing.py` pin comment are clean; §34 mentions
"production-secret vectors (DEP-C-21)" as an activation-phase item
name only). Restricted-data scan: figma/boulevard occur twice, only
as `restricted_no_retain` policy names in the checkpoint; no captured
description text retained.

## Frozen-snapshot integrity

147/147 payload files byte-exact from snapshot HEAD tree `ceb71ff…`:
SHA-256 and byte counts computed from `git cat-file blob ceb71ff:<path>`;
recomputed git blob SHA-1 equals `ls-tree ceb71ff` blob SHA-1 for every
file; 0 mismatches. Payload bytes at the regenerated local HEAD
(manifest commit `421129e…` + this package-doc commit, on top of
`3a4b417`) were re-verified identical to the snapshot payload — the
regeneration touched only the manifest and this package doc.

**Frozen-export requirement:** the push MUST run from a frozen export
of the regenerated local HEAD tree (e.g. `git worktree add --detach
<dir> <regenerated local HEAD>` or `git archive`), never from a live
worktree carrying uncommitted edits, so pushed bytes equal the
manifest. Any work committed after the regenerated local HEAD rides a
later batch or a further regenerated package.

## Push + verification procedure (on Uzair's hash-bound approval)

1. Re-verify remote HEAD via `call-read-tool list_commits` on
   `track-c/c7-gate3-entry` = `257bd70b000130a05b1eb99a0da8eed925840b66`;
   drift = stop. Check `permissions.list_pending` — no duplicate card.
   Confirm the approval names manifest SHA-256 `cbf5c510…` (the
   superseded `dab53fe8…` package must not be pushed).
2. Build the frozen export at the regenerated local HEAD (manifest
   commit `421129e…` + this package-doc commit); write the
   NUL-delimited paths file with exactly the 149 paths (147 manifest
   paths + manifest + this doc), excluding any
   `*.muse-github-snapshot-sync.json*`.
3. Re-confirm manifest file SHA-256 = `cbf5c510…` in the export.
4. One `push-files` call (fresh-consent card) to `track-c/c7-gate3-entry`.
5. Post-push: `verify_tree.py --ref <new remote SHA> --manifest <manifest>`
   must report **100% matched (149/149 incl. manifest + package doc
   SHA-256 checks), 0 missing, 0 mismatch**. Read back the checkpoint
   blob and confirm §34 present. Verify `main` and
   `final-backend-integration` heads unchanged.
6. Record outcome in `github-evidence-cache/PENDING_APPROVAL_REGISTER.md`
   and a push-record file riding the next batch.

Blob equality proves bytes, not correctness. This batch makes Gate 3c–
Gate 5 integration work plus the §34 final-completion reconciliation
GitHub-recoverable; it does not integrate, activate, or verify
anything on hosted infrastructure.
