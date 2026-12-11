# candidate-prep — Track C integrated-verification preparation vs E candidate @78f52bdb

Verifies Track C against the preserved integration candidate
(remote `78f52bdb…`, local `repo-integration-candidate` @5f93b86):
candidate inventory, migration renumber dry-run with schema
parity, X1–X14 real-path re-proof (light pass), DEP-E-I7
coordination, Gate 5 candidate cell list.

- `CANDIDATE_PREP_REPORT.md` — outcomes/blockers/decisions.
- `run_candidate_chain.py` — scratch A (candidate) vs B (pure
  renumber from C worktree); explicit-revision cycle + catalog
  parity on disposable PG16 :55601 / PG17 :55602.
- `run_gate3c_candidate.py` — Gate 3c harness wired to the
  candidate (SCALE pools skipped; perf agent owns scale tests).
- `probe_recompute.py` — B-CAND-01 root-cause probe.
- `renumber-patch/` — landing patch (C 0033/0034/0035 → candidate
  0043/0044/0045 incl. candidate REVOKE hardening).
- `DEP_E_I7_COORDINATION_NOTE.md` — patch-ready C→E note.
- `CHECKPOINT_35_DRAFT.md` — checkpoint §35 draft.
- Results: `chain_results_pg{16,17}.json`,
  `gate3c_candidate_results_pg{16,17}.json`, `catalog_{a,b}_pg*.txt`.

Run: `~/workspace/jobindex-q22/venv/bin/python run_candidate_chain.py`
then `JOBINDEX_GATE3C_SRC=~/workspace/jobindex-q22/repo-integration-candidate/src ~/workspace/jobindex-q22/venv/bin/python run_gate3c_candidate.py --engine both`.
Disposable loopback only; hosted Supabase never touched.
