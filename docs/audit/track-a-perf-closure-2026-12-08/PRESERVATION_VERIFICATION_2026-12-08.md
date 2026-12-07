# JI-PROMPT-2026-12-07-06 — Preservation Gate Verification (2026-12-08)

Independent read-only verification from side chat "PERF Repair Preservation &
CI Verification", monitoring the already-authorized preservation push executed
in the main chat. No duplicate push was initiated. No operator patch was
applied, no S1 dispatch occurred, and no Supabase, extraction, Vercel, or
hosted state was changed by this verification.

Skills invoked and followed: @ponytail (available), @karpathy-guidelines
(available), plus integrated_state_verification,
evidence_labelled_engineering_reports, and the GitHub push-verification
connector amendment (raw-byte blob comparison, hard stop on mismatch).
Parallel read-only subagent tracks A–E plus parent `get_commit` analysis.
Status words: pass / fail / partial / estimated / not measured / blocked.

## Preservation gate verdict: PASS

## 1. Previous and new full remote HEAD hashes

- Previous `final-backend-integration` HEAD (expected base):
  `c9fe125aec96f4378d0b1a54555d7cb46de0e384` — **pass** (read back before and
  after the push; no drift).
- New `final-backend-integration` HEAD:
  `e715be2cf74bd828061a1073a35eb505b3441fe6` — **pass**.
- Local candidate preserved: `15754f5b1a2ca40897aa5bec5678a24dfb151f75`
  (Track A measured this HEAD with a clean tree; the main chat later added
  checkpoint §36 locally as `42d1d16`, unpushed).

## 2. Push result and commit ancestry verification — pass

- One consolidated snapshot push landed at 2026-12-07T18:39:31Z with message
  "PERF repairs: deadline-bounded extraction, limiter debt model, retry
  policy, worker transaction boundaries (JI-PROMPT-2026-12-07-06)".
- Commit stats: +2456 / −371 (total 2827).
- Ancestry (list_commits, newest first): `e715be2 → c9fe125 → fb0bc62 →
  9889359e → 0621b9a5 → becb9657`; **0 intermediate commits** between the new
  head and the expected base. `list_commits` at `e715be2` heads the same
  chain. — **pass**
- Mechanism honesty: the push-files snapshot preserves the 32 files' bytes at
  `e715be2`; it does not preserve the 11 local commits as Git ancestry.
- Cross-check with the executing (main) chat: pre-push re-verification PASS;
  fresh-checkout targeted suites 730 passed (imports OK); DB collection
  re-measured 247; checkpoint §36 committed locally (`42d1d16`); sync record
  advanced to `e715be2`; main evidence `preservation_result.json` SHA-256
  `fcc6e52b372cbe6bc758adf0ab3961146d4b7fdc382cf9b8fda71fea0e20f4e2`.

## 3. Preservation manifest SHA-256 verification — pass

- Manifest: `track-g/preservation_manifest.json`
- Measured SHA-256:
  `e2d7500abd9d3fe0bb7267df6a0689f1fae4794e5ddbbe05fe9382de9d36168c` =
  approved value.
- Fields: `base_remote` = `c9fe125…`, `local_head` = `15754f5…`,
  `push_files` count = 32.
- Push-set reproduction: `git diff --name-only 9e82f44..15754f5` = 35 paths;
  minus 3 `.github/workflows/*` paths = exactly the 32 manifest paths;
  symmetric difference empty.
- Local blob integrity: manifest blob = HEAD blob = worktree `hash-object`
  for 32/32 paths at `15754f5`.
- Secret scan: 0 credential-pattern hits across the 32 files; the single
  manifest hit (`TOKEN = "fixture-token"`, tests/connectors/test_comeet.py
  line 26) re-reviewed as a test fixture placeholder.

## 4. Remote blob verification — all 32 files: 32/32 match, pass

Method: `get_file_contents` at ref `e715be2…` per path; blob SHA extracted
and compared to the manifest (blob-SHA comparison only, never decoded text).
Independently confirmed by the full-tree read-back (Track E), whose new-tree
blobs also equal the manifest for 32/32.

