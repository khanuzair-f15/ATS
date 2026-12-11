# docs/track-d — Track D permanent error & defect register

## Purpose

This folder holds the cumulative, permanent Track D error and defect register mandated by JI-PROMPT-2026-12-09-03 §7. Every distinct error, defect, failure, unexpected behaviour or verification gap encountered in Track D execution is recorded here with a permanent ID, an auditable lifecycle, and evidence references. The register is synchronized with the central JobIndex problem register through the Track D coordinator; this folder is the Track D source of truth for connector-scope errors.

## Responsibilities

- Team D-H owns this folder (register creation, seed accuracy, statistics).
- Every Track D team (D-A…D-G) records errors it encounters per the maintenance procedure below; the coordinator merges entries into the register at each milestone.
- The coordinator owns ID allocation, closure decisions, and synchronization with the central problem register and cross-track registers (PERF-*, DEP-*, SEC-* IDs are cross-referenced, never renumbered).

## Files and subfolders

- `ERROR_AND_DEFECT_REGISTER.md` — human-readable register: lifecycle/label definitions, statistics, index table, one full entry per error, change history.
- `error_register.json` — machine-readable twin with identical content (fields: `id`, `title`, `discovered`, `team`, `wave`, `platform`, `component`, `branch`, `commit`, `environment`, `severity`, `priority`, `classification`, `expected`, `actual`, `message`, `reproduction`, `evidence`, `root_cause`, `affected`, `proposed_resolution`, `implemented_resolution`, `fixing_commit`, `regression_test`, `verification`, `status`, `remaining_limitations`, `cross_track`, `closure_justification`, `evidence_label`, `occurrences`, `aliases`).
- `PLATFORM_COVERAGE_MATRIX.md` — authoritative 78-platform coverage matrix (per-platform implementation/fixture/live-listing/live-detail/completeness/persistence/limiter/runtime verdicts, ERR-D linkage, unblock procedures; JI-PROMPT-2026-12-09-03 closure directive §6–7).
- `TEST_COLLECTION_RECONCILIATION.md` — skipped-test ledger and S1 guard collection reconciliation (247 → 277 → 395 → 383 after the ERR-D-2026-187 skip correction; integrated-candidate re-measure procedure).
- `GATE5_CONFORMANCE_PLAN.md` — Step 6 Gate 5 §7 conformance plan (M1–M20 mapping, caps reconciliation, coordinator dispositions R1–R5 = ERR-D-2026-188…192, pending encodings ERR-D-2026-193; §7.2 traces over all 66).
- `FINAL_CLOSURE_REVIEW.md` — consolidated Track D closure review (state verdicts, preservation/cleanup SHAs, register statistics, test results, security and performance limitations, recovery instructions).
- `STEP6_HANDOFF.md` — Step 6 central-integration handoff (landing sequence, gate states G1–G18 + G14b/G14c, PERF harness procedure, migration coordination, D-5 operator patch finalization, S1 dispatch instructions).
- `README.md` — this file.

No subfolders. Evidence artifacts themselves live under `integration/evidence/` in the workspace and are referenced by path from each entry; they are not copied here.

## Interfaces and dependencies

- **Inputs:** slice/probe/re-probe evidence packs, Step 6 packet §3 security register, test-count reconciliation, assignment registry, cross-track notices (B PERF records, F SEC records).
- **Outputs:** statistics for progress reporting (§15 counts), gate inputs for Step 6 (G11/G14b/G14c and PERF reproductions), final-review error chapter (§17 item 5–6).
- **Dependencies:** none at runtime; documentation-only. The JSON twin is consumable by any tooling that needs error statistics without parsing Markdown.

## Configuration and operation

No configuration. Operation is the maintenance procedure below.

### Register-maintenance procedure

1. **Capture:** on encountering any error/failure/gap (including ones fixed immediately), capture sanitized evidence first — never credentials, authorization headers, restricted payloads or personal information.
2. **Check for an existing ID:** search the register (index table / JSON) for the same underlying problem. Repeated occurrences group under the existing permanent ID: increment `occurrences`, append the new evidence reference, and retain prior resolution history. A reappearing closed error is **reopened under its existing ID**.
3. **Allocate:** new problems get the next free `ERR-D-YYYY-NNN` from the coordinator (sequential within the year; never reuse an ID, never renumber).
4. **Record:** fill every schema field. Root cause is stated only when established — otherwise `Unknown` or `Suspected:` with the basis. Pick the evidence label honestly (confirmed / suspected / external restriction / environmental / injected-test / unmeasured risk) and the lifecycle state (DISCOVERED → TRIAGED → INVESTIGATING → FIXED → VERIFIED → CLOSED; or BLOCKED / DEFERRED / EXTERNAL_RESTRICTION / NOT_REPRODUCIBLE / NOT_MEASURED).
5. **Fix + regress:** fix within authorized scope, add a regression test, record the fixing commit and test reference, and set status FIXED until verification evidence supports VERIFIED. CLOSED requires evidence-supported verification plus a closure justification.
6. **Sync both files in the same change:** edit the JSON twin and the Markdown together (or regenerate both from one source). Then run the sync check (below) before handing to the coordinator.
7. **Coordinator merge:** the coordinator reviews the entry against its evidence, updates statistics and the change history, synchronizes cross-references with the central problem register, and preserves the register with the next batched milestone push (100% blob verification via `verify_tree.py`).
8. **Never delete:** resolved errors stay in the register forever. Corrections are supersessions: name the earlier claim, the replacement, and the forcing evidence.

