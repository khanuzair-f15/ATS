# Track C next-milestone preservation readiness (2026-12-11, JI-PROMPT-2026-12-10 parallel directive)

**Branch:** `track-c/final-presprep` @ `b69a7c1` (this worktree).
**Pending package — NOT disturbed:** manifest `cbf5c5107f2d…`, snapshot
`ceb71ff1…`, parent `257bd70b…`, 149 push files, awaiting Uzair's
hash-bound approval. Nothing here edits the manifest, the package doc, or
any payload file. No GitHub write issued; no push.

**Mandatory skills invoked:** `@ponytail`, `@karpathy-guidelines`,
`@supabase`, `@supabase_postgres_best_practices` (SKILL.md files read at
task start; this task is preservation tooling — no schema, query, or
hosted change, so the Supabase rules bind as guardrails only: hosted
untouched, results labelled local).

## 1. Tooling defect found in the pending package procedure (D-PRES-01)

The package doc's step 5 (`verify_tree.py --manifest <manifest>` →
149/149) **cannot execute as written**: `verify_tree.load_manifest`
returns the cbf5c510 schema's `files` list verbatim (147 dicts), and the
comparison `p not in files` then raises `TypeError: unhashable type:
'dict'` (reproduced locally 2026-12-11). The 147 payload entries also
exclude the manifest + package doc, so even a fixed parser would verify
147, not 149.

- **Impact:** payload hashes, manifest SHA-256, and approval binding are
  unaffected. Only the post-push verification *command* is defective.
- **Fix (in runbook §5 below, no package change needed):** generate the
  companion verify manifest (149 path→blob entries incl. manifest +
  package doc blobs at the frozen HEAD) with `push_delta.py manifest`
  before pushing, and run `verify_tree.py` against that file. Simulated
  post-push check against parent-tree + push blobs: **149/149 matched,
  0 missing, 0 mismatch**.
- **Coordinator action:** use runbook §5 step 6, not the package doc's
  literal step 5. No re-approval needed (verification mechanics, not
  payload); record D-PRES-01 in the push record.

## 2. Delta tooling (`push_delta.py`) + dry-run reproduction

Stdlib-only script (git objects + verify_tree tree cache; no network, no
new dependency). Subcommands: `delta`, `manifest` (cbf5c510-schema
manifest + verify manifest + NUL paths file), `scan`, `compare`.
Behaviour pinned to the cbf5c510 prep method:

- Delta = HEAD tree blob SHAs vs remote tree cache
  (`trees/<parent>.json`); cache-commit mismatch = hard stop.
- Exclusions default to the cbf5c510 set (snapshot-sync JSON, dictionary
  build/upstream binaries); `--exclusions` overrides. Manifest + package
  doc are self-paths (ride the batch, never payload). Identical files
  auto-excluded. **Deletions = hard stop** (push-files cannot express
  them; coordinator decision required).
- Caps enforced: ≤2,000 push files, ≤16 MiB payload, UTF-8 required,
  >1 MB file flagged. Per-file SHA-256 + bytes + recomputed git blob
  SHA-1 (equals `ls-tree` blob by construction).
- Scan: the same 10 credential patterns as cbf5c510 + suspicious
  filenames + restricted-term classification (figma/boulevard permitted
  only beside `restricted_no_retain`/M23/policy context; anything else
  flagged for triage). Hits never auto-pass: exit 1, human triage
  required before any approval request.
- Post-merge ready: `--head` accepts any rev, so the coordinator's
  merged HEAD (after candprep/m24res/gate6/gate5perf land) is a direct
  input; `--parent` + `--tree-cache` move to the new remote parent (§4).

**Dry-run reproduction (2026-12-11, local): PASS, zero divergence.**

| Run | Result |
|---|---|
| `compare --head ceb71ff` (snapshot) vs parent `257bd70b` | 147 generated = 147 reference; only-in-reference ∅, only-in-generated ∅, differing ∅ (path + blob SHA-1 + SHA-256 + bytes all equal) |
| `compare --head b69a7c1` (current HEAD) | identical result — modulo manifest/package docs exactly as required (both excluded as self-paths; payload bytes at `b69a7c1` = snapshot payload) |
| `scan --head b69a7c1` | 147 files, 0 credential hits, 0 suspicious filenames, 0 restricted-unclassified |
| `manifest --head b69a7c1` (dry-run to `/tmp`) | payload 147, push files 149, total 1,766,300 B (= cbf5c510 payload total); verify manifest parses via `verify_tree.load_manifest` → 149 entries; simulated verify 149/149 |

`test_push_delta.py` self-check: OK (synthetic added/changed/deleted/
identical + pattern behaviour). No tooling defect in the delta itself —
the only defect is D-PRES-01 in the *verification command* (§1).

## 3. Next-batch scope definition

The next consolidated batch (one push-files, write-optimization rule)
carries, once each item is merged by the coordinator:

