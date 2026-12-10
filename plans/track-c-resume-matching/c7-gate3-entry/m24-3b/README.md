# M24 Gate 3b extension Part 2 (S11+VA)

Disposable-only extension of the M24 41-ID matrix
(`../../gate3-prep/M24_TEST_PLAN.md`) onto the S11+VA design
(`../s11/design/s11_schema.sql` + `../va/schema/va_schema_delta.sql`).

- `M24_3B_EXTENSION.md` — report: new-case results, 41-ID mapping
  (PASS 17 · PASS-PRIOR 2 · PARTIAL 12 · NOT-RUN 10), findings
  F-3B-1…6.
- `run_3b.py` — harness: fresh loopback clusters PG16.16 (55511) /
  PG17.12 (55512), pre-VA seed → VA apply (backfill verified) →
  deterministic two-connection interleavings against a reference
  recompute implementing the frozen M17 contract. 85/85 checks PASS
  both engines.
- `results_pg16.json`, `results_pg17.json` — per-check verdicts.

Run: `~/workspace/jobindex-q22/venv/bin/python run_3b.py`
Scratch: `~/workspace/jobindex-q22/m24-3b-scratch/` (clusters stopped
after). Hosted not measured; v2 fixture unapproved, test-only. No
push from this workstream; preservation rides the coordinator's
consolidated batch.