| # | Path | Expected blob = Remote blob @ e715be2 | Change vs base |
|---|---|---|---|
| 1 | IMPLEMENTATION_CHECKPOINT.md | 68e7a03ec3432c2a3de186c124f2831c6774b3f4 | modified |
| 2 | README.md | f117300280e5ec313b67014fe871705713a58b63 | modified |
| 3 | plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md | 1741386a2a4a67744e2eee4fc4200d63e59cc1f6 | modified |
| 4 | src/jobindex/cloud/README.md | 54ac372b3d8b2e8d6be6cae8065d0d64144eab70 | modified |
| 5 | src/jobindex/cloud/worker.py | a887e39c9bb3f3e02cf9eaaaa33ec84319bf31a6 | modified |
| 6 | src/jobindex/connectors/README.md | a9085ee0cce35e09555c9bcd2b083f3d65b4d19b | modified |
| 7 | src/jobindex/connectors/context.py | d05bcc7e1d8ce59e6a3df692be9c05a8507199e8 | modified |
| 8 | src/jobindex/connectors/strategy_greenhouse.py | 8aaf7337f5044b42f7bb2a7db0a7682e3a829a91 | modified |
| 9 | src/jobindex/db/README.md | f720d4061b75e38da7efb4ea447d096a6576ecba | modified |
| 10 | src/jobindex/db/greenhouse_ingestion.py | cae06791e93a1114c80f4ca1f2d5a9759d8c9532 | modified |
| 11 | src/jobindex/db/ingestion.py | 0be3b8be2e60303717c4fd5e71c93d6827d5ca7d | modified |
| 12 | tests/benchmarks/README.md | a64979d3c31ca6876f89567e5e698349ccf47dc6 | modified |
| 13 | tests/benchmarks/figma_persistence.py | aef16e8e10605c19b99f8b69440e51b01ceb3c1a | modified |
| 14 | tests/connectors/test_ashby.py | 411fdfd64bb207c48b4178f845471616faa156da | modified |
| 15 | tests/connectors/test_breezyhr.py | 074ac5a999c30a8954e5583697619e4c87a4c1ac | modified |
| 16 | tests/connectors/test_comeet.py | 3fe755313f284307e5f08e1c1bd2be53f5c29280 | modified |
| 17 | tests/connectors/test_context.py | 1ea168a34b6af945a48b05b640a5f1fe0cd942e8 | modified |
| 18 | tests/connectors/test_deadline.py | 3637b1b14b4a729d6b6e0e9edfd9c403c7691c2c | added |
| 19 | tests/connectors/test_greenhouse.py | f32c8f83766837582fea10882e481aac84e86eba | modified |
| 20 | tests/connectors/test_greenhouse_ingestion_validation.py | acdd9f97a5148f2857fb02b07417130bbc4145ad | modified |
| 21 | tests/connectors/test_greenhouse_real_fixtures.py | 6f384fe6ae81f0e3855d3c1a76fee4648dfed35f | modified |
| 22 | tests/connectors/test_leverco.py | 16caf0222e5e6c3dc243f69504e92fdc86d8df54 | modified |
| 23 | tests/connectors/test_manatal.py | 227099c904294b9c5713fc6481db11af9deea916 | modified |
| 24 | tests/connectors/test_personio.py | 979a635d51f27339f08b04bb3b662484da0b3d93 | modified |
| 25 | tests/connectors/test_pinpoint.py | 98c7233ef51c2b8b1f6e786e4dbf31c65c05ef5a | modified |
| 26 | tests/connectors/test_recruitee.py | 886d231ba402a859b42d00f1a31664e34ee94852 | modified |
| 27 | tests/connectors/test_retry.py | 32e11ea3ceb97921aa1b4973cc98b7f2a0a7299d | modified |
| 28 | tests/connectors/test_smartrecruiters.py | 88675b05f57ae449d5afbb93db8fdb871a42c570 | modified |
| 29 | tests/connectors/test_workable.py | e53d76e44e19ac90d9bb20b978d7a4f74e073287 | modified |
| 30 | tests/db/test_greenhouse_ingestion.py | 6d23223523e214a0f7b3bb516388bb3d8aa0e193 | modified |
| 31 | tests/db/test_greenhouse_scale.py | df890da15b105f55889f7f79cf0bbeb580253b82 | modified (base 28b0146b8ba05cea3bc7763a6355c2d12d876d3d) |
| 32 | tests/db/test_perf_deadline.py | da9df2db4ab48491512386eef411982a8bab9819 | added (absent in base) |

Counts: match 32, mismatch 0, missing 0.

## 5. Missing, mismatched, or unexpected paths — none, pass

Full-tree comparison (recursive directory listings, base vs new):
base 384 files → new 386 files; directory sets identical (62 named dirs,
63 listings incl. root); changed paths = 32 (2 added, 30 modified,
0 deleted); unexpected changed = none; manifest paths not changed = none;
manifest paths missing in new tree = none; blocked subtrees = 0.

Anomaly reconciled: `get_commit` listed only 30 files (alphabetically first
30). Its stats (+2456/−371) exceed the listed sum (+1933/−370) by exactly
+523/−1 = `test_perf_deadline.py` (+522 added) + `test_greenhouse_scale.py`
(+1/−1). The 30-entry list is a response cap, not missing files; the tree
proof above covers all 32.

Correction recorded: the Track C brief carried a 41-character typo for path
24's expected SHA (extra `f`). The manifest, local HEAD blob, and remote
blob all equal the 40-character `979a635d51f27339f08b04bb3b662484da0b3d93`
used in the table above.

Measurement note: Track E's first 8-worker parallel listing run produced
empty responses and false deletions; it was discarded. All Track E results
are from the sequential rerun with zero blocked subtrees.

## 6. Main branch unchanged — pass

- `main` HEAD read back: `58ba693eab9ca00247d7d00be57c3cf749f409ac` (exact).
- Open pull requests: 0.

## 7. No unauthorized deployment or workflow modification — pass

