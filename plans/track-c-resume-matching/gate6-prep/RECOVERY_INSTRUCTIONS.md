# Track C GitHub-only recovery instructions (Gate 6 closure package, 2026-12-11)

Purpose: rebuild the complete Track C working state from GitHub
alone (no local worktree, no chat history). Verified against
current remote state on 2026-12-11 via `call-read-tool list_commits`
(read path, no approval card): `track-c/c7-gate3-entry` HEAD =
`257bd70b000130a05b1eb99a0da8eed925840b66`. This document works in
**both** states of the pending Gate 3c–Gate 5 preservation push:
§3 covers recovery before package `cbf5c510` lands; §4 covers
recovery after it lands. Determine which state you are in with the
one read in §2 — never assume.

## 1. Remote inventory (repo `khanuzair-f15/ATS`)

| Branch | HEAD (verified) | Content |
|---|---|---|
| `main` | `58ba693e` | Production baseline; untouched by Track C. Never modify |
| `final-backend-integration` | `e17b5633` | Shared integration base = Track C Gate 0 pin (S1 run 47900828363) |
| `track-c/c7-gate3-entry` | `257bd70b` | Track C preservation branch. HEAD commit: "Track C Gate 3 preservation: VA + checkpoint §17–§25 + Gate 3a authoring + Gate 3b full M24 matrix (86 files, manifest `72390e8b`, snapshot `3617a65b`)" |
| `track-b/gate2-limiter-2026-12-08` | `d659d051` | Track B final (B75–B78); contracts V3.2 blob `c671da0…` — C's §2A sizing pin source |

Preservation chain on `track-c/c7-gate3-entry` (newest first):

| Remote SHA | Manifest | Snapshot | Covers |
|---|---|---|---|
| `257bd70b` | `72390e8b` (86 files) | `3617a65b` | VA + checkpoint §17–§25 + Gate 3a authoring + Gate 3b full M24 |
| `a6b8dcc6` | `965bef70` (62 files) | `392bb89c` | C7 + S11 consolidated |
| `307aba08` | `d3036fa3` | `1c233d9d` | Master checkpoint §13 |

Canonical dictionary v1 is preserved remotely as
`esco_skills_v1.2.1.jsonl.gz.b64` @ `10e2ff58` (the 21.6 MB
`dictionary_v1.json` build artefact exceeds the snapshot cap and is
deliberately not pushed; v1 canonical SHA-256 `3b9f3598…`,
DO NOT ACTIVATE).

## 2. Determine the push state (one read, no card)

```
/opt/hatch/bin/github call-read-tool --name list_commits \
  --arguments-json '{"owner":"khanuzair-f15","repo":"ATS","sha":"track-c/c7-gate3-entry","perPage":1}'
```

- HEAD = `257bd70b…` → package `cbf5c510` has **not** landed. Use §3.
- HEAD is a newer commit whose message names manifest `cbf5c510`
  (149 files, snapshot `ceb71ff`) → package has landed. Use §4.
- HEAD is anything else → **stop**. Reconcile with the coordinator
  before recovering; do not push anything.

## 3. Recovery BEFORE the `cbf5c510` push lands

GitHub alone recovers Track C through checkpoint §25 (Gate 3b full
M24). The Gate 3c–Gate 5 batch (checkpoint §26–§34, Gate 3c/4/5
code, 0035 migration, gate6-prep) exists only in the local
worktree chain `ceb71ff` → `b69a7c1` until the push lands — if
that worktree is lost before landing, §26–§34 work must be
rebuilt from the preserved inputs in §5 (this is exactly the risk
the pending push closes; landing it is the first recovery action
whenever possible).

Fresh-checkout steps:

1. Clone `khanuzair-f15/ATS`, checkout `track-c/c7-gate3-entry`
   (`257bd70b`).
2. Verify integrity: manifest
   `plans/track-c-resume-matching/c7-gate3-entry/C7_GATE3_PRESERVATION_MANIFEST.json`
   SHA-256 `72390e8b…`; bulk-verify blobs with
   `~/workspace/jobindex-q22/github-evidence-cache/verify_tree.py
   --ref 257bd70b --manifest <manifest>` (100% comparison; never
   per-file `get_file_contents` loops).
3. Read `plans/track-c-resume-matching/PRESERVATION_CHECKPOINT_2026-12-08.md`
   §1–§25 and `GATE1_ARCHITECTURE_FREEZE.md` — the recovered state
   definition.
4. Rebuild the dictionary from preserved inputs (§5) if dictionary
   work must continue; v1 canonical = preserved artefact, not a
   fresh build (C1 byte-exact reproduction FAILED — build
   nondeterminism; ID-stability PASS).