| Scope item | Source | Checkpoint fold | Readiness gate |
|---|---|---|---|
| Candidate prep outputs | `track-c/final-candprep` | §35 | branch merged; results labelled (local/estimated/simulated) |
| M24 residuals | `track-c/final-m24res` | §36 | residuals closed or explicitly carried with prerequisites |
| Gate 6 closure | `track-c/final-gate6` | §37 (draft: `CHECKPOINT_S37_DRAFT.md`) | closure verdict + register delta |
| Gate 5 perf/storage final | `track-c/overnight-gate5perf` @ `9a60066` | §38 | PG17 chain complete (at prep time: PG16 complete; PG17 partial 3×125K, high12 216.01 FAIL vs 200 — §38 must carry the FAIL disposition, never upgrade) |
| Checkpoint §§35–38 fold | coordinator (single writer, §4) | §§35–38 | folded in numeric order on the merged HEAD |
| cbf5c510 push record | coordinator, post-landing | rides batch | `GATE3C_GATE5_PUSH_RECORD.md` (landed SHA, 149/149 evidence, D-PRES-01 note) |
| This presprep folder | `track-c/final-presprep` | §38 preservation subsection | tooling + this record |

Known gate5perf payload shape (vs `3617a65b`, for sizing only — final
delta comes from `push_delta.py` on the merged HEAD): 11 `gate5perf/`
files (harness + PG16/PG17 result JSONs + report generator),
`m24-3b-full/` updates, `src/jobindex/skills/matching/cursor.py` +
test, checkpoint + worker-contract edits (shared files — coordinator
merge resolves; tooling takes the post-merge result as-is).

**Sibling state at prep time (2026-12-11 01:03 IST):** `final-gate6`,
`final-candprep`, `final-m24res` all sit at `b69a7c1` (work in flight,
no commits yet). Nothing to merge yet; the tooling is rev-agnostic, so
no presprep change is needed when they land.

**Exclusions carried forward unchanged** (dictionary build/upstream
binaries, snapshot-sync JSON; dictionary v1 NOT ACTIVATED). Any new
exclusion requires a stated reason in the next manifest — the tooling
refuses silent drops (identical/deleted accounting is explicit).

## 4. §35–§38 fold readiness + single-writer rule

Checkpoint: `plans/track-c-resume-matching/PRESERVATION_CHECKPOINT_2026-12-08.md`
(current head §34). Numbering plan (reserved now, folded later):

| § | Title (reserved) | Writer | Input |
|---|---|---|---|
| §35 | Candidate prep (Gate 6 candidate preparation) | candprep track drafts; **coordinator folds** | `final-candprep` outputs |
| §36 | M24 residuals closure | m24res track drafts; coordinator folds | `final-m24res` outputs |
| §37 | Gate 6 closure | gate6 track drafts (`CHECKPOINT_S37_DRAFT.md` skeleton); coordinator folds | `final-gate6` outputs |
| §38 | Gate 5 perf/storage final + next-batch preservation record | gate5perf + presprep draft; coordinator folds | PG17-final results + this readiness record + next manifest hash |

**Single-writer rule:** exactly one writer (the Track C coordinator)
edits the checkpoint file. Tracks deliver section drafts as separate
files (never direct checkpoint edits on sibling branches); the
coordinator folds §§35→38 in numeric order on the merged HEAD, then the
next manifest is generated from that HEAD. Presprep claims **no section
number for itself** — its record folds inside §38. If a sibling draft
arrives out of order, its number stays reserved; no renumbering after
§34 (renumbering would invalidate §34 cross-references).

Fold checklist per section: verdict labels exact (PASS/PARTIAL/FAIL/
NOT MEASURED, never upgraded), evidence paths cited, register deltas
named, decisions for Uzair separated from coordinator decisions,
supersessions stated visibly.

## 5. Push-runbook — pending cbf5c510 package (execute on Uzair's approval)

Executable by the coordinator without re-derivation. Repo
`khanuzair-f15/ATS`, destination branch `track-c/c7-gate3-entry`.
Approval must name manifest SHA-256
`cbf5c5107f2d32b34db5f71baa57177a7945deb45c3f0ff629678bc3d88da797`
(the superseded `dab53fe8…` package must never be pushed).