### Sync check

The Markdown and JSON must carry identical ID sets and identical field values. Minimum check before any preservation push:

- JSON parses (`python3 -c "import json; json.load(open('docs/track-d/error_register.json'))"`).
- Every `ERR-D-*` ID in the JSON appears in the Markdown index and entry sections, and vice versa.
- Statistics block in both files matches a recount of the entries.
- Every entry has all schema fields (empty string only where the field is genuinely not yet applicable, e.g. `fixing_commit` before a fix).

Seed generation (2026-12-09) passed this check at 26 entries. Coordinator merge B (2026-12-09) regenerated both files from one data source and re-ran the check at 175 entries: JSON parses, 175 unique IDs, MD index/headings/JSON ID sets equal, all 32 schema fields present and non-empty on every entry, statistics recount matches, MD/JSON status/severity/occurrences identical per entry. Evidence: `integration/evidence/comprehensive-2026-12-09/coordinator-register-merge/`. Final reconciliation (2026-12-09, closure directive §4) re-ran the check at 186 entries with the same pass criteria (sequential IDs 001…186, zero gaps). Evidence: `integration/evidence/comprehensive-2026-12-09/register-reconciliation/`. Skip correction (2026-12-09, closure directive §8) added ERR-D-2026-187 and re-ran the check at 187 entries (sequential IDs 001…187, zero gaps). Evidence: `integration/evidence/comprehensive-2026-12-09/skip-correction/`.

## Testing requirements

- The sync check above runs on every register change.
- Entries claiming FIXED/VERIFIED must reference a regression test that exists in the repo at the cited commit; the coordinator spot-checks references at merge time.
- No test suite executes this folder's contents; correctness is evidence traceability, not code behaviour.

## Known limitations

- Seed entries summarize evidence recorded elsewhere; the register does not re-investigate. Where evidence was partial (e.g. Oracle scale proof, A24 pinning), entries say so with NOT_MEASURED status rather than upgrading claims.
- Cross-track-owned defects (PERF-*, SEC-08) carry D-side reproduction/dependency status only; their root-cause records live with the owning track.
- Statistics are point-in-time (2026-12-10 D-O6 landing update: 206 total; 47 high, 0 critical, 90 medium, 69 low; 42 open (TRIAGED 22 + INVESTIGATING 2 + FIXED 18), 18 fixed-unverified, 75 verified, 6 closed, 0 reopened, 7 deferred, 27 external blockers, 45 not measured, 4 not reproducible) and must be regenerated on every merge. Entries whose stated closure condition was already met at local evidence scope are CLOSED with the evidence cited (ERR-D-2026-005…009, ERR-D-2026-184); every entry whose closure condition names Step 6 integrated/CI/hosted verification remains VERIFIED/FIXED, never CLOSED, until that evidence exists — VERIFIED means verified locally unless the entry states a stronger scope.

## Relevant permanent error IDs

All IDs in this register: ERR-D-2026-001 … ERR-D-2026-206 (seed 001–026; coordinator merge B allocated 027–175; final reconciliation allocated 176–186; skip correction allocated 187; Gate 5 dispositions 188–194; overnight JI-PROMPT-2026-12-10-01 allocated 195–206). Cross-referenced external IDs: DEP-D-2026-12-08-01 (= ERR-D-2026-001), D8-E1/E2/E3 (= ERR-D-2026-005/004/006), PERF-2026-12-08-02/-03/-04 (= ERR-D-2026-017/-018/-019), SEC-08 (= ERR-D-2026-026), P-1 public_read Accept defect (= ERR-D-2026-035), A22 F residual-4 (= ERR-D-2026-182). Team-proposed IDs that collided during parallel execution are preserved per entry in the `aliases` field (e.g. five teams proposed ERR-D-2026-027; each alias records `source_dir:proposed_id`).

## Change history

