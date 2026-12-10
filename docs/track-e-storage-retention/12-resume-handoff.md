# Track E — Resume Handoff (incremental preservation directive, 2026-12-08 02:11 IST)

Updated: 2026-12-08 ~04:35 IST (Phase 2 PASS). This file is the continuously updated resume checkpoint for Track E (JI-PROMPT-2026-12-08-02, approved 01:09 IST, Option A + safeguards S-1…S-6). Decision register: `06-decision-register.md` (same directory).

## State

- **Branch/worktree:** `ji-2026-12-08-02-storage-retention` at `~/workspace/jobindex-q22/repo-ji02-storage/`. HEAD: `652bc22` (checkpoint §42) over `a66c9df` (W1–W17 gate) over `d59d3aa` (W3 P1) over `7e72f1c` (W2 caps) over `11fbeaa`/`03af3e1`/`80c0b99` (W1 0025) over `56ea0e3` (Phase 1). DB collection **302** (guard operator patch cumulative 247→302 at Phase 5).
- **Last verified remote SHA:** E pushes #2+#3 landed `33240db29eaa4f427f11fa5b7527e8f91ae1664b` on branch `ji-2026-12-08-02-storage-retention-e1` (19/19 blobs verified; ancestry `33240db2 → 02780064` (Phase 1A WIP preservation) `→ cad1a35d` (push #1) `→ e17b5633` pin; main `58ba693e…` and final-backend-integration `e17b5633…` unchanged). Preservation snapshot only — not integration-ready, not CI-verified. Deviation: branch `ji-2026-12-08-02-storage-retention` sits empty at main (from_sha-ignoring create_branch) — deletable in GitHub UI.
- **Push queue:** dedicated-branch preservation (no automatic merge into final-backend-integration; §39/§40 merge + register-base reconciliation at coordinated integration). Push #1 landed `cad1a35d…` (4/4 blobs, collection 247). Pushes #2+#3 approved by Uzair 2026-12-08 14:58 IST and landed `33240db2…` (19 files from frozen `652bc22`, 19/19 blobs; expected base `cad1a35d` had advanced by descendant WIP commit `02780064` — snapshot pushed onto it, ancestry preserved). Next: push #4 on Phase 3 pass (base `33240db2`). Cumulative S1 guard operator patch prepared from final integrated collection (E-only now 302; Uzair manual push; workflow files cannot go via GitHub App).

## Completed

- Gate 0 PASS (pin record file 09, SHA `16255bfc…`; RM-19 E read-back 1 passed, cross-checked vs C, no discrepancy).
- Phase 0 PASS (file 10, SHA `6fb94a93…`): anatomy @0024 — 125K 435.15 MiB fail as-generated; marginal 3,400.0 / 2,725.7 REINDEX B/job; fixed-125K 458.9–462.9 MiB estimated; displacement 7,322–8,542 D1 estimated (straddles C draft ceiling 7,700 — U-2 flag sent); PG17 cycle pass; protected-set hardening (DSN-guard 7/7).
- Phase 1 PASS (file 11, SHA `97ea9723…`): S-3 controller + P2 pruning; T-S3-01…08 pass (15 offline + 11 DB); PG16 102 passed, PG17 11 passed; U-09 rehearsal: 19,792/19,792 pruned, invariants identical, reclaim DELETE 0 B / VACUUM 0 B / VACUUM FULL sole return (−11.141 MiB maintained, −33.805 as-generated, reproducing D2 −33.98 within 0.5%); batched timing measured (31 batches, median 428/540 ms; MAX 1000 binds, 2,000 ms target never). Branch HEAD `56ea0e3`; DB collection **258** (guard operator patch 247→258 owed). Flags: `change_event.occurrence_id` unlinking needs Phase 2 ratification; lock-order re-confirmation when P1 joins. Push #2 approval requested (5 files onto `-e1` @ `cad1a35d`).

- Phase 2 PASS (file 13; W1 13a, W2 13b, W3 13c, W5 13d): 0025 landed + parity PG16/17; per-row costs measured (closed_evicted 384.2, quota_deferred 599.7 B/row); **S-2 caps stop-and-report — NOT frozen** (λ=250 equilibrium 87.1 MiB; hard-breach λ≈115/day; U-6 options A–D pending Uzair, A recommended); P1 eviction + promotion + lookup/rejoin pass; change_event P1 decision (capture+delete); W1–W17 gate PASS (+509 accepted U-10b; latency not measured); tests/db 302/302 PG16. Push #3 requested: 17 files +6,313/−42 vs `56ea0e3` onto `-e1` via Track A queue.

## Remaining (approved scope, in order)

