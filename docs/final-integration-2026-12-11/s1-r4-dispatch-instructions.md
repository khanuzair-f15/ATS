# S1 R4 dispatch instructions (JI-PROMPT-2026-12-12-01)

Status: prepared 2026-12-12. Dispatch is Uzair's operator action
only, after preservation push lands. CI acceptance is claimed
only on green R4; ERR-183 is never rerun-looped.

## Preconditions (stop if any fails)
- Preservation push landed on integration-candidate-2026-12-10;
  record landed SHA (parent 6fc43cd4, manifest in
  CI-STABILITY-PRESERVATION-MANIFEST.txt, blobs verified 100%).
- Branch HEAD before workflow commit == landed repair SHA.
- Workflow base blob 3351624a; operator patch
  s1-operator-patch-0049.diff applies clean
  (git apply --check), result blob 575db5dd, guard 880,
  head 0049, command_timeout=30 unchanged.

## Steps
1. Dedicated verification branch from landed repair SHA
   (e.g. s1-r4-verification-2026-12-12) — do not dispatch from
   main/final-backend-integration; protected branches untouched.
2. Apply operator patch; commit ONLY the one workflow file
   directly on the landed repair tree.
3. Dispatch S1 only (PG16 + PG17 matrix). No S4.
4. Return run URL + operator commit SHA; on failure, logs zip.

## Expected (acceptance evidence)
- DB 880/880 twice on both legs, skipped=0.
- Offline 4559 passed / 10 documented skips / 952 deselected.
- Ruff/mypy/Phase 0/read-only/search-vector/Figma/downgrade-
  cycle/readiness stages pass.
- Targeted large-pool tests pass inside suite (operator-
  reported worst commit 0.327s; M2 bar 15s).

## Closure on green R4 only
CI-2026-12-12-01..05, ERR-183, partition-timing cell.
Any failure: send logs; diagnosis from evidence, no rerun-loop,
no threshold relaxation, partitioned_dedup stays OFF.