- 2026-12-09: folder created by Team D-H under JI-PROMPT-2026-12-09-03 §7; register seeded with 26 entries from Wave 1a/1b slice evidence, D8 probe/re-probe evidence, Step 6 packet §3, test-count reconciliation, and the assignment registry. Sync check pass (26 unique IDs, MD/JSON equal).
- 2026-12-09: coordinator merge B (JI-PROMPT-2026-12-09-03 §7) — 223 team proposals from Wave 2 slices 1–3, D-B, D-C, D-D, D-E restricted A/B and Step 6 (dep-d-01, a22-streaming, coverage-perf-operator) merged into 149 new permanent entries ERR-D-2026-027…175; seeded lifecycle updates: ERR-D-2026-001/002 FIXED (PG16/unit-verified, VERIFIED after Step 6 matrix), ERR-D-2026-003 FIXED pending Track F disposition, ERR-D-2026-014 VERIFIED (G14b pass), ERR-D-2026-017/018/019 INVESTIGATING with fail-reproduced harness evidence, ERR-D-2026-016/024 occurrence counts raised (9/14 reporting sources), ERR-D-2026-004 gzip stays VERIFIED. Dedup: parsing.py mypy WIP one entry (ERR-D-2026-037, 13 reporting teams, VERIFIED by A22 final run); NO_PROXY one entry (ERR-D-2026-016); public_read Accept P-1 own high entry (ERR-D-2026-035, 3 teams). Sync check pass (175 unique IDs, MD/JSON equal). Uncommitted; rides next batched preservation milestone.
- 2026-12-09: final reconciliation (closure directive §4–5) — register reconciled against all post-merge reports (registration, ERR-178/179 fix pass, coordinator regression, DB fix pass, html-engine JSON fix, preservation interruption + re-issue landing 34389aad, Track B PERF dispositions). 11 new entries ERR-D-2026-176…186; lifecycle updates with local-vs-integrated scope distinguished (DEP-D-01/Trakstar/A22/P-1 VERIFIED locally; PERF-02/-03/-04 FIXED on B candidate; nothing CLOSED with Step 6 verification outstanding). Sync check pass (186 unique IDs, sequential, MD/JSON equal). Evidence: `integration/evidence/comprehensive-2026-12-09/register-reconciliation/`.
- 2026-12-09: skip correction + final closure update — ERR-D-2026-187 added (S1 `skipped == 0` incompatibility; collect-time parametrization, collection 383, 0 skipped); ERR-D-2026-186 → VERIFIED (8-path cleanup landed `a070b3f6`, tree 939 = 947 − 8); ERR-D-2026-183 occurrences 9–10 recorded (solo scale-test reruns: parse 6.06 s / 5.01 s pass, ingest 67.7 s / 68.5 s vs 60 s under load 5.0/1.5 CPUs; identical candidate code passed the test in the DB-fix-pass 383/0/12 full runs with no ingest-path src change since — environment/host variance, S1 CI closure evidence). Register regenerated from JSON (generator validated byte-identical first); sync check pass (187 unique IDs, sequential, MD/JSON equal; 40 open, 65 verified). `FINAL_CLOSURE_REVIEW.md`, `STEP6_HANDOFF.md`, `PLATFORM_COVERAGE_MATRIX.md` and `TEST_COLLECTION_RECONCILIATION.md` preserved with this batch. Evidence: `integration/evidence/comprehensive-2026-12-09/skip-correction/`, `stale-path-cleanup/`, `final-docs-preservation/`.
- 2026-12-10: overnight JI-PROMPT-2026-12-10-01 — D-O2 audit (194 classified; ERR-188 FIXED; ERR-005…009/184 CLOSED), D-O4/O5 findings ERR-195…198, D-O3 integration ERR-199…201, D-O6 landing ERR-202…206 (prescan fix, flush candidate, MockTransport amplification, D-5 draft staleness, runbook grant-loss sequencing); ERR-183 occurrences 25 with root-cause supersession (mixed contention + prescan inefficiency, fixed). Node-ID baselines refreshed 3,249/3,865/306 (purely additive). Register regenerated from JSON (generator validated byte-identical first); sync check pass (206 unique IDs, sequential, MD/JSON equal). Evidence: `integration/evidence/overnight-2026-12-10/` (d-o1-o7, d-o2, d-o3, d-o3-integration, d-o4-o5, d-o6, d-o6-landing, lineage-recovery).

- 2026-12-10 (JI-PROMPT-2026-12-10-02 final integration): ERR-144 TRIAGED -> FIXED (per-run EnumerationCache, 3f4649a cherry-picked 8b8d906; closure = integrated verification); ERR-044 INVESTIGATING -> FIXED D-local (SharedDocumentCache platform-sitemap sharing; closure = hosted fit + cross-process decision). Register 207 entries, sync check pass. Node-ID baselines refreshed 3,269/3,940/306 (purely additive +10 cache tests). Regression: connectors 3,260/9, broad 3,931/9, PG16 384/384, PG17 384/384. Evidence: `integration/evidence/resume-2026-12-10/final-integration/`.