1. ~~Phase 1~~, ~~Phase 2~~ done (Phase 2 PASS file 13 `b290271d…`; HEAD `652bc22`; collection 302). Combined push #2+#3 approval requested (19 files vs `547c495` onto `-e1` @ `cad1a35d`); guard operator patch accumulates to 302.
3. Phase 3 executing: Gates A–B (S-1 serializer + reservation ledger; S-4 deferred reconsideration; S-2 pressure operation with U-6 A freeze + growth monitoring). DEP-E-S5 accepted: limiter reservation 9.28 MiB provisional @10k (range 5.2–9.28) in trigger inputs. Gate C joint review **pass with changes** (file 15, `6141d455…`); B5 implemented B's changes locally (`b9ba477`, RLS parity, 16/16 PG16; PG17 + down_revision at integration); Gate C implementation unblocked pending B5 preservation + E cross-system deadlock test (B supplies harness hooks).
4. Phase 4 **executed** (file 21, checkpoint §44): G1/G2/G3/G4/G6/G8/G9 pass; G5 partial (M18-blocked, E-R06 guard raises on freeze); G7 blocked pending Uzair decision (packet 22, E recommends Option 1); G10 prepared (integrated collection 384; re-measure at Phase 5, never sum). E-R01 corrected (marginal 5,519, coverage 1.235–1.914); E-R02 bounded (record cap + overflow accounting; U-6 refinement ratification pending); E-R03 proven (339 frozen); E-R04 bounded O(1); E-R05 hole fixed (persist-time claim validation; G2 23/23 PG16+PG17 vs C1 `0ec4497ed234`, re-run rows X1,X2,X5,X7,C1,C2,C4,C8 if C1 changes); E-R06 guard enforced. Push #4 landed `4bb9b1b0…`; push #5 requested (manifest vs `94a249e`, base `4bb9b1b0`). Resume: branch `ji-2026-12-08-02-storage-retention` HEAD = §44 commit; harnesses PG16 :55436 (pg16-data) / PG17 :55437 (pg17-data) running at Phase 4 close — stop or reuse per checkpoint §43 commands; gatec DBs rebuild via `tests/db/gatec_schema_fixture.py`; full-suite DB `e_p4_final` @0025 on PG16.
5. **Decision-4 closed (2026-12-09, file 24, checkpoint §45).** G7 **pass** (Uzair Option 1 — P1 capture-and-delete permanent policy, not hosted execution; verbatim scope + audit limits in db README). E-R02 **ratified** (8/8 safeguards; durable `fetch_run.deferred_overflow`, migration `0026_fetch_run_deferred_overflow` provisional — recommend slot immediately after 0025, B block +1, central allocation confirms). E-R01 residual **closed** (timeout path writes 0 new rows; charge 1,451 B, capacity 28,906 supersede 930/45,100). Pollution **fixed** (3 root causes; autouse singleton-isolation fixture; victims in-suite green). Gate C 23/23 PG16+PG17 vs preserved B14 `4bf5cd04` (deadlock delta 0). Post-integration proof at rebased HEAD: collection **391**; PG17 affected 112/0; Gate C 23/23 both engines (fixture chains B 0026 on E 0026, `d4033fb`); PG16 final consecutive pair 368/368 + 368/368 (file 24 §7). Commits over `cd69059`: `de79556`, `d479c02`, `f58960c`, `e58bcc7`, `ac5650d`, `d4033fb`, `6e2da04`, §45 commit `875b482`. Push #5 landed `0d278116`; push #6 manifest `/tmp/d4-push6-manifest.txt` prepared, **not pushed** (queue + blob verification per JI-PROMPT-2026-12-09-01). G5/M18 partial; hosted quota + W1–W17 latency not measured. Resume: read file 24 + §45; fresh DBs via `/tmp/d4_build_dbs.py` (explicit 0024→0025→0026).
6. Phase 5 **prepared** (file 25, `25-phase5-preparation.md` — the Phase 5 execution procedure; read it before assembling): integration candidate assembly sequence (E→B→D→F→C consumption, checkpoint §37→§45 merge with §39 B/C collision resolution, register merge on `db3c325f…`, shared-file ownership), migration central allocation after 0025 (B 0026–0030 contiguous, D/F/C renumbered; explicit-revision PG16+PG17 chain verification; RLS/revoke parity checklist), Gate C rewiring to integrated B code + S1 inclusion decision, collection re-measure (E-only 384 measured at `cd69059`; integrated count not measured until freeze) + cumulative operator patch (guard + SEC-14 + WS-A, Uzair manual push), verification gates V1–V10 ending in Uzair's S1 dispatch, G5/M18 consumption path (eight-field set → E-R06 guard → trigger freeze), limits register L1–L16, resume commands. E HEAD `cd69059`; push #5 landed `0d278116` on `-e1` (re-verify remote HEAD at assembly). Hosted adoption stays a separate prompt (fresh 0021 backup + clone rehearsal); hosted quota + W1–W17 latency not measured.

