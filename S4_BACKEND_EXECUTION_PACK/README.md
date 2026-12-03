# JobIndex — S4 backend execution pack

One bounded execution session, covering the existing S4-D repair work, the unfinished I.11 acceptance tasks, and all 14 backend brainstorming areas (BS-01 through BS-14). **No frontend.** This is an instruction pack, not executable code, a migration, or evidence of completed work.

## Start
1. Extract the ZIP into `D:\ATS-s4-search-website` so that `S4_BACKEND_EXECUTION_PACK\START_HERE.md` exists.
2. Open the local coding agent in that worktree. Stop any other agent writing to the same worktree or disposable database; do not kill unrelated processes.
3. Give the agent the text in `START_HERE.md`. If its native goal command exists, the same goal may be used through it. Do not schedule repeating time-based prompts.
4. The agent reads the remaining files, implements authorized changes, gathers evidence and checkpoints before its deadline. No live service writes or automatic release.

## Contents
- `START_HERE.md`: single entrypoint, time limit and outcome.
- `RULES.md`: scope, security boundaries, repository and database safeguards.
- `QUEUE.md`: dependency-ordered factory queue and execution budget.
- `TASK_SPECS.md`: implementation and verification specifications for every queue item, including all BS IDs and I.11 A–J.
- `VERIFICATION.md`: shared measurement, correctness, reviewer and acceptance contract.
- `EVIDENCE_TEMPLATE.md`: durable status, reports and next-session checkpoint format.
- `CONTEXT.md`: source-derived findings and historical facts versus unverified reports.

## How the loop engineering notes are applied
The supplied notes distinguish a goal-driven single-feature loop, an outer queue with a fresh reviewer and human approval, and optional remote operation. This pack uses levels 1 and 2: written goals, implementation, objective verification, independent review, bounded correction, then advancement to the next eligible item. Where separate agents are unsupported, a fresh-context review is explicitly labelled non-independent. Remote operation is not necessary. The example's branch/PR/merge/deploy workflow is replaced with local diffs and a human review package because remote writes are not authorized. No additional software installation is required.

Every area is in scope for evidence-backed implementation or a justified disposition. Mutually exclusive alternatives are **not** all to be implemented. Experimental architecture remains isolated pending adoption approval. An incomplete checkpoint is a legitimate result if the 5–6 hour window is insufficient; do not manufacture success.
