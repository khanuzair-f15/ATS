# Track C final report — structure skeleton (Gate 6 closure package, 2026-12-11)

Skeleton for the coordinator's Track C final report at Gate 6
acceptance. Every section exists with its required content and
classification rules; the coordinator fills measured values from
the candidate runs. A section with no evidence states
`NOT_MEASURED` — it is never deleted or silently passed. (Naming
note: checkpoint §17 is the VA section; this skeleton is the final
report's §17-equivalent closure structure for the -05 prompt's
reporting requirement.)

## Classification rules (apply to every claim in the report)

1. **Status taxonomy** (ACCEPTANCE_MATRIX.md): `COMPLETE_VERIFIED`
   (remotely read-back), `COMPLETE_LOCAL` (disposable local),
   `PARTIALLY_VERIFIED`, `FAILED`, `BLOCKED_DEPENDENCY`,
   `BLOCKED_APPROVAL`, `NOT_MEASURED`, `PENDING-PERF`. No status
   without an evidence pointer (file + section, run ID, or SHA).
2. **Scope separation:** implementation complete ≠ locally verified
   ≠ remotely preserved ≠ integration-ready ≠ integrated ≠ hosted
   verified ≠ activation-ready. Each is stated separately; none
   implies the next.
3. **Evidence strength:** helper-level, syntax, parse, smoke, and
   simulated evidence never counts as acceptance. Partial results
   are never upgraded to PASS. Implemented, fixture-verified,
   live-verified, persistable, integrated, activated are reported
   independently.
4. **Failures:** diagnosed to root cause with regression tests;
   never rerun-until-green, never dismissed as contention on an
   isolated retry, bounds never weakened to pass. A bound failure
   under documented contention is reported as measured, with the
   controlled-load re-verification named.
5. **Numbers:** exact counts with denominators and engine labels
   (PG16.16 / PG17.12, disposable). Deltas against
   FINAL_REGRESSION_BASELINE.md reconciled test-by-test.
6. **Supersessions stated visibly:** any figure replacing an
   earlier one names the earlier figure and why it changed (e.g.
   M24 24/9/8 → 39/2/0 → 41/0/0).
7. **Hosted:** "hosted not measured" unless a U-06-authorized
   hosted run produced the number. Hosted baseline (revision 0021,
   152 jobs, extraction off, zero publication approvals) is
   carried, not re-measured, and labelled as such.
8. **Decisions:** only genuine Uzair/coordinator decisions are
   listed, each with options and consequences; already-decided
   items are recorded as decided (DECISIONS_PACKET.md "Not
   decisions" discipline).

## Skeleton

### 1. Verdict
Gate 6: ACCEPTED / NOT ACCEPTED (one line). Integration accepted:
yes/no. Production ready: yes/no. Activation ready: yes/no.
One-paragraph basis naming the evidence sections below.

### 2. Scope and authorization
Prompt IDs (JI-PROMPT-2026-12-08-05, -07, -10), approved scope,
explicit non-scope (frontend, hosted mutations, publication,
deployment), skills invoked (ponytail, karpathy-guidelines,
supabase, supabase-postgres-best-practices — or unavailability
stated).

### 3. Baseline and pins
Gate 0 pin `e17b5633` (S1 run 47900828363); B contracts V3.2 @
`d659d051` (blob `c671da0…`, §2A byte-identical); candidate base
SHA; remote HEADs read back at report time.

### 4. Gate outcomes 0–6
Per gate: implementation / local verification / integrated
verification / preservation / blocker (checkpoint §34.3 format,
updated with candidate evidence).

### 5. Acceptance matrix (final)
ACCEPTANCE_MATRIX.md with all PENDING-PERF slots filled and
statuses assigned from filled evidence; counts per status.

### 6. M24 41-ID matrix (final)
41 rows with candidate-scope evidence; overall verdict at
candidate scope; activation-phase BLOCKED_APPROVAL list.

### 7. Storage and D-2 verdict
400 MiB budget accounting on one consistent basis (M18): fixed,
marginal B/job per corpus/engine, displacement vs Option A
ceilings, measured capacity difference, stop-and-report band
outcome. E handoff countersignature state.

### 8. Performance
Gate 4 latency vs median ≤500 / p95 ≤1,000 ms targets per class
(candidate + V6 state); resource criteria (rows/buffers);
recompute cost vs B reserve; candidate-generation disposition
(security_barrier/GIN); RM-C-G5I-03 controlled-load outcome with
B35/ERR-183.

### 9. Security and provenance
M17/M22/M23 verdicts; RM-C-SEC register final dispositions;
definer re-verification on integrated tree; kill-switch state;
activation-phase security items (ACT-01…06) with owners.

### 10. Extraction quality (V1)
Synthetic results (labelled simulated) vs production V1 state;
per-class support; thresholds verbatim (never lowered);
NOT_MEASURED classes named.

### 11. Regression evidence
Offline / DB segments A/B/C / harnesses (Gate 3c 40, Gate 5 41,
M24 121) exact counts both engines; S1 run ID + per-job results;
ruff/mypy; schema parity; migration lifecycle; secret scan.
Deltas vs FINAL_REGRESSION_BASELINE.md reconciled.

### 12. Migration lineage (final)
Landed chain with permanent IDs (…→ 0042 → 0043 → 0044), renumber
record, 0018 retired confirmation, explicit-revision proof.

### 13. Problem register (final)
PROBLEM_REGISTER_CONSOLIDATED.md final form: every RM/F/RM-C ID
with disposition; open items each with exact prerequisite;
no ID closed without evidence.

### 14. Dependency register (final)
DEPENDENCY_REGISTER.md final form: DEP-C-FIN rows closed/open
with unblock evidence; activation-phase items.

### 15. Preservation and recovery
Push records (branch, SHA, manifest, blob verification 100%);
recovery procedure pointer (RECOVERY_INSTRUCTIONS.md) updated to
post-landing state; snapshot-sync record.

### 16. Decisions required
Each open decision: owner, options, consequences of accept/reject,
what it gates. Decided items listed as decided, not re-asked.

### 17. Non-claims and boundaries
Explicit list: what this report does not claim (hosted, activation,
production readiness beyond evidence); standing prohibitions still
in force; what remains separately gated after Gate 6.

### 18. Reproduction
Exact commands to reproduce every number (harness paths, engine
flags, proxy neutralization, disposable-cluster setup); evidence
file inventory with SHA-256 where hash-bound.

## Fill discipline

- The coordinator fills §§5–8, 11–12 from candidate runs only;
  local-disposable numbers are labelled as such and never
  presented as candidate evidence.
- Any §4 PERF slot that cannot be filled stays `PENDING-PERF` and
  the §1 verdict is NOT ACCEPTED.
- The report is complete only when every section either carries
  evidence or states `NOT_MEASURED`/`BLOCKED_*` with its
  prerequisite — an empty section is a defect, not a pass.