## Dependencies / approvals

- Migration order: 0025 = E (landed locally, Phase 2); C skill schema next (U-2 D-2 Option A accepted 02:15 IST — Gate 3 D-2 blocker removed); B limiter migration after 0025 (U-3 Gate 1B approved Option 1A); D waves one coverage migration each (Wave 1a complete locally, 0026 provisional); F M-F1/M-F2 after 0025 (-06 approved, Phase 2 complete locally).
- Ingestion order: -02 lookup → -01 staged persistence → -05 hook → -03. B enrichment contract draft at Gate 1B (DEP-E-I6), state cost Gate 2B (DEP-E-S5). C M18 handoff replaces interim reserve 174–182 B/job + 3–6 MiB.
- U-6 **resolved — Option A approved 2026-12-08 14:58 IST**: soft 24 MiB / hard 40 MiB frozen; early policy review at measured λ̂ ≥100/day; 3-year horizon stands; Option D field-shedding complementary only (B/C rejected). Binding: monitor realized growth + projected time-to-thresholds; hard-cap eviction pause preserved; never auto-delete unexpired `closed_evicted`; distinguish physically reclaimed vs reusable PG space; λ≈115/day is a measured-cost scenario, not hosted traffic. Phase 3 constant freeze proceeds (B Gate 2B / C M18 constants remain gated).
- Prohibited without separate approvals: hosted migrations/adoption, extraction activation, publication, frontend, deployment, main changes. Hosted stays 0021/152 jobs/extraction off.

## Integration-time reconciliation (coordinator detail, recorded 02:28 IST)

When dedicated branches integrate into final-backend-integration: checkpoint appends merge §39 (B) then §40 (E) in that order; register base = B's blob `db3c325f…` (PERF-06/07/08 status updates must survive); E adds only its own register entries on top. E push #1 already landed on `ji-2026-12-08-02-storage-retention-e1` @ `cad1a35d…` — integration consumes it from there; DB collection at E#1 = 247, guard delta none. Track A -07 landed `e736244cd1c46cf570d9f66b848a501a354838b3` on `track-a/perf-closure-docs-2026-12-08` (7/7 blobs; checkpoint `189ecd65…` = §37 base; Track A stopped permanently). Track B B1 landed `0ccba1712c347e5811c43dfe06d0e97d4a98e5a1` on `track-b/gate1b-b1-2026-12-08` (checkpoint `ada31f18…`, register `db3c325f…`). final-backend-integration still `e17b5633…`.

## Resume instructions (new session)

1. Read `06-decision-register.md` + this file; check branch HEAD and Track A queue state (ask TRACk A chat for landed E push SHAs).
2. Harnesses: PG16 `~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/harness/pg16-fresh` port 55436 (socket `/tmp/tracke-pg16-run` — recreate dir after VM replacement); PG17 `harness/pg17-fresh` port 55437. Both left stopped; start commands in files 07/08. Never write to sibling clusters (55432/55433/55434/55440/55441) or `pg16-data`/`pg17-data`.
3. Mandatory skills before implementation: @ponytail, @karpathy-guidelines, @supabase, @supabase_postgres_best_practices (read SKILL.md files under ~/workspace/custom-skills/).
4. Pushes only via Track A queue (push-files raw bytes, blob-equality hard stop, explicit staging, never `git add -A`); workflow guard changes via operator patch.
5. Evidence labels: pass/fail/partial/estimated/not measured/blocked on every claim; read back state before claiming it.

## Addendum 2026-12-09 18:07 IST (Decisions 1–5; file 28)

- E HEAD `ffd88d7` (§48) over `875b482` (§45). Push #6 (19 files,
  `875b482`): first card expired unanswered (nothing landed);
  re-issue approved (Decision 1), executing in parallel — read back
  `-e1` HEAD before relying on it. Push #7 candidate prepared
  (6 files, `875b482..ffd88d7`, manifest SHA-256 `82270549…`,
  collection 393 re-measured; file 28 §4) — base = push #6 landed
  SHA once known; do not issue before that read-back.
