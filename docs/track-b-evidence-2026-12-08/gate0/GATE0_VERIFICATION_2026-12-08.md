# JI-PROMPT-2026-12-08-01 — Gate 0 Verification (Track A, read-only)

Checked 2026-12-07T19:39:22Z. Repo `khanuzair-f15/ATS`, branch
`final-backend-integration`. Skills: @ponytail, @karpathy-guidelines (both available,
read and followed); evidence-labelled reporting (pass / fail / partial / estimated /
not measured / blocked). No S1 dispatch, push, or GitHub/Vercel/Supabase mutation was
performed by this track.

## Gate 0 verdict: blocked

The pin candidate `e17b5633cc5d720f7e91a4737274c40c62271520` is fully verified
(Q1–Q3 pass). Gate 0 cannot pass until fresh S1 reads back green on PG16+PG17 at
that SHA (Q4). **Single unblocking action:** Uzair dispatches
`s1-postgresql-verification.yml` (`workflow_dispatch`) on ref
`final-backend-integration` at HEAD `e17b5633…`; both legs green (guard 247,
migration `0024_s7_coverage`) establishes the pin. No code changes may start before
that read-back (Gate 0 sequencing, M2).

## Q1 — -06 preservation at e715be2 re-confirmed: pass

- `list_commits` chain: `e17b5633 → e715be2 → c9fe125 → fb0bc62`, 0 intermediates.
- `get_commit e715be2`: PERF-repairs message, stats +2456/−371, 30 files listed
  (known `get_commit` 30-file cap; reconciled in Tracks A–E: +523/−1 = the two
  `tests/db` files).
- Tracks A–E preservation gate PASS stands (32/32 remote blobs exact; tree diff
  exactly the 32 manifest paths, 384→386 files). Cheap read-back showed no
  contradiction, so the full 32-blob audit was reused, not redone.
- Direct new-vs-local full traversal remains **not measured** (pre-existing label:
  equality derived from changed-set + blob + base evidence; snapshot preserves file
  bytes, not the 11 local commits as ancestry).

## Q2 — Operator commit e17b5633 fully verified: pass

- HEAD of `final-backend-integration` = `e17b5633cc5d720f7e91a4737274c40c62271520`
  (2026-12-07T19:29:21Z, "S1 guard: EXPECTED_DB_TEST_COUNT 239 -> 247").
- Ancestry `e17b5633 → e715be2 → c9fe125`, 0 intermediates.
- `get_commit`: stats +1/−1; files exactly 1 —
  `.github/workflows/s1-postgresql-verification.yml` (modified). Corroborated by
  Track F full-tree compare (386→386 files, exactly 1 changed path).
- S1 blob at `e17b5633` = `3351624a7dd94eb98603381e59da7aa613d6896f` (expected);
  at `e715be2` = `bfff8468cf40e57e7783cffe7745ec8e1eb88c1a`.
- Guard line read from landed S1 content: `EXPECTED_DB_TEST_COUNT: "247"`.
- Other workflow blobs unchanged at both refs: S4
  `aa8fc9c7cde3776ab0c6c197cecfe8a71212ed34`, workflows README
  `c6746ac52055848d6bf8bee75dd3d3d21a4082b8`.
- `main` HEAD = `58ba693eab9ca00247d7d00be57c3cf749f409ac`; open PRs = 0.

## Q3 — Zero Vercel deployments for e17b5633: pass (re-measured)

Project `jobindex-staging` (`prj_Q7Qs7Mg44tCy4RzpcaLmgjj743LC`):

- `list_deployments` sha=`e17b5633…` at 19:39:00Z: pagination count **0**, empty.
- `list_deployments` since=1796671761000 (commit time): count **0**.
- Consistent with Track G (19:31:42Z / 19:32:38Z / 19:36:36Z, all 0; newest
  deployment remains `dpl_5diF58S8…` READY at `becb9657`).
- Literal `commandForIgnoringBuildStep` value: **not measured** (no connector read
  route exposes it); only the zero-deployment outcome was measured.

## Q4 — Fresh S1: blocked (execution not measured)

- The GitHub MCP tool catalog contains **no Actions/workflow-runs read tool**
  (checked via `list-tools` this run), and the local `gh` CLI is unauthenticated,
  so this agent has no route to list runs. No S1 run evidence for `e17b5633` exists
  in workspace evidence; operator verification (19:36Z) records dispatch as the
  next gate. S1 execution is therefore **not measured**; no run ID/URL/leg verdicts
  are claimed. S1 was not dispatched by this agent.

Dispatch-ready parameters (from landed workflow bytes at `e17b5633`):

| Parameter | Value |
|---|---|
| Workflow file | `.github/workflows/s1-postgresql-verification.yml` |
| Event | `workflow_dispatch` |
| Ref | `final-backend-integration` |
| Expected HEAD SHA | `e17b5633cc5d720f7e91a4737274c40c62271520` |
| Guard | `EXPECTED_DB_TEST_COUNT = 247` (asserted per leg) |
| Matrix | PostgreSQL `16`, `17` |
| Migration target | `0024_s7_coverage` (upgrade → downgrade base → re-upgrade asserted) |
| Acceptance | Both legs fully green at tested SHA `e17b5633` |

After dispatch, send the run ID/URL for read-back: tested-SHA pin check, both leg
verdicts, DB counts (247/247) and migration revision (0024).

## Skipped / not measured

Full 32-blob re-audit (reused Tracks A–E); direct new-vs-local traversal (not
measured, pre-existing); Vercel guard field value (not measured); S1 run listing
via Actions API (no connector route); hosted state not re-measured here. Risk to
know: blob/ancestry equality proves the pin candidate is exactly the intended
bytes; it does not prove S1 will pass — the fresh PG16/17 run establishes that.

## Evidence

- `gate0_result.json` — structured verdicts + raw-file SHA-256s.
- `raw/` — connector read-backs (list_commits, get_commit, get_file_contents,
  list_pull_requests, Vercel list_deployments).
- Reused: `../../perf-repair-2026-12-07/preservation-verification-2026-12-08/`
  (Tracks A–E; operator-verification Track F/G).
