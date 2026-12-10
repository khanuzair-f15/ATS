# Checkpoint §31 (draft §30) — Track C Workstream F regression baseline (2026-12-10)

> Folded into `PRESERVATION_CHECKPOINT_2026-12-08.md` §31 at the overnight merge (§32), with the §13 remediation addendum disposition; retained as the authoring record.

Draft for coordinator insertion into the Track C checkpoint sequence
(numbering per Workstream F task instruction; coordinator renumbers
if the sequence requires — note `IMPLEMENTATION_CHECKPOINT.md` §30
is a different, older section from JI-PROMPT-2026-12-07-05).
Baseline: `track-c/overnight-final` @ `69585f4`. Evidence:
`gate6-prep/FINAL_REGRESSION_BASELINE.md`,
`gate6-prep/GATE6_HANDOFF_PREP.md`,
`gate6-prep/PROBLEM_REGISTER_CONSOLIDATED.md`,
`gate6-prep/lifecycle_results_pg16.json`,
`gate6-prep/lifecycle_results_pg17.json`,
`gate6-prep/schema_parity_results.json`. Local commit only; no push
(preservation rides the Gate 6 batch under fresh-consent approval).

**Offline baseline (measured):** collection 1,976; canonical
`-m "not db"` run 1,709 passed / 1 failed / 1 skipped / 265
deselected. The single failure is the wall-clock bound in
`test_company_fallback_shares_deadline` under host load 10–16
(semantics assertions passed) — labelled load-sensitive, re-verify
on CI. Collection reconciliation Gate 2 `b022773` → `69585f4`:
0 removed, 148 added (144 skills + 4 publication_recording);
recorded 1,578 reproduced exactly as Gate 2 non-db collection;
263/86 recorded figures reconciled ±1 with no disappearance
(set-difference is the authority).

**DB baseline (measured, disposable PG16.16 + PG17.12, assembled
integrated schema at 0034):** 246 passed / 19 failed / 0 skipped
per engine, failure sets identical across engines. Triage: 8
cross-track ON CONFLICT drift (B 0027 narrowed the queue partial
unique; C dispatcher predicate must follow — genuine Gate 6 fix),
3 index-parity expectations (0024 head hard-code + B index), 4
s11_m24 spec-schema fixtures vs migrated guards, 3 test-order
pollution (pass isolated on fresh DB), 1 load timing. Known
expectation gaps carried to Gate 6: `test_database_at_lineage_head`
hard-codes 0024 (operator patch moves it to the integrated head);
`job_dedup_prefix_gin` (B 0031) absent from C ORM (integrated ORM
absorbs); `s11_m24` fixtures predate migrated guards (re-proof
harness is the migrated-schema authority).

**Static checks:** ruff clean (`src/jobindex/skills`, `api`); mypy
strict clean (`src/jobindex/skills` 25 files, `src/jobindex/api`
8 files). **Schema parity** ORM vs 0033/0034: PASS, 0 diffs
(6 expected notes). **Migration lifecycle:** 15/15 checks both
engines — explicit-revision upgrade 0001→0034 on the assembled
E 0025 → B 0026…0033 → F chain → C R-a/R-b order, 0018 never
applied, downgrade R-b/R-a, re-upgrade, probe-hash preservation
(`f787ea3b…` both engines). B 0027 role-REVOKE finding closed
B-side (`IF EXISTS` guards; fresh-cluster proof both engines).
**Secret/restricted-data scan:** clean (CI-local disposable
credentials triaged as expected). **README audit:** 38/38 folders
compliant after fixes (1 created, 29 addenda, 8 already compliant).
**Fresh checkout:** preserved SHAs verify; skills subset 294/1/18
identical to worktree; dictionary v2 rebuild byte-identical across
PYTHONHASHSEED 0/1/42 (manifest differs only in `built_utc`);
activation verdict remains DO NOT ACTIVATE (33,222 pending-review
aliases).

**Register:** RM-01…19 + F-3B/F-S11/F-C7/F-SEAM consolidated with
dispositions (`PROBLEM_REGISTER_CONSOLIDATED.md`); RM-19 verified
closed in code. Open launch gates retained by decision: V1, V6,
V8, dictionary activation, Gate 5 realized-density authority,
hosted migration application. M24 overall remains PASS 24 /
PARTIAL 9 / NOT-RUN 8 (P4 held PARTIAL) — Gate 6 landing does not
close the 41-ID matrix.

**Gate 6 handoff:** landing sequence, R-a/R-b renumber procedure
(B head `0033_lone_reservation_token` collision), S1 dispatch
instructions (Uzair manual; operator patch first — workflow still
targets 0024), and operator patch notes in
`GATE6_HANDOFF_PREP.md`. Coordinator re-runs the F harness set on
the merged tree after sibling workstreams (3b/3c/Gate 4/perf/
security) land, reconciling every count delta against this
baseline. Hosted: not measured, untouched. Extraction/publication:
not activated.