- E-R07 verified on both engines (PG16 §46; PG17 57/57 §48).
- Decisions recorded: S11+2-epoch approved (D-E-23; C owes
  2-epoch compatibility verification + Gate 5 set); staging
  envelope ≤3 boards global byte-aware (D-E-24; B-owned); G5
  eight-criteria completion incl. W1 251 B/job warning + E-R01
  re-proof (D-E-25). G5 partial; E-R06 guard armed.
- Phase 5 procedure: file 25 (refreshed §0/§2/§6; C S11 schema
  sequencing in §2.2). PG17 harness binaries now at
  `~/workspace/pg17root` (VM replacement removed
  `/usr/lib/postgresql/17`); start via pg17root `pg_ctl`, socket
  `/tmp/tracke-pg17-run`, port 55437. Collection scope note:
  393 requires `PYTHONPATH=$PWD:$PWD/src` (file 28 §4).

## Addendum 2026-12-09 late (checkpoint §§49–54; push #10 preparation, file 37)

- E local HEAD at this addendum: §54 commit `2b0d535` + §52 commit
  `92d48ed` on top (log order: `92d48ed` §52 over `2b0d535` §54 over
  `0a0a743`/`270729c` §53 over `9b0150d`/`4fa63f9` §52 code over
  `b1fc261` §51 over `0f30d51` §50), plus push #10 preparation commits
  (D-E-32 renumber + docs sync + file 37). Read back `git log` before
  relying on any HEAD named here.
- Preservation: push #8 landed `366dcee4…` (39/39 blobs, docs package);
  push #9 landed `c3da2222…` (12/12 blobs, manifest `4bd73f06…`, local
  `0f30d51`). Remote `-e1` HEAD re-verified `c3da2222…` via
  `call-read-tool list_commits` in push #10 preparation (file 37).
  Push #10 is **prepared, not pushed** — one consolidated batch onto
  base `c3da2222…`, approval pending Uzair (Decision 6). No pending
  approval cards at preparation (`permissions.list_pending` empty;
  register checked).
- §51 (D-E-29, file 33): E-R09 capacity reconciliation executed —
  F_base byte-exact (REINDEX 9,846,755 B / as-gen 31,297,431 B) was
  omitted in files 30/32; VA REINDEX capacity corrected 108,601 →
  105,219 (pre-reserve scenario, not guaranteed sustainable capacity);
  one authoritative equation (file 33 §2.4). E-R08/E-R10 registered.
- §52 (D-E-31, file 34): VA final consumed — G5 criteria 2+4 **pass**
  (disposable; Gate 5 realized density remains final authority);
  planning re-base 233 → 189 B/job. E-R01 re-proof **pass with
  correction #2** (VA skill-population transient 2,404 B/job charged;
  marginal 7,934; PG17 raw 1.533 / PG16 r2 raw 1.343; drift read as
  positive-drift ≤1 MiB, confirmation owed at freeze). Integration
  seam: skill eligibility must clear inside the persist transaction
  (DEP-E-I7 hook in-txn; C notified).
- §53 (D-E-30, file 35): E-R08 Option (a) E side **pass** (disposable
  PG16+PG17; `storage_footprint_snapshot`, atomic
  reserve/revalidate/release, lone cap = usable headroom to 340 MiB).
  B49 alignment reported complete by Track B (`6cb9e30`; B-side suites
  41/41 PG16, 33/33 PG17 spot — B-reported, not E-re-measured);
  E-R08 closes at integration + E-R10. Cadence alignment owed:
  120 s lone staleness bound vs 300 s reconcile cadence.
- §54 (D-E-32, file 36; renumbered from D-E-30 as cited in `2b0d535`):
  retained change_event measured (363.2 B/event; m_event central
  2,143 B/job) — **stop-and-report capacity correction: 60,631 central,
  55,655 with T_tomb 24 MiB reserve**; 105,219 superseded as planning
  capacity. Maintenance: per-index REINDEX CONCURRENTLY W≈15 MiB,
  trigger 348 MiB; VACUUM FULL `job` fails near budget. Uzair
  change_event policy decision pending (accept 55,655 / authorize
  policy review / defer to hosted telemetry).
- §55 (D-E-33, file 38): `refresh_lone_footprint` implemented +
  verified PG16.16+PG17.12 @0026 (lone file 8/8 both engines;
  collection **401**) — B55 cadence resolution, 120 s bound
  unchanged, coalesced genuine re-measurement, fail-closed
  missing/timeout; E-R08 cadence residual closed E-side.
  Prefix-index term recorded (39.3 B/job synthetic, 100 bound;
  backfill transient ~435 B/job batched in maintenance
  accounting): planning posture **54,574** (estimated;
  supersedes 55,655; file 36 §3.3). PG16.16 binaries restored
  to `~/workspace/pg16root` (VM replacement removed
  /usr/lib/postgresql again). Rides push #11.