Workflow blobs at `e715be2` equal base/local values exactly:
S1 `bfff8468cf40e57e7783cffe7745ec8e1eb88c1a`, S4
`aa8fc9c7cde3776ab0c6c197cecfe8a71212ed34`, workflows README
`c6746ac52055848d6bf8bee75dd3d3d21a4082b8`. The manifest contains 0 paths
under `.github/workflows/`, and the tree diff shows no workflow change.

Vercel (read-only): project `jobindex-staging`
(`prj_Q7Qs7Mg44tCy4RzpcaLmgjj743LC`), SSO protection enabled.
Deployments filtered by SHA `e715be2…`: **0**. Deployments created after
the push time (2026-12-07T18:39:31Z): **0**. Newest deployment remains
`dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP`, READY, commit `becb9657…`.
No unauthorized deployment occurred — **pass**.

Honest limit: the literal `commandForIgnoringBuildStep` field value is
**not measured** in this verification because no Vercel connector read tool
exposes it. Prior measured record: the guard was restored to `exit 0` under
Phase G G8 (API-accepted), and the behavioral outcome — zero deployments
for this push — held again here.

## 8. Preservation gate: PASS

Per-question verdicts: push landed on the expected base (pass); ancestry
exact with 0 intermediates (pass); manifest hash and scope exact (pass);
32/32 remote blobs byte-identical to the approved local candidate (pass);
no missing/mismatched/unexpected paths (pass); main unchanged (pass); no
workflow modification and no deployment (pass). New-vs-local full-tree
equality is established transitively from complete measured sets
(local = manifest = remote for the 32; workflows equal; all other 354 files
unchanged base→new; local-vs-base diff contains only those 35 paths); a
direct new-vs-local traversal was **not measured** (GitHub MCP 429 in the
executing chat after its complete base→new compare).

## 9. Operator S1 guard patch: CLEARED for manual application

- Patch: `track-g/operator-s1-guard-patch.diff`, SHA-256
  `6ee91ca24739f154d6f5dfdd1756238455ea86ec228cfcff6553252deaf81045`.
- `git apply --check` on the base S1 file: pass (isolated copy; repo
  untouched by this verification).
- S1 blob `bfff8468cf40e57e7783cffe7745ec8e1eb88c1a` →
  `3351624a7dd94eb98603381e59da7aa613d6896f` (reproduced exactly).
- DB collection re-measured at 247 (executing chat fresh checkout).
- Manual sequence (Uzair): fetch, checkout `final-backend-integration`,
  `git pull --ff-only`, confirm HEAD = `e715be2…`, `git apply --check`,
  apply, `git diff --stat` (expect 1 file, +1/−1), verify
  `git hash-object .github/workflows/s1-postgresql-verification.yml` =
  `3351624a…` **before committing** (stop on any difference), commit
  "S1 guard: EXPECTED_DB_TEST_COUNT 239 -> 247 (JI-PROMPT-2026-12-07-06)",
  push, report the new SHA. Then: ancestry/single-file/blob/main/guard
  verification, then Uzair dispatches S1; both PG16 and PG17 legs green =
  -06 CI verification. S1 verification itself is **not measured** yet.

## Unresolved architectural issues — all remain open

1. PERF-06 distributed rate-limiter activation blocker (process-local
   limiter lets multiple workers exceed a source's aggregate rate) — open.
2. Mandatory persistence potentially exceeding the task deadline on large
   boards — open.
3. Deferred enrichment convergence and starvation prevention — open.

None is resolved by the Figma benchmark or by this preservation gate.

## Not done by this verification

Operator patch not applied; S1 not dispatched; Supabase not modified;
extraction not activated; no additional push; no hosted migration,
publication approval, S4 dispatch, frontend work, or deployment.

## Evidence index

- track-a-manifest-local.json — SHA-256
  `e75bd118f1019409e7456519716f5a30a2f8ca35514c8ed90df041946792c8f6`
- track-b-remote-blobs-1-16.json — SHA-256
  `6e70265391c3d863369561a47db7a2747ca853950785866886565d6739244691`
- track-c-remote-blobs-17-32.json — SHA-256
  `28178e4d8e096212e3e212dd20bcecc6d6a695c84521761b938f5d3cd56c644c`
- track-d-ancestry-guard.json — SHA-256
  `486723044319f9df0949eca4e299ea344530a412a566be1f34375b172a967562`
- track-e-tree-compare.json — SHA-256
  `0a2b54ff33834ffb1338d8dd010892c7ddac260eb833eef5ceb1d52bfda54a2b`
- Executing chat: track-g/preservation_result.json — SHA-256
  `fcc6e52b372cbe6bc758adf0ab3961146d4b7fdc382cf9b8fda71fea0e20f4e2`

Skipped/not checked here: S1 CI execution (next gate, after the operator
push), hosted behavior (hosted remains at revision 0021, extraction off,
zero publication approvals — not re-measured in this verification), and the
literal Vercel guard field value (no connector read route). Risk to know:
blob equality proves the pushed bytes are exactly the locally verified
candidate (1659/0 pre-push; 730 targeted fresh-checkout passes); it does
not by itself prove hosted runtime correctness, which the S1 gate and later
hosted benchmark still have to establish.
