# Reporting contract and templates

Use existing `docs/audit/overnight-optimization/` and add `s4-batch/<run-id>/` for new raw evidence. Preserve old artifacts and cumulative IDs. Update existing TASK_STATUS.json, BLOCKERS.md, PROGRESS.md and FINAL_REPORT.md consistently with new evidence; do not replace unrelated fields or mark previous phases complete falsely. Create/update I11_CHECKPOINT.md and S4_BATCH_QUEUE.md/S4_BATCH_STATUS.json. Keep machine-readable JSON valid. Each component and parent README updated per RULES.

## Per-attempt record (Markdown)
- Queue ID, mapped BS and I.11 IDs; attempt number; start/end, elapsed, deadline remaining.
- Preconditions, database classification/version/revision/data fingerprint, source file hashes, actual settings.
- Hypothesis; baseline evidence; files changed; exact scope; implementation or proposal.
- Commands/exit status; raw log and SQL plan paths; input/result counts; test node IDs.
- Before/after table: latency scope, p50/p95 if appropriate, min/max, CPU, RAM, read/write bytes, WAL, storage, locks, RTT/statement count, sample sizes. Missing = NOT MEASURED.
- Correctness reference and mismatch counts; concurrent tests; security checks; independent review status and findings; counterexample attempts.
- Decision: retained / rejected / proposal-only / blocked; precise reason, rollback, next item.

## Status JSON example (illustrative fields, not fabricated results)
```json
{
  "run_id": "actual-run-id",
  "overall": "INCOMPLETE",
  "acceptance": "NOT_MEASURED",
  "deadline": "actual ISO timestamp",
  "tasks": [{"id": "Q00", "status": "TODO", "attempts": 0, "evidence": [], "blockers": []}],
  "approval_required": [],
  "last_checkpoint": "actual ISO timestamp"
}
```
Include all Q00–Q12 rows with dependencies, actual status and evidence paths. Use explicit status values from QUEUE. Map all 14 BS IDs and all I.11 A–J to current dispositions. Do not overwrite historical register IDs. If numbering conflicts, append a qualified alias and cross-reference.

## Required reports
1. `S4_BATCH_FINAL_REPORT.md`: executive summary of **new work in this run only**, verified results, failed attempts, scope/DB writes, accepted code vs experimental code, task table, remaining decisions. Show initial / current / desired final comparisons with units and evidence scope. Explicitly note unresolved test-count discrepancy or historical claims. No overall percentage masquerading as acceptance.
2. `COLUMN_JUSTIFICATION.md` and `INDEX_JUSTIFICATION.md`: every retained field/index, consumers, measured size/use, constraints, read/write cost, decision and limitations. Reuse existing register if present.
3. `RESOURCE_SCORECARD.md`: metrics per workload and before/after; source/occurrence/physical/canonical denominators; full refresh cycle deltas; headroom, observed vs theoretical capacity; mixed-load conditions; limitations.
4. `OPTIMIZATION_SATURATION_REPORT.md`: remaining feasible opportunities, measured marginal gains and noise, Pareto tradeoffs, rejected hypotheses, risk, reason to stop (saturation vs time/blocker), required decisions. Do not claim minimum when targets remain unmet.
5. `ARCHITECTURE_REVIEW.md` if experiment exists: reference vs candidate invariant, every writer, concurrency proof, actual affected rows, policy/URL handling, migration and rollback, performance/storage/write costs, exact diff and adoption decision pending. If protected DB changes suspected, include read-only audit and separate recovery proposal; no automatic repair.
6. `REGRESSION_AND_ACCEPTANCE.md`: raw collect/test logs, previous/current node-ID reconciliation, two clean DB runs and snapshots, migration parity, workload samples and conditions, API timings, missing measurements and explicit pass/fail per gate.
7. `I11_CHECKPOINT.md`: actual date, deadline status, workspace/branch, file hashes/diff locations, verified backup, every DB and revision/class, test/benchmark processes stopped or exact ongoing blocker, current queue status, next safe command/task, explicit approval pending. Never include DSNs or credentials.

## Final evidence package
Create a sanitized ZIP locally if feasible: new report files, actual raw logs/plans, test output/collected IDs, scoped diffs or source excerpts, manifests and hashes, reviewer notes, checkpoint. Do not include env files, tokens, private payloads, hardcoded credentials, credential-bearing scripts or full database dumps. Redact before packaging and verify archive member list and hashes; record omitted sensitive content and reason. A benchmark script is not its output; a status file is not pytest stdout. If artifact absent, mark NOT EXECUTED/NOT MEASURED/NOT AVAILABLE, not passed.

Return a short human-readable summary: what changed in this run, what actually passed, target gaps, remaining BS/I.11 items, exact evidence ZIP path, and human decisions required. No commit/push/deploy. Never wait for a further prompt after each ordinary task; stop only at the defined bounded goal/limit/blocker. No background completion claims after stop.
