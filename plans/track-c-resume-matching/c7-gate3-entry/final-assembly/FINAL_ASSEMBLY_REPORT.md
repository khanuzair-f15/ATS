# Track C final assembly report (JI-PROMPT-2026-12-10, 2026-12-11)

Assembly of five parallel final branches onto
`track-c/c7-gate3-entry` @ `b69a7c1` in the main worktree
`track-c-resume-matching-05`. Local commits only; **no push**
(preservation batch prepared, awaiting Uzair approval). Hosted
production untouched (revision 0021, extraction off, zero
publication approvals). Labels: disposable PG16 :55621 / PG17
:55622 measured unless stated; hosted not measured.

## 1. Merges (in prescribed order, all clean)

| # | Branch | SHA | Merge commit |
|---|---|---|---|
| 1 | `track-c/final-gate6` | `c1cd61e` | `34ccb64` |
| 2 | `track-c/final-candprep` | `01087e2` | `9036c2d` |
| 3 | `track-c/final-m24res` | `99c57fe` | `cc7ccef` |
| 4 | `track-c/final-presprep` | `8d4ee42` | `1da07fb` |
| 5 | `track-c/overnight-gate5perf` | `f8acf8c` | `d7b580f` |

Reconciliation commits: `d068329` (a), `c605e33` (b/c/d),
`61de1c3`, `199608b`, `f53f837`, `183e882`, `d4d8cd6`,
`30c06f5` (verification + defect fixes), plus the §38/report
snapshot and packaging commits that follow this report.

## 2. Reconciliations

**(a) Migration collision.** `0036_c_singleton_self_canonical`
keeps 0036; epoch manager renumbered
`0036_c_epoch_manager` → **`0037_c_epoch_manager`** (down
`0036_c_singleton_self_canonical`). Candidate landing map:
**0043/0044/0045/0046(singleton)/0047(epoch manager)** onto F
head `0042_f06_mf1_publication_policy`; lineage docs updated
(INTEGRATION_HANDOFF §1–§3, DEPENDENCY_REGISTER DEP-C-FIN-03/
ACT-04/ACT-06/D-1/D-2, renumber patch `0047_…patch` added).
Assembly defect found by inspection and fixed: the epoch-manager
SQL used bare `is_canonical` in `skill_live_df` and
`match_candidate_job`, which under 0036 semantics would derive
df over a narrower base than the serving set (condemning valid
epochs / refusing valid publishes once singletons are eligible)
and hide eligible singletons from candidate generation; the view
also lacked the `cluster_id`/`merged_into_job_id` columns the
service eligibility fragment references. Both widened to the
0036 self-canonical predicate; Python/test mirrors aligned;
regression `tests/skills/m24res/test_singleton_epoch_base_pg.py`
pins singleton-in-base, loser-excluded, SQL≡Python df.
Lifecycle re-verified: upgrade 0036+0037 → downgrade 0035 (and
0034 in DB suites) → re-upgrade, PG16+PG17 PASS.

**(b) Checkpoint fold.** `PRESERVATION_CHECKPOINT_2026-12-08.md`
§§35–38 folded in numeric order, single-writer, drafts folded
without content loss: §35 candidate-prep (incl. B-CAND-01 fix),
§36 M24 residuals, §37 Gate 6 closure (prep-complete, acceptance
pending; presprep §37.0 preamble preserved), §38 Gate 5
perf/storage final (from `CHECKPOINT_SECTION_28_DRAFT`
renumbered) + assembly verification + preservation record.
Assembly addenda in §§35–36 record the 0047 slot and the 0037
renumber/reconciliation.

**(c) Acceptance matrix.** All 9 PERF slots filled from
`GATE5_PERF_STORAGE_REPORT.md`: PERF-FIXED-1 0.711 MiB PASS,
PERF-FIXED-2 0.719 MiB PASS, PERF-DISPLACE PASS all,
PERF-TIMEOUT PASS both engines (COMPLETE_LOCAL ×4);
PERF-MARGINAL **FAILED** per-corpus (realized densities PASS —
W1 s(1) 187.37, packed 193.92 — density-12.013 corpus
215.22/216.01 FAIL, RM-C-G5-03 threshold ≈10.2);
PERF-CANDGEN **FAILED** (view path fails W1 rows/buffers;
V2 rows PASS / buffers FAIL common classes; V4 remediation
priced); PERF-CAPACITY, PERF-C7-125K, PERF-RECOMPUTE
PARTIALLY_VERIFIED with stop-and-report dispositions.
Dependent rows updated (G5-PERF, G5-SEC-BARRIER →
BLOCKED_APPROVAL, D-2, M18, M21, M22, G6-LAND 0043–0047, §8).
No criterion relaxed; failures retained.

**(d) Problem register.** Added RM-C-G5-01…07, RM-C-M24RES-01/02
(both fixed), B-CAND-01 (fixed C-side route (b); B-side search
visibility D-CAND-03 remains), D-PRES-01 (runbook fixed);
RM-05 disposition updated to filled Gate 5 evidence.

## 3. Final verification (merged tree, exact counts)