```bash
# 0. Preconditions (STOP on any failure; do not improvise)
#    - Uzair approval on record naming cbf5c510… (hash-bound)
#    - permissions.list_pending: no pending card for this scope
#    - grep cbf5c510 ~/workspace/jobindex-q22/github-evidence-cache/PENDING_APPROVAL_REGISTER.md
#      → no PENDING row for this package (register the card when issued)

# 1. Re-verify remote parent (READ path only, no card)
github call-read-tool --name list_commits --arguments-json \
  '{"owner":"khanuzair-f15","repo":"ATS","sha":"track-c/c7-gate3-entry","perPage":1}'
#    expect head 257bd70b000130a05b1eb99a0da8eed925840b66; any drift = STOP, reconcile first

# 2. Frozen export at the regenerated local HEAD (b69a7c1)
git -C ~/workspace/jobindex-q22/worktrees/track-c-presprep worktree add --detach /tmp/c-push-cbf5c510 b69a7c1
sha256sum /tmp/c-push-cbf5c510/plans/track-c-resume-matching/c7-gate3-entry/C7_GATE3C_GATE5_PRESERVATION_MANIFEST.json
#    expect cbf5c5107f2d32b34db5f71baa57177a7945deb45c3f0ff629678bc3d88da797

# 3. Generate paths + verify manifest from the frozen export (D-PRES-01 fix)
python3 /tmp/c-push-cbf5c510/plans/track-c-resume-matching/c7-gate3-entry/presprep/push_delta.py \
  manifest --head b69a7c1 --parent 257bd70b000130a05b1eb99a0da8eed925840b66 \
  --tree-cache ~/workspace/jobindex-q22/github-evidence-cache/trees/257bd70b000130a05b1eb99a0da8eed925840b66.json \
  --repo /tmp/c-push-cbf5c510 --out-dir /tmp/c-push-cbf5c510-meta
#    expect payload=147 push_files=149 total_bytes=1766300 scan_hits=0
#    (if presprep not yet in the export tree, run the same script from the
#     presprep worktree with --repo /tmp/c-push-cbf5c510)

# 4. ONE push-files call (fresh-consent card) — 149 paths from
#    /tmp/c-push-cbf5c510-meta/NEXT_PUSH_PATHS.nul, source /tmp/c-push-cbf5c510,
#    branch track-c/c7-gate3-entry. No other write in this step.

# 5. Record the card in PENDING_APPROVAL_REGISTER.md immediately.

# 6. Post-push verification (READ path; new remote SHA = <P2> from push result)
python3 ~/workspace/jobindex-q22/github-evidence-cache/verify_tree.py \
  --ref <P2> --manifest /tmp/c-push-cbf5c510-meta/NEXT_VERIFY_MANIFEST.json
#    expect: manifest=149 matched=149 missing=0 mismatch=0, exit 0
#    (do NOT pass C7_GATE3C_GATE5_PRESERVATION_MANIFEST.json directly — D-PRES-01)

# 7. Read-backs (READ path)
github call-read-tool --name get_file_contents --arguments-json \
  '{"owner":"khanuzair-f15","repo":"ATS","path":"plans/track-c-resume-matching/PRESERVATION_CHECKPOINT_2026-12-08.md","ref":"<P2>"}'
#    confirm §34 present; list_commits on main + final-backend-integration
#    expect 58ba693e… / e17b5633… unchanged

# 8. Sync + push record (local; rides the NEXT batch)
#    - update PENDING_APPROVAL_REGISTER.md row → ALLOWED + landed <P2> + 149/149
#    - write GATE3C_GATE5_PUSH_RECORD.md (landed SHA, verify evidence, D-PRES-01)
#    - append .muse-github-snapshot-sync.json entry (branch, <P2>, manifest sha)
#    - git worktree remove /tmp/c-push-cbf5c510
```

**Stop conditions:** remote drift at step 1; manifest SHA mismatch at
step 2; payload/count/byte divergence at step 3; any `verify_tree`
missing/mismatch at step 6 (diagnose to root cause; never re-push
blindly, never force-push, never modify `main`/`final-backend-integration`;
a corrective batch is a new hash-bound package). Blob equality proves
bytes, not correctness; landing makes Gate 3c–Gate 5 + §34
GitHub-recoverable only — integration accepted: no; production ready: no.

## 6. Next-batch finalization (one step when Gate 5 perf lands)

1. Coordinator merges candprep → m24res → gate6 → gate5perf (+ presprep)
   onto the Track C integration line; resolves shared-file conflicts
   (checkpoint, worker contract, cursor).
2. Coordinator folds §§35–38 in order (single writer, §4) and commits.
3. Fetch the new parent tree cache (read path):
   `verify_tree.py --ref <P2> --fetch-only` where `<P2>` = landed
   cbf5c510 SHA. (If cbf5c510 has not landed, next-batch generation is
   dry-run only against `257bd70b` — never hash-bind, or the 147 would
   double-count.)
4. Generate + scan + compare:
   `push_delta.py manifest --head <merged HEAD> --parent <P2> --tree-cache trees/<P2>.json --out-dir <meta>`
   then human-triage the scan, write the package doc, hash-bind, and
   request Uzair's approval for the single consolidated batch.
5. Push + verify exactly per §5 steps 4–8 with the new manifest.

## Outcomes / blockers / decisions

- **Outcome:** tooling reproduces cbf5c510's payload set exactly
  (147/147, zero divergence at snapshot and HEAD); scan clean; next
  batch is one `manifest` invocation after coordinator merge + §35–§38
  fold. Pending package untouched.
- **Blocker (procedure only):** D-PRES-01 — package doc's literal
  verify command crashes on the cbf5c510 schema; runbook §5 step 6
  (verify manifest) is the executable form. No payload impact, no
  re-approval required.
- **Decisions for coordinator/Uzair:** (a) adopt runbook §5 as the
  execution form for cbf5c510; (b) §38 must disposition the gate5perf
  high12 FAIL (216.01 vs 200) explicitly — acceptance or priced
  remediation, never a silent pass; (c) next-batch approval remains
  hash-bound to its own manifest after the fold.
- **Not done (by design):** no checkpoint fold (single-writer), no
  sibling merge, no push, no hosted/integration claim.