- §56 (D-E-34, file 39): Gate-3a storage consumption —
  C migrated-schema fixed 0.719/0.727 MiB pass, marginal
  170.72 @W1 pass (margin 29.28 B/job), displacement pass
  all; capacity recompute **54,741** (estimated; +167 vs
  54,574 — skill term 3.3% of denominator, change_event
  decision dominant); charge 189 retained (charge-floor
  54,547, improvement = headroom); seam X1–X14 40/40 on
  migrated schema (Gate 3c real-path re-proof owed).
  G5 partial; criteria 2+4 strengthened. Rides push #11.
- G5 remains **partial**; E-R06 armed; no constants frozen. Freeze
  blockers: Uzair change_event policy decision, E-R08 integrated
  verification, E-R10, Gate 5 realized density, integrated chain +
  Gate C rewiring + S1 (Phase 5, file 25), drift-interpretation
  confirmation. Collection **401** (milestone reference; Phase 5
  re-measures, never sums). Hosted untouched (0021, 152 jobs,
  extraction off); hosted quota/latency not measured.
- Resume: read file 37 (push #10 package) → on Uzair approval execute
  push #10 (one push-files card, verify_tree.py 100%) → E-R10
  integrated run at Phase 5 assembly → freeze only if every binding
  criterion passes.
- §57 (2026-12-10, file 40, D-E-35): §§55–56 accepted by Uzair
  (refresh verified; Gate 3a set; planning 54,741 central /
  54,547 charge-basis, neither guaranteed). Safeguards verified
  PG16+PG17 (22/22 each engine incl. lone+admission; units
  25/25; collection **405**): separate full-reconcile clock
  (3600 s bound; refreshes cannot postpone pressure/pruning/
  decomposition; fail-closed at bound), epoch-reset
  conservation (charges carried exactly once; crash-expired
  bytes return once), combined-operations ledger (backfill→
  usable, maintenance W→hard; jointly-over-budget defers).
  E-R10 named checks S1–S3 in file 25 §6.5. Change-event
  policy review executed (analysis only): lossless 59–60k /
  bounded 61–66k / time 65–72k / compaction 69–72k / hybrid
  ≈75.9k central (estimated); recommendation lossless-first
  then hybrid decision; destructive implementation NOT
  authorized. Positive-drift ≤1 MiB interpretation accepted
  (freeze blocker removed). Remaining freeze blockers: Uzair
  policy decision, E-R08 integration, E-R10, Gate 5,
  integrated chain+S1. Rides push #11.
- §58 (2026-12-10, file 42, D-E-36): E2 change-event optimization —
  consumer audit pass (write-only audit store); lossless 0027 index
  diet 275.1 vs 313.1 B/event (−12.1%, measured PG16+PG17, recon
  100%/100%); m_event central 2,143→1,884; capacity **57,649** central
  estimated (low 76,061 / high 32,654); E-R11 generic↔Greenhouse
  emission parity fixed (sensitivity 53,464 @e_upd 1.9, estimated);
  destructive policies priced as packets only, not adopted;
  collection **407**. Eviction timing flake root-caused
  (baseline-reproduced; S1 timing authority).
- §59 (2026-12-10, file 44, D-E-37): B64 defect -09 confirmed+fixed —
  resident excludes staging bytes at measurement source (counted once
  via charges); legacy no-marker fail-closed; no-wedge 60k→100k
  verified PG16+PG17; collection **409**. B64 measurements recorded
  as E-R10 inputs (file 25 §6.5).
- §60 (2026-12-10, file 45, D-E-38): B73 SUSET mirror — four
  `SET LOCAL deadlock_timeout` sites removed, 40P01 classified;
  verified non-superuser PG16+PG17; collection **412**. B final
  candidate `3492041` (= remote `2fbe7437…`) recorded for re-base.
- §61 (2026-12-10, files 46/47): final overnight report — verdict
  **IMPLEMENTATION COMPLETE / INTEGRATION PENDING**; push #13
  refreshed to 116 files (supersedes `b05aa758…`), remote base
  `365b6e74…` re-verified, no card issued. Resume: on Uzair approval
  execute push #13 (one push-files card, verify_tree.py 100%) → on
  candidate go-ahead assemble E→B→D→F→C (allocation B 0027–0035 →
  E diet 0036 → D 0037 → F 0038–0041 → C 0042–0043) → E3/E4/E5/E8 →
  G5 freeze only if every binding criterion passes. G5 partial;
  E-R06 armed; hosted untouched (0021, 152 jobs, extraction off).
