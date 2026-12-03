# Dependency-aware execution queue

Copy this queue into the existing audit directory as a working `S4_BATCH_QUEUE.md` (do not overwrite old evidence). Create `S4_BATCH_STATUS.json` with the same IDs, dependencies, evidence and current disposition. Initial status TODO means pending *verification of current state*, not an instruction to reimplement completed work. Reuse evidence only if dataset, source revision, configuration and acceptance semantics still match.

| ID | Goal | Coverage | Depends on | Initial status |
|---|---|---|---|---|
| Q00 | Preflight, backup, skills, CLI, safe DB identity | all, I.11 checkpoint | none | TODO |
| Q01 | Contain 0018 defects; recover safe dynamic reference | BS-09,12; I.11-E | Q00 | TODO |
| Q02 | Verify existing A/B fixes; repair test isolation | BS-07,09; I.11-A,B,H | Q00,Q01 for DB tests | TODO |
| Q03 | Actual SQL and API baseline, selectivity, resource ledger | BS-03,05,06,07,10,13; I.11-C,F | Q01,Q02 | TODO |
| Q04 | Optimize exact dynamic search and index architecture | BS-03,04,05,06,07; I.11-D,F | Q03 | TODO |
| Q05 | Conditional isolated structural eligibility experiment | BS-01,03,04,08,09; I.11-E | Q01,Q02,Q03; Q04 targeted results | TODO |
| Q06 | Storage representation and index justification | BS-01,02,04; I.11-G | Q01,Q03 | TODO |
| Q07 | Refresh write amplification and lifecycle | BS-05,08,09; I.11-G | Q01,Q02,Q06; candidate if valid | TODO |
| Q08 | Scale and mixed workload resource efficiency | BS-05,06,07,09,10; I.11-F,G | Q03,Q04,Q07 | TODO |
| Q09 | Resource governor and fairness | BS-11; I.11-G | Q01,Q02; Q08 evidence for tuning | TODO |
| Q10 | Failure recovery and observability | BS-12,13; I.11-H | Q01,Q02; independent of failed latency | TODO |
| Q11 | Regression, migration and network acceptance | BS-03,09,10; I.11-H,I | stable accepted candidate and correctness gates | TODO |
| Q12 | Optimization saturation and architecture decision | BS-14; I.11-J | all available evidence | TODO |

## Time allocation (indicative, not permission to exceed deadline)
- First ~40 min: Q00–Q02 safety and focused tests. If dangerous DB state cannot be isolated, stop DB writes and continue code-only/read-only items.
- Next ~70 min: Q03–Q04, actual baselines and targeted improvements. Do not repeat the same historical planner variants.
- Next ~70 min: Q05–Q07, only conditional eligibility architecture, storage and actual refresh tests. Small fixture proof precedes large-scale test.
- Next ~55 min: Q08–Q10, mixed load, resource governance and recovery; prioritize correctness and any major measured bottleneck. Q09/Q10 code-only analysis can be advanced while other work is blocked, but no shared DB experiments in parallel.
- Next ~65 min: Q11, final verification if justified. Reserve time for required regression even if performance fails. If the full benchmark cannot fit, retain samples and explicitly mark acceptance incomplete.
- Final ~30 min: Q12, evidence audit and safe checkpoint. Total suggested envelope 5h30; hard maximum 6h. Reallocate unused time rather than wait; stop early if all viable tasks have honest dispositions or no safe progress remains.

## Inner loop per item (Level 1)
1. Select a ready item and read its acceptance conditions. Confirm baseline and test oracle before implementation. Write the smallest falsifiable hypothesis.
2. Builder implements minimal local changes within the scope. Keep exact file diff and prior content; do not refactor unrelated code.
3. Execute focused verification. Capture raw outputs, exit codes, dataset, actual settings and hashes. A script alone is not evidence.
4. Fresh reviewer examines original spec, diff and raw artifacts, independently of builder's conclusions. If tools support separate agents, delegate read-only review to one with fresh context. Reviewer checks correctness and tries counterexamples. Review agent cannot approve its own implementation or write shared DBs. If separate agents unavailable, use a fresh review pass and mark non-independent; never claim independent review happened.
5. Fix reviewer-confirmed defects and repeat boundedly. Retain only justified changes. Revert only experiment-owned modifications; do not erase user changes.
6. Record disposition. Advance automatically. Human approval is required for permanent architectural adoption and release, not to begin every authorized task.

## Outer loop (Level 2)
Continue while TODO/READY/BUILDING/VERIFYING items remain that can safely progress within the budget. A blocked dependency blocks only its dependent work. Review and final reporting always remain runnable. Do not spin on blocked rows, run duplicate full suites, or use an unbounded time-based loop. No PRs/branches/commits: this session uses local change bundles because remote release is forbidden.

Statuses: TODO, READY, BUILDING, VERIFYING, VERIFIED, REJECTED_EXPERIMENT, PROPOSAL_ONLY, BLOCKED, DEFERRED_TIME, NOT_APPLICABLE. VERIFIED means every required check for that row passed; REJECTED_EXPERIMENT does not imply performance acceptance. Existing historical status must not be overwritten with green merely because a report exists. Q12 can be finished as an honest report without overall S4-D acceptance.
