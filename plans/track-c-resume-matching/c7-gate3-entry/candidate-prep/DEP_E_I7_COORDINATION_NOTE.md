# DEP-E-I7 candidate re-proof — coordination note (C → E, patch-ready)

**Context:** E candidate @78f52bdb (`78f52bdbdab316cf4689c7ebcb887c99a5bffb06`,
branch `integration-candidate-2026-12-10`; local tree
`~/workspace/jobindex-q22/repo-integration-candidate` @5f93b86).
C chain head on candidate: `0045_c_epoch_suspect_atomicity`.
Seam constraint: `ck_job_skill_eligible_implies_canonical_open` —
canonical transitions clear skill eligibility in the same row write
(or an earlier statement of the same persist transaction), via the
C-owned in-transaction seam trigger absorbed in
`0044_c_skill_evidence`.

## Who runs what

| Side | Runs | Harness | Scope |
|---|---|---|---|
| C | X1–X14 real-path re-proof on candidate-assembled DB | `candidate-prep/run_gate3c_candidate.py` (light pass; SCALE pools skipped — perf agent owns) | Real `ingest_listing` + Greenhouse `persist_greenhouse_posts` paths; X0 triggers-enabled (`tgenabled='O'`) + `session_replication_role=origin` assertions; X5/X8 bulk close, X6 merge-loser, X7 reopen, X10 race, X11 clamp, X12 rollback, X13 epoch +1, X14 mixed-order composition |
| C | Schema-level seam cases (pre/post-delta shapes) | `seam-e-i7/run_seam.py` (unchanged; spec-schema harness) | X1–X4, X9 control, X11-pre (pre-delta negative control), X5–X8, X10–X14 (post-delta) |
| E | Candidate-side seam re-proof on E's candidate assembly | E's candidate verification suite (E3/E4/E5/E8 lineage) | Same-row-write closure on the actual candidate persistence path: E retention/eviction writes (close, tombstone, change_event capture-and-delete) must not violate `ck_job_skill_eligible_implies_canonical_open` nor resurrect eligibility; triggers enabled, no `session_replication_role=replica` suppression on any E write path |
| E | Storage realized-density inputs for C Gate 5 | E G5 measurement set | Realized B/job + change_event diet numbers at candidate head, for C's Gate 5 storage cell (C consumes, does not re-measure) |

## Shared harness path

- C harness (candidate-wired):
  `plans/track-c-resume-matching/c7-gate3-entry/candidate-prep/run_gate3c_candidate.py`
  — `JOBINDEX_GATE3C_SRC=<candidate>/src`, chain assembled from the
  candidate tree by `run_candidate_chain.build_trees()`, disposable
  PG16 :55601 / PG17 :55602, scratch `candprep-scratch`.
- Chain/parity harness: `candidate-prep/run_candidate_chain.py`
  (explicit-revision upgrade/downgrade/re-upgrade + catalog parity).
- E re-runs C's harness against any future candidate refresh by
  pointing `repo-integration-candidate` at the refreshed tree; no
  harness edits needed unless the chain head moves past 0045.

## Result-exchange format

Each side returns, per engine (16/17):

```json
{
  "side": "C|E", "candidate_sha": "78f52bdb…", "chain_head": "0045_c_epoch_suspect_atomicity",
  "harness": "<path>", "passed": 0, "total": 0,
  "checks": [{"id": "X13-epoch-exactly-plus-one", "pass": true, "detail": "…"}],
  "preconditions": {"tgenabled_all_O": true, "session_replication_role": "origin"},
  "label": "local disposable measured; hosted not measured"
}
```

Exchange rule: a FAIL on either side blocks DEP-E-I7 closure until
the failing side's root cause is fixed and both sides re-run; a
harness-shape disagreement is resolved against
`seam-e-i7/SEAM_E_I7_VERIFICATION.md` (the frozen seam spec), not by
editing checks to pass. Closure requires: C real-path X-set PASS
PG16+PG17 **and** E candidate-path seam PASS PG16+PG17 at the same
candidate SHA.