| Suite | PG16 | PG17 | Notes |
|---|---|---|---|
| Offline canonical (`-m "not db"`, proxies neutralized) | 1,913 passed / 1 skipped / 319 deselected / 0 failed (single run) | — | Base §33: 1,895/1/303; delta = new m24res/singleton tests |
| DB segment A (canonical db) | 265/265 | 265/265 | Chain incl. 0037; lifecycle asserted per DB |
| DB segment B (Gate 4) | 17/17 | 17/17 | Mirror view aligned to 0037 (defect fix) |
| DB segment C (sec battery) | 21/21 | 21/21 | |
| DB segment D (m24res PG proofs) | 16/16 | 16/16 | Fresh-DB isolation (defect fix); incl. singleton epoch-base regression |
| Gate 3c harness | 40/40 | 40/40 | Real persist paths, chain incl. 0037 |
| M24 matrix | 121/121 | 121/121 | 41-ID mapping unchanged |
| Gate 5 integration | 41/41 | 41/41 | B head + `0036_retry_after_quarantine`; PIN-01 → V3.2 |
| Candidate chain (46 steps → 0047) | PASS | PASS | Structural parity 0-diff; cycle parity 0-diff; ACL delta = candidate REVOKE hardening (accepted) |
| Candidate Gate 3c X1–X14 light | 38/38 | 38/38 | Overlay applied, verified, reverted (candidate tree clean) |
| Ruff | clean (skills+api canonical scope) | — | src+tests 43 = pre-existing base count, zero new |
| Mypy strict | clean (skills 33 files, api 9 files) | — | `self_canonical_clause` typed (defect fix) |

Merge defects fixed with regressions (none weakened):
(1) 0037 self-canonical widening + view cluster columns;
(2) Gate 4 harness mirror view (`j.cluster_id`
UndefinedColumnError, segment B 14 failures → 17/17);
(3) segment D isolation (shared-DB dict-11 epoch-state
interference: 15 cross-failures combined, each suite green
alone; no test dropped); (4) Gate 5-int B77 quarantine
migration + V3.2 pin (stale V3.1 hash assertion). One offline
run was discarded as environment-invalid (host `no_proxy`
`[::1]` httpx parse error — the documented neutralization was
incomplete in that invocation); the canonical re-run above is
the evidence. RM-C-G5I-03's greenhouse-scale test passed in
this run on a quiet host; disposition unchanged (closure only
on controlled-load integrated evidence; 60 s bound untouched).

## 4. Next preservation batch

Remote read-back 2026-12-11 (`call-read-tool list_commits`,
`khanuzair-f15/ATS`): `track-c/c7-gate3-entry` @ **`257bd70b`**
— the pending `cbf5c510` push has **not landed**. Batch parent
therefore remains `257bd70b`; the batch is the **regenerated
superset** (cbf5c510 payload + §§35–38 assembly delta),
generated with `presprep/push_delta.py` against the
`257bd70b` tree cache. The superseded `dab53fe8` and
`cbf5c510` packages must never be pushed. Manifest SHA-256,
payload/push counts, scan result, and the D-PRES-01-correct
verification procedure are hash-bound in the regenerated
package doc (`C7_GATE3C_GATE5_PUSH_PACKAGE.md`) and manifest
(`C7_GATE3C_GATE5_PRESERVATION_MANIFEST.json`). **Not pushed** —
push requires Uzair's fresh-consent approval naming the new
manifest hash.

## 5. Outcomes / blockers / decisions

Outcomes: five branches merged; reconciliations (a)–(d)
complete; final verification green at the counts above
(measured failures in Gate 5 perf/storage retained as FAILED
with priced remediations — RM-C-G5-01/02/03); Gate 6
prep-complete; next batch prepared.

Blockers (unchanged gating): Gate 6 acceptance requires
candidate re-proofs DEP-C-FIN-01/02/03, RM-C-G5I-03
controlled-load closure (DEP-C-FIN-09), operator patch + S1
dispatch (DEP-C-FIN-08), and the preservation push landing
(G6-PUSH). Dictionary DO NOT ACTIVATE; Gate 4 activation
DISABLED; hosted application separately approved only.

Decisions for Uzair: (1) RM-C-G5-01 adoption — V2 only /
V2+V4 narrow-table move (C recommends, measured at Step 6) /
buffers-criteria amendment; (2) RM-C-G5-02 shape-B bound
amendment; (3) D-CAND-03 singleton search visibility (B/E);
(4) next-batch push approval (manifest hash in package doc);
(5) C2 dictionary reviewers (DEP-C-FIN-05); (6) S1 dispatch
(DEP-C-FIN-08). Coordinator decisions: five-slot landing map
0043–0047 ratification (DEP-C-FIN-03), DEP-C-FIN-10 numbering
resolution before renumber execution.

Skipped/not checked: hosted/Supabase behaviour, Vercel cold
start, Supavisor-under-cancellation, real admitted-corpus
density (RM-C-G5-07); heavy benchmarks not re-run (Gate 5
measurements consumed as merged evidence); S1 CI not dispatched
(Uzair's step); push not executed (approval pending).
