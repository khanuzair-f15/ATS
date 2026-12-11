## §35 — Track C candidate-prep vs E candidate @78f52bdb (2026-12-11, JI-PROMPT-2026-12-10 parallel directive)

Evidence: `candidate-prep/CANDIDATE_PREP_REPORT.md` (+ chain/gate3c
result JSONs, catalog dumps, renumber patch, DEP-E-I7 note).
Labels: local disposable measured; hosted not measured; heavy
benchmarks not run (perf agent owns scale).

- Candidate verified: remote `78f52bdbdab316cf4689c7ebcb887c99a5bffb06`
  (branch `integration-candidate-2026-12-10`) == local tree
  @5f93b86. Chain: 44 explicit revisions, head
  `0045_c_epoch_suspect_atomicity`; allocation actual B 0027–0036 →
  E 0037 → D 0038 → F 0039–0042 → C 0043–0045 (supersedes proposed
  C 0042–0043; no 0044 blocker).
- Renumber dry-run PASS PG16+PG17: explicit upgrade/downgrade/
  re-upgrade; structural parity pure-renumber ≡ candidate 0-diff;
  cycle parity 0-diff; sole delta = candidate REVOKE/role-guard
  hardening in C migrations (C accepts; landing patch in
  `candidate-prep/renumber-patch/`).
- X1–X14 real-path re-proof on candidate: PASS both engines
  (light pass 36/38; SCALE pools skipped). DEP-E-I7 seam holds on
  candidate persistence path; coordination note patch-ready for E.
- **B-CAND-01 FIXED C-side route (b) (2026-12-11):**
  clusterless singletons are self-canonical for C recompute
  firing + eligibility (worker/segment/GH-firing/matching/
  definer/CHECK/view/indexes; migration C 0036 → candidate
  0046; B/E dedup + admission untouched; losers never
  eligible; promotion seam widened). Evidence: chain 45
  steps parity 0-diff PG16+PG17, singleton scenarios 14/14,
  probe g1b/g1c fresh, candidate harness unchanged 37/38
  (GH `job_of` shape only; canonical current/eligible),
  38/38 with planned `canonical_of` correction, assembled
  gate3c 40/40, sec PG 21/21, offline skills 476 passed.
  B-side remainder: search visibility of clusterless
  singletons only (D-CAND-03).
- Gate 5 candidate cells defined: M24 spot set, X3, X4,
  storage realized-density slot (E/perf inputs pending),
  RM-C-G5I-03 controlled-load slot (perf agent). Storage/03
  cells NOT MEASURED until inputs land.
- Decisions pending: D-CAND-01 allocation ratification,
  D-CAND-02 hardening ratification, D-CAND-03 search
  visibility for clusterless singletons (B/E; C side closed).
- Dictionary remains DO NOT ACTIVATE. No push (local commit only).