5. Disposable verification: stand up loopback PG16.16 + PG17.12,
   run the §25-era harness set (`m24-3b-full/run_full.py`,
   `gate3a-authoring/run_chain.py` + `run_reproof.py`). Expected:
   M24 39 PASS / 2 PARTIAL (X3, X4) at this state.
6. To restore the §26–§34 state, obtain the pending package:
   manifest `cbf5c5107f2d32b34db5f71baa57177a7945deb45c3f0ff629678bc3d88da797`,
   snapshot `ceb71ff102c20c4f2573daa2b6b616783419ef84`, package doc
   `c7-gate3-entry/C7_GATE3C_GATE5_PUSH_PACKAGE.md` (149 files,
   parent `257bd70b`). The push needs Uzair's fresh-consent
   approval naming manifest + HEAD; re-verify remote HEAD
   immediately before pushing; any drift = stop and reconcile.
   The superseded package (manifest `dab53fe8`, snapshot
   `72d7947`) MUST NOT be pushed.

## 4. Recovery AFTER the `cbf5c510` push lands

GitHub alone now recovers the full Gate 3c–Gate 5 state
(checkpoint §1–§34). Fresh-checkout steps:

1. Clone, checkout `track-c/c7-gate3-entry`; confirm HEAD names
   manifest `cbf5c510` (§2).
2. Bulk-verify: `verify_tree.py --ref <HEAD> --manifest
   plans/track-c-resume-matching/c7-gate3-entry/C7_GATE3C_GATE5_PRESERVATION_MANIFEST.json`
   — expect 147/147 payload blobs matching.
3. Read checkpoint §26–§34 + this gate6-prep package
   (ACCEPTANCE_MATRIX.md is the state definition; §4 PERF slots
   show what remains open).
4. Rebuild the dictionary from preserved inputs (§5) only if
   needed; canonical v1 stays the preserved artefact.
5. Disposable verification on PG16.16 + PG17.12 (loopback, fresh
   DBs, proxies neutralized per FINAL_REGRESSION_BASELINE.md):
   - `gate6-prep/run_lifecycle.py --engine both` → 15/15 per engine
   - `gate6-prep/run_schema_parity.py` → 0 diffs
   - `c7-gate3-entry/gate5-int/run_gate5int.py --engine both` → 41/41
   - offline canonical `pytest -m "not db"` → 1,895/0/1/303
   Expected DB segment A: 264/265 (sole failure RM-C-G5I-03
   contended ceiling, bound unchanged).
6. Gate 5 perf state is **not** in this batch: it lives on
   `track-c/overnight-gate5perf` (PG16 complete, PG17 partial at
   package time) and rides the next consolidated batch after
   merge. If that branch is unavailable remotely, PERF slots are
   re-measured from `gate5perf/run_gate5.py` — never filled from
   memory.

## 5. Rebuild-from-preserved-inputs (dictionary + artefacts)

Inputs preserved on GitHub (all under `track-c/c7-gate3-entry`):

- ESCO v1.2.1 skills: `esco_skills_v1.2.1.jsonl.gz.b64` @ `10e2ff58`
  (decode base64 → gzip). O*NET 31.0 and ESCO concepts binaries are
  excluded from push-files (UTF-8 only); re-download from upstream
  per `data/skill_dictionary/` provenance records if a rebuild is
  required, verifying SHA-256 against the artefact manifest.
- Build: `data/skill_dictionary/build/` pipeline; v2 rebuild is
  byte-identical across PYTHONHASHSEED 0/1/42 except manifest
  `built_utc` (checkpoint §31). **Canonical v1 remains the
  preserved artefact `3b9f3598…`** — a rebuild never silently
  replaces it (C1 determinism FAILED; ID-stability PASS).
- Artefact bundles verify fail-closed: pointer reads carry pins;
  load/gate/flip recomputation refuses dishonest staging
  (F-S11-2 closed). A bundle that fails verification is refused,
  never repaired by hand.

## 6. Hard rules during recovery

- Explicit-revision Alembic only; never bare `alembic upgrade head`
  (0018 stays retired, never applied).
- Hosted Supabase is never a recovery target: recovery is local
  disposable PG16/PG17 only. Hosted stays at revision 0021.
- GitHub reads via `call-read-tool` only; writes keep fresh-consent
  cards; one `push-files` per verified milestone; never
  force-push; never modify `main`.
- Record any recovery push in `.muse-github-snapshot-sync.json`
  and verify 100% blobs after pushing.
- Dictionary v1 DO NOT ACTIVATE; Gate 4 activation disabled; quota
  numerics `not_frozen` — recovery restores these guards, it does
  not relax them.

Skipped/not checked: sibling branches (E/F/D candidate trees) were
not re-verified for this document beyond the B pin (§34.1); the
coordinator re-verifies sibling HEADs at candidate assembly.
