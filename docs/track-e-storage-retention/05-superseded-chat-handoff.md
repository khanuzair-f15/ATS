# 05 — Superseded Chat Handoff (ee70065d → Track E 94ebb96b)

**From:** chat `ee70065d-5742-40e9-a9ba-eabf4b0ca516` (formerly "Database Storage Management & Dynamic Job Retention", now "Superseded — Storage history (Track E authoritative)")
**To:** Track E chat `94ebb96b-f990-4e98-bccf-441724a32d21` — single authoritative storage home per Uzair's consolidation decision, 2026-12-08 01:11 IST
**Written:** 2026-12-08 ~01:16 IST

## Supersession record

- This chat's storage approval options are **superseded and must not be used for any further approval**. That includes the pre-amendment options, the amended Option A/B/C options, and the S1-dispatch options ("Dispatch S1 for me via the browser" / "I'll dispatch S1 myself") presented at 01:14 IST — the dispatch choice now belongs to Track E.
- Uzair's 01:09 IST approval of **JI-PROMPT-2026-12-08-02 as amended** (Option A, -02 schema landing first, U-10a–e defaults accepted, P2 bundled with U-09, safeguards 1–6) is **preserved exactly and transferred to Track E**. It is not re-requested here, and consolidation is not additional implementation authorization.
- **Gate 0 remains mandatory.** No implementation has begun in this chat, and none begins anywhere until the post-operator SHA `e17b5633cc5d720f7e91a4737274c40c62271520` is pinned with fresh S1 PostgreSQL 16/17 green.
- All future storage decisions route to Track E (94ebb96b). This chat is historical evidence only. Nothing was deleted.

## Preparation started after the 01:09 approval (this chat)

All of it schema-free preparation inside the approved prompt; no implementation code.

1. **Skill invocation (pass):** @ponytail, @karpathy-guidelines, @supabase, @supabase_postgres_best_practices all available and read in full before any work; @evidence_labelled_engineering_reports and @integrated_state_verification read earlier in this chat.
2. **Gate 0 readbacks (pass / not measured):** GitHub connected status verified; `list_commits` read-back confirmed remote `final-backend-integration` head = `e17b5633…` with ancestry through `e715be2…`; operator-S1 watch state read (phase `verified_awaiting_s1_run`, `s1_run_id: null` at its 01:06 IST check); S1 workflow triggers read from the local file (push/PR to `main` + `workflow_dispatch` only — the operator push therefore did not auto-run S1; fresh S1 at `e17b5633…` is **not measured**). Local repo `repo-integration` verified clean at `42d1d16`, single worktree, migrations head `0024_s7_coverage`.
3. **Approval recording (pass):** §8 appended to the prompt record; evidence directory and execution checkpoint created (files below); MEMORY.md updated with the approval (the storage-home sentence this chat wrote was superseded minutes later by the 01:11 consolidation record — current MEMORY.md carries the supersession).
4. **Four parallel workstreams spawned** (status at writing: all **running**, deliverables not yet written; completions hand off to this chat and will be forwarded to Track E with an appended status update to this note):

| ID | Workstream | Owned deliverable | Status |
|---|---|---|---|
| A | Gate 0 verification (pin candidate read-backs, migration lineage single-head check, DB collection 247 re-measure attempt, S1 status, draft pin record) | `evidence/storage-retention-2026-12-08/gate0/GATE0_VERIFICATION.md` + `gate0/README.md` | running |
| B | Safeguards design S-1…S-5 (concurrency-safe admission accounting, tombstone sub-budget, adaptive batch sizing, deferred reconsideration, tombstone kinds) with test obligations | `evidence/storage-retention-2026-12-08/safeguards/SAFEGUARDS_DESIGN.md` + `safeguards/README.md` | running |
| C | Cross-track coordination S-6 (migration reservation 0025 = -02, shared ingestion sequencing, preservation-push queue, capacity restatement on 174–182 B/job + 3–6 MiB) | `evidence/storage-retention-2026-12-08/coordination/CROSS_TRACK_COORDINATION.md` + `coordination/README.md` | running |
| D | Codebase touchpoint map (file:line) + disposable PG16 harness readiness + worktree plan | `evidence/storage-retention-2026-12-08/codebase-map/CODEBASE_MAP.md` + `codebase-map/README.md` | running |

