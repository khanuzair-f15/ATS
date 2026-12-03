# Dependency-aware execution queue — S4 Backend Batch

Copied from `S4_BACKEND_EXECUTION_PACK/QUEUE.md` as working queue. Do not overwrite old evidence.

| ID | Goal | Coverage | Depends on | Initial status |
|---|---|---|---|---|
| Q00 | Preflight, backup, skills, CLI, safe DB identity | all, I.11 checkpoint | none | READY |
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

## Statuses
- TODO: Pending verification of current state
- READY: Preconditions met, can start
- BUILDING: Implementation in progress
- VERIFYING: Verification in progress
- VERIFIED: All required checks passed
- REJECTED_EXPERIMENT: Experiment failed, not adopted
- PROPOSAL_ONLY: Experimental result, requires human approval
- BLOCKED: Dependency or safety blocker
- DEFERRED_TIME: Time budget insufficient
- NOT_APPLICABLE: Not applicable after investigation