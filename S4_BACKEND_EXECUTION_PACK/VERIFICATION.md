# Shared acceptance and review contract

## Required evidence for each retained change
A result is verified only when the actual command ran with known inputs and exit status, the raw output exists, and a reviewer can tie it to exact source/dataset/settings. Each attempt record must include UTC/local timestamp and duration, hypothesis, baseline and changed source fingerprints, database identity/classification/revision, row counts, parameters (sanitized), settings, commands, stdout/stderr paths, tests and node IDs, result/equivalence check, resource metrics, reviewer findings and retain/reject decision. Do not invent missing results. Keep before/after workloads comparable; explain any changed dataset, warm cache, concurrency or measurement instrumentation. Preserve existing raw artifacts; append new runs in separate subfolders. Never store secrets.

## Mandatory correctness oracle
- Reference is the existing dynamic publication predicate + final source-specific URL validation, not a simplified SQL gate. It requires open canonical job, approved origin source, eligible own or noncanonical cluster-member live occurrence, primary URL presence, approved occurrence source, and final current URL policy validation. Missing policy/empty allowlist fail closed. Preserve existing detail, list, directory and coverage semantics.
- Compare exact result IDs, relevance and tie-breaking, filter decisions, cursor pagination and original source/URL attribution; do not compare only result count. Test invalid/empty URL arrays, unknown policies, source-key escaping, cross-source isolation, stale/closed state, own/cluster-only, duplicate canonical changes and synthetic policy exclusion. Use same reference state or defined concurrency semantics. When structural candidate prefilter is used, compare its claimed invariant separately and final public equivalence always. Test actual experimental SQL path, not silently dynamic fallback.
- Test rollback and concurrent writers before scale. Define lock order/isolation/retry and revocation behavior explicitly. Read Committed statement snapshots may differ across candidate/hydration; do not assert snapshot consistency without tests and design. Security failures block acceptance; no tradeoff.
- Preserve migration reproducibility and grants. Verify clean schema, upgrade/downgrade/re-upgrade for affected revisions, parity with ORM, lifecycle and constraint enforcement. No hidden manual DDL. Document any approved local-only experiment separately.

## Measurements and pass/fail
| Metric | Acceptance or decision rule |
|---|---|
| Complete API p95 | Strictly <300 ms for mandatory primary workloads at simulated 20 ms DB RTT, concurrency 1 and 8; include acquisition, DB network, eligibility, ranking, hydration, validation, serialization |
| Exact rank and publication | Zero unexplained mismatches, no unauthorized publication; exact tie and cursor order |
| Planner | Explicit `max_parallel_workers_per_gather=0`, default planner including enable_nestloop ON; captured actual settings |
| Resource budget | 400 MiB operating budget; measure sustainable capacity with headroom, not guaranteed 500K fit |
| Regression | Zero failures; complete offline + DB twice clean with snapshot checks and exact test counts |
| Benchmarks | Original 17 workloads; qualifying full run once, original warm-ups and >=100 requests per applicable concurrency config, all errors/timeouts/validation zero |
| Resource minimum | Evidence-based practical stopping point, no claim of global mathematical minimum; unresolved target requires decision |

Single EXPLAIN execution time is not p95 or complete API latency. Planned workers not launched is not explicit zero-parallel configuration. `enable_nestloop=off`, huge work_mem or parallel runs are diagnostic only; do not use as acceptance. Local hardware is not equivalent to hosted Free tier; report CPU/memory/disk constraints and unknowns. 20 ms simulated assumption is not actual region RTT. No target claims based on zero-result successful retrieval workload. Include intentional zero-result tests separately. No inference of production traffic distribution from synthetic workloads. Record sample count and variance; report min/median/max for five targeted diagnostic repeats, p95 only from appropriate full samples. Explain protocol RTT instrumentation and distinguish from SQL statements. If metric not measurable without unauthorized tooling, mark NOT MEASURED.

## Reviewer checklist (fresh context if supported)
Reviewer reads spec + current diff + raw test/measurement evidence, not just builder summary. Check scope/permissions, side effects, security, concurrent writes, schema/ORM parity, fixture isolation, exact query equivalence, test actually exercising changed branch, measured benefit versus noise, source/dataset/settings consistency, no secrets, README updates. Try a failing counterexample for each significant correctness claim. Report PASS / FAIL / BLOCKED with specific path/line or artifact. Failed review returns to builder within attempt cap; no self-approval. If no independent agent available label review non-independent. Do not create commits, PRs or remote evidence; human approval is outside this run.

## Stop conditions
Hard stop at deadline, unsafe DB identity, unauthorized side effects, unverifiable correctness in a dependent branch, or bounded attempts exhausted. Continue safe independent work. If mandatory goals unmet, save checkpoint and partial outcome. Do not label proposal or isolated result as accepted. Success marker from START_HERE only when every mandatory local gate actually passed; never as a scheduling signal or motivational target.