Overlap note for Track E synthesis (06): A overlaps consolidation file 02 (Gate 0, already delivered) but adds the collection re-measure attempt, lineage chain check and draft pin record; C overlaps 03 (B/C dependencies); B and D are inputs to 04/06. Track E's S4 workstream already records A–D as running — consume their deliverables rather than re-dispatching duplicates. Briefs for A–D are preserved in this chat's transcript (spawned 01:14 IST).

## Files created or modified by this chat (after 01:09 approval)

| File | Change | SHA-256 / note |
|---|---|---|
| `workspace/goals/jobindex-q22-q23-cloud-experiments/files/jobindex-storage-retention-review-2026-12-08.md` | Modified: §8 approval record appended (149 lines total) | `b71b040832acb521a36753306cff7d59e6fe6d895c467396701526ef1b49026a` |
| `workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/README.md` | Created | evidence-dir rules |
| `workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/EXECUTION_CHECKPOINT.md` | Created | `636f2105463fa408da7d4c89bf8dea4b9f1714ac5cf83e6d05ac82a4d026a493` |
| `~/MEMORY.md` | Modified (3 edits: -02 approval registry entry, storage-home settlement since superseded by 01:11 record, awaiting-approval sentence corrected) | current file carries the 01:11 supersession |
| This chat's title | Renamed by this chat to the Track E title, then renamed by Track E to "Superseded — Storage history (Track E authoritative)" | title only |
| This chat's todo list | Created (chat-local working list) | superseded by this handoff |

Read-only actions (no state changed): GitHub `status` + `list_commits`; watch `state.json` read; `repo-integration` git log/status/worktree list; S1 workflow file read; sibling chat reads (94ebb96b, 90690af1).

## Explicitly not started (evidence-labelled)

- Implementation code: **not started** — repo-integration working tree clean at `42d1d16` (verified by `git status --porcelain`, empty).
- Branch/worktree creation: **not started** — `git worktree list` shows only the main worktree.
- Migration 0025 or any schema file: **not started**.
- Database mutations of any kind: **none** — no disposable DB created, dropped, or written by this chat; protected DBs untouched.
- GitHub writes: **none** — no push, no workflow dispatch, no PR. S1 dispatch: **not measured** (not dispatched from this chat; decision transferred to Track E).
- Hosted Supabase/Vercel: **untouched** — no access attempted; hosted quota accounting remains **not measured**.
- Phase 1–5 work: **blocked** behind Gate 0, exactly as approved.

## Unresolved items transferred to Track E

1. **Gate 0 / S1 dispatch (blocked):** fresh S1 PG16/17 at `e17b5633…` — dispatch owner Uzair (Track E file 02 records the owner split; Muse has no Actions dispatch/read route via the GitHub MCP tools). Pin record blocked until both legs green + RM-19 regression at pin (Track C owns RM-19).
2. **Workstreams A–D completions:** in flight from this chat; deliverables land in `workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/` and will be forwarded to Track E as they return.
3. **Phase 0–5 execution:** anatomy re-run at 0024, P2+U-09, tombstone 0025+P1+lookup+W1–W17, admission Gates A–B (Gate C after -01 limiter disposition), verification gate, preservation push — all blocked behind Gate 0, in that order.
4. **Later-phase not-measured items:** W1–W17 equivalence after +509 promotion change; closure lifecycle with real `fetch_run` fixtures; batched-eviction timing; hosted quota accounting (WAL/backup counting); λ/L inflow parameters.
5. **Cross-track dependencies:** D-2 tolerance bands (proposed in -05 Gate 1, Gate 3 waits Uzair acceptance; -02 capacities state band status); -01 limiter disposition gates admission Gate C; -03/-04 schema reservations through the S-6 record.

## Routing

Future storage decisions, approvals and execution reports belong in Track E (94ebb96b). This chat retains its transcript and the evidence files above as history. If workstream A–D completions arrive here, they will be forwarded to Track E and this note appended — no new storage work will be started from this chat.

## Status update — Workstream A complete (2026-12-08 01:19 IST)

Workstream A (Gate 0 verification) returned. Deliverables verified by read-back: `evidence/storage-retention-2026-12-08/gate0/GATE0_VERIFICATION.md` (134 lines, SHA-256 `3d02f10f0d3f7268b280227486fcdd49b69ac4a0efa923cce18aa002ac0d452c`) and `gate0/README.md` (SHA-256 `83048185cef23be03fe83f5f284f3277c55ce15e066c235475e283a637c061ea`). Only those two files were modified by the workstream.

**Gate 0 verdict: partial — not passed** (unchanged). Per-question: Q1 pin identity/ancestry **pass** (`e17b5633 → e715be2 → c9fe125 → fb0bc62 → 9889359e`, 0 intermediates; per-file stats rest on the operator verification's full-tree compare because `get_commit` is outside the reviewed read-only tool set); Q2 S1 blob `3351624a…` + guard 247 **pass**; Q3 `main` `58ba693e…` **pass**; Q4 migrations at pin **pass** (24 files 0001–0024, head `0024_s7_coverage`, local 24/24 blobs identical to remote); Q5 lineage **pass (accepted lineage)** with raw fact stated — the Alembic graph has two terminal revisions (0024 plus retired 0018, never applied; explicit revision selection required, so 0025 must chain `down_revision="0024_s7_coverage"` and bare `upgrade head` assumptions are unsafe); Q6 DB collection **pass, 247** re-measured at pin content (first run recorded as fail — venv resolves to old `repo/src`, an identity failure; second run with pinned `PYTHONPATH`: 247 collected, 0 errors); Q7 fresh S1 **not measured** (watch `verified_awaiting_s1_run`, no run record, no Actions listing route via GitHub MCP; prior green at `c9fe125`/guard 239 does not transfer — the -06 code + 8 net new DB tests have never run in CI); Q8 hosted untouched **pass** on deployments (0 for both SHAs), Vercel guard field value **not measured**, hosted DB cited from §35 only.

Draft pin record is in the verification file, marked NOT ESTABLISHED. Single remaining blocker unchanged: Uzair dispatches S1 at `e17b5633…`; both legs green establishes the pin. Risk noted by the workstream: a red S1 leg is a live possibility (CI-unmeasured code at this SHA) and would move the pin to a correction SHA, re-opening Q1–Q6.

Workstreams B, C, D remain running at this update; their completions will be appended here and forwarded to Track E the same way.

## Status update — Workstream C complete (2026-12-08 01:20 IST)

Workstream C (S-6 cross-track coordination) returned. Deliverables verified by read-back: `evidence/storage-retention-2026-12-08/coordination/CROSS_TRACK_COORDINATION.md` (172 lines, SHA-256 `da0ac86589ee905f1afb6de413b34226cc1d0f1521e718ac6a1cf67338fd6026`) and `coordination/README.md` (SHA-256 `0fa907294b2b7b6e1b95ecb044b4360ca9cad3cbaf9548f967a4fdcb8d93aa76`). Record only — no code, pushes or DB changes.

Key results: **migration reservation** — 0025 = -02 storage schema (single migration: tombstone kinds with kind constraints, S-1 admission reservation ledger, size-cache + S-2 sub-budget state; `down_revision 0024_s7_coverage`); -05 skill schema next (0026 if nothing intervenes; Gate 3 additionally waits for Uzair's D-2 band acceptance); -01 conditional on Gate 1B picking a schema-bearing mechanism; **-03 correction** — each connector wave needs a coverage data migration (0023/0024 pattern, verified from the migration files), understated as "none" in the dependency register; -04 needs no local migration (post-0024 hosted pack extension is its dependency). **Ingestion sequencing:** -02 tombstone lookup+promotion+eviction → -01 staged persistence/fencing → -05 extraction hook (M24 matrix first) → -03 waves; promotion→skill-recompute integration owned by Track C. **Push queue:** serialized snapshots onto actual head, next push only on an S1-green head, one cumulative S1-guard operator patch per cycle, checkpoint sections from §37. **Capacity restatement (estimated, arithmetic shown):** fixed-125K 435.56 MiB measured → 454.75 (161 basis) → **459.3–463.3 MiB** (174–182 B/job + 3–6 MiB); 161 under-reserves by 4.5–8.5 MiB; marginal capacities @340 usable fall by 6,200–14,700 jobs by regime; D1 ~4,850 reproduced (4,844, **pass**), corrected D1 displacement 6,000–7,100; D-2 bands not yet proposed. **Conflicts:** 9 coordinator-resolvable (register refresh R-1 is a hard prerequisite before 0025 authoring, E-coordinator-owned) and 6 Uzair decisions (U-1 S1 dispatch — Gate 0 still **partial**, S1 **not measured**; U-2 D-2 bands; U-3 Gate 1B mechanism; U-4 -03/-04 approvals; U-5 Gate 6a push approval; U-6 horizon-shortening under tombstone pressure).

Workstreams B and D remain in flight at this update (their deliverable files have begun appearing under `safeguards/` and `codebase-map/`; status will be appended on their handoffs, not on file appearance alone).

## Status update — Workstream D complete (2026-12-08 01:21 IST)

Workstream D (codebase touchpoint map + harness readiness) returned. Deliverables verified by read-back: `evidence/storage-retention-2026-12-08/codebase-map/CODEBASE_MAP.md` (271 lines, SHA-256 `eaa8e0896e1ef090e3490187a5bce184b69e0b3b08f282e1e35c0727c5e8b670`) and `codebase-map/README.md` (SHA-256 `7a41a57f3ffddb65b04a0b5b7cdadf8e330ddbc180042270b2bc0bca51b059f2`). Repo re-verified untouched: clean tree at `42d1d16`, no branch/worktree/DB changes.

Key results: touchpoint map **pass** (all phases located with file:line refs; queue/log/rate-limit tables are raw-SQL-only; `retry_task` is the existing deferral mechanism Gate C reuses; tombstone lookup lands at both ingestion paths' unknown-identity inserts via one shared helper; `_assign_dedup` skips CLOSED jobs so tombstone pre-attach remains required for deterministic rejoin). Track D2 §3 procedure claims vs `15754f5` all **pass** — -06 changed no models/migrations. Disposable harness **blocked** right now: PostgreSQL binaries absent in the current VM (port 55432 refused; data dirs persist) — Phase 0 must reinstall PG16 (S1 PGDG pattern) and restart before any DB evidence; live database list **not measured**. Venv **pass**; collection re-measured 247 (collect-only). Worktree plan: branch `ji-2026-12-08-02-storage-retention` off pin `e17b5633…` at `~/workspace/jobindex-q22/repo-ji02-storage/` after Gate 0; collision check **pass**. W1–W17 location **partial** (no single suite: offline validators + `CAPACITY_AND_PERFORMANCE.md §7`, scaled via S4; Phase 2 gate must define the rerun concretely, S4 dispatch needs its own approval). Risks flagged: `q26_deployment_125k` missing from conftest's protected-DSN set (add before any write test); `db/ingestion.py` four-track collision file (keep -02 footprint ~5 lines/path via new `db/retention.py`); deferred triggers fire at COMMIT (S-3 must measure commit-time cost; tests use `db_session_commit`); Gate B counting must stay outside `load_existing`'s FOR UPDATE window; `migrations/README.md` + `db/README.md` stale, update in same changeset. @supabase platform skill not invoked in this read-only mapping — implementation phases must invoke it.

Workstream B (safeguards design) remains in flight at this update.

## Status update — Workstream B complete; A–D all delivered (2026-12-08 01:24 IST)

Workstream B (safeguards design S-1…S-5) returned — the last of the four. Deliverables verified by read-back: `evidence/storage-retention-2026-12-08/safeguards/SAFEGUARDS_DESIGN.md` (1,184 lines, SHA-256 `0eb9ea0f29d8c64c78b57dd02d3ac7cea950b2eb418b5ffe038dd1017f3db7c2`) and `safeguards/README.md` (SHA-256 `f580ad5ca2152303bb4cb40c66bdd6bfc2c26912dd81fc93f88cafa5cfad7b1b`). Design only: no code, migration or DB mutation; repo re-verified clean at `42d1d16`. All four mandatory skills plus the 8 named Postgres references were read; none unavailable.

Key design decisions: shared single 0025 storage-owned migration (5 tables + 3 `fetch_run` counters, RLS/revoke posture mirroring 0021/0022) with a global 8-position lock ordering and no session-level state (NullPool-safe). **S-1:** singleton `storage_budget_state` serializer + `storage_admission_reservation` ledger with epochs; reserve → fenced persist true-up → post-commit delta micro-transaction; estimation ≈3,624 B/new posting (estimated, from measured marginals ×1.25 + churn allowance); fail-closed on stale accounting (>900 s), drift >1 MiB or lock timeout (defers new postings, never blocks closures); ~5-min reconciliation (≤2 MiB silent, >8 MiB review + recalibration); cache-only Gate A rejected with ~173 MiB estimated overshoot. **S-2:** sub-budget 24 MiB soft / 40 MiB hard (287 B/row measured); five pressure bands; automatic responses limited to staged field-shedding and admission tightening; horizon shortening reported-before-adoption; hard cap pauses eviction — unexpired `closed_evicted` rows never deleted. **S-3:** duration/lock controller (init 50, bounds [25,1000], 2 s/batch target, halve on contention, grow ×1.5 after 2 clean batches, EWMA stop rule for the 20 s budget); keyset cursor advanced atomically per batch; `SKIP LOCKED` with eligibility re-checked under lock. **S-4:** `deferred → admitted | expired`; admission only on re-presentation; quota-freeing triggers pull `next_due_at` forward; oldest-first within source with quota-bounded cross-source fairness (strict global FIFO explicitly not claimed); vanish expiry needs complete-listing absence + max(72 h, 2× refresh); exactly-once via `job_origin_identity` + fenced transition. **S-5:** two-row model, PK `(origin_source_id, origin_external_id, kind)`, kind-conditional named CHECKs, partial indexes, 9 enumerated never-conflate queries, per-kind horizons (3 y vs 30 d estimated). **41 named tests** (T-S1-01…10, T-S2-01…06, T-S3-01…08, T-S4-01…09, T-S5-01…08) mapped to Phases 1–4; §9 is the 0025 migration checklist. Flagged: `job_first_seen_guard` interaction must be re-read/tested in Phase 2; estimated constants are Phase 2/3 calibration gates, not acceptance values; 3-year tombstone horizon is unaffordable at λ ≥ 500/day inside 400 MiB (estimated) — S-2 surfaces this early for a review decision (cf. coordination U-6).

Observed, not created by this chat's workstreams: `evidence/storage-retention-2026-12-08/harness/pg16-fresh/` was initialized at 2026-12-07T19:52Z (fresh PG16 cluster, server reached ready-to-accept-connections) — consistent with Track E Phase 0 harness preparation answering workstream D's "binaries absent" finding. This chat did not create, start or modify it.

## Close-out

All four post-approval workstreams from this chat (A Gate 0 verification, B safeguards design, C cross-track coordination, D codebase map) are complete, verified by read-back, appended above and forwarded to Track E. Nothing from this chat remains in flight. Gate 0 remains **partial — not passed** (fresh S1 at `e17b5633…` **not measured**; dispatch is Uzair's action, owned in Track E). No implementation code, branch, migration, database mutation, GitHub write or dispatch was started by this chat at any point. This handoff (05) is complete; the consolidated decision register (06) and all further storage work belong to Track E (94ebb96b).

## Gate 0 PASS update — baseline pin established (2026-12-08 01:34 IST)

Supersedes the close-out line "Gate 0 remains partial". Uzair reported S1 #65 success in this chat at 01:34 IST and directed verification, pin establishment, shared-checkpoint update and resumption of authorized workstreams. Verified from primary evidence (no duplicate dispatch):

- **Run:** 47900828363 (#65), `workflow_dispatch` by khanuzair-f15, attempt 1, overall Success, 16m 22s — https://github.com/khanuzair-f15/ATS/actions/runs/47900828363
- **Tested SHA / remote HEAD:** `e17b5633cc5d720f7e91a4737274c40c62271520`; live `list_commits` re-read 01:35 IST confirms head `e17b5633…`, parent `e715be2…`, unmoved — **pass**
- **PG16 job 146914029370 / PG17 job 146914029174:** both success (11m 42s / 11m 50s) — **pass**
- **Guard 247:** log read-back both legs/passes: "Expected DB test count: 247" → "247 passed" → "total=247 skipped=0 failures=0 errors=0"; Alembic reached `0024_s7_coverage`; Phase 0 gate PASS — **pass**
- **Warnings (2):** identical Node.js 20 deprecation annotations (actions/checkout@v4, actions/setup-python@v5 forced to Node 24), one per job. Disposition: infrastructure notices, no test/migration/guard failure; non-blocking; actions-version bump is a future Track A maintenance item. One pytest SADeprecationWarning per pass recorded as non-blocking maintenance note.
- **RM-19:** pass by collection coverage (regression test inside the 247 passed twice per leg); individual log-line not measured (pytest quiet mode); Track C confirmatory named-test run in flight at pin time.
- **Pin:** authoritative shared baseline = `e17b5633cc5d720f7e91a4737274c40c62271520`, recorded in `evidence/storage-retention-2026-12-08/EXECUTION_CHECKPOINT.md`. Tracks A/B/C have recorded the same pin in their checkpoints; Track E register (06) amendment instructed via Track E chat.

**Resumption:** -02 phases 0–5 unblocked under their own gates (R-1 register refresh before 0025 authoring; D-2 band status in capacity claims; Gate C after -01 disposition). Migration 0025 remains reserved for Track E. Execution resumes in Track E (94ebb96b) per Uzair's 01:34 IST direction; this chat remains historical evidence and starts no implementation. No hosted mutations, extraction activation, frontend, deployment, or chat renames authorized or performed.

## Track E acceptance (2026-12-08 01:37 IST)

Track E confirmed acceptance of the shared baseline pin `e17b5633cc5d720f7e91a4737274c40c62271520` (S1 run 47900828363). Its closeout coordinator is running the explicit RM-19 regression by name at pin content (coordinated with Track C's individual result for cross-check), recording the E pin record, then Phase 0 anatomy at 0024 and onward -02 execution under its gates — migration 0025 reserved for -02, safeguards S-1…S-6 and all authorization boundaries preserved. E-owned registers (06 decision register, cross-track register, track registry, storage execution checkpoint) are being updated to Gate 0 PASS; sibling tracks A/B/C/F notified. For Track D/-03: each connector wave reserves one coverage data migration in landing order (0025 = -02 first); pushes serialize onto S1-green heads. No S1 re-dispatch, no duplicate verification. This chat's coordination role is complete.
