# Promotion procedure — exact-SHA revision (F-R07 / M8, JI-PROMPT-2026-12-08-06)

Supersedes the sequencing in `PROMOTION_DECISION_SHEET.md` P-1/P-8/
P-10/P-12 where they conflict. Decision D8 (Uzair, -06 approval):
fast-forward preferred, subject to actual branch-protection
compatibility and exact-SHA verification; no protection bypass.

## The five identities (all recorded, never conflated)

| Identity | Meaning |
|---|---|
| RC SHA | Final integrated release candidate: S1-green, benchmark-measured |
| CI-accepted SHA | SHA with green S1 (PG16+PG17) at the required guard count |
| Benchmark SHA | SHA the hosted benchmark verdict binds to |
| Deployment-source SHA | SHA Vercel is told to build for production |
| Deployed SHA | SHA of the production deployment actually serving |

Promotion is valid only when RC = CI-accepted = benchmark =
deployment-source = deployed, **or** every inequality is closed
by re-verification at the differing SHA before traffic. The
promotion record binds all five plus the hosted DB revision as
six distinct fields.

## Route (fast-forward preferred)

1. **Preconditions:** RC frozen; S1 green at RC; benchmark verdict
   at RC (U-06); hosted schema at the RC migration head
   (pack S4 verified); deployment guard (`exit 0` Ignored Build
   Step) still active.
2. **Protection compatibility check (operator step, before any
   merge):** Uzair reads `main` branch protection / rulesets in
   GitHub Settings (the Muse GitHub connector exposes no
   branch-protection read route — verified 2026-12-08 against
   the MCP tool catalog; state is therefore **not measured**
   until this step). Confirm: fast-forward push of RC onto
   `main` is permitted by the rules in force (no required merge
   commit, required checks satisfiable by the RC's existing S1
   run or re-runnable at the same SHA). If protection requires a
   merge commit or PR flow that creates a new SHA, use the
   merge-SHA route below — never bypass.
3. **Fast-forward:** `main` advances to the RC SHA (no new
   commit). Deployment-source SHA == RC by construction.
4. **Merge-SHA route (only if protection requires it):** merge
   creates SHA M ≠ RC. M is a new candidate: dispatch S1 at M;
   production build stays guarded (Ignored Build Step active)
   until S1 at M is green **and** the tree diff RC→M is proven
   empty (merge of identical trees) or benchmark-relevant diffs
   are re-measured. Only then clear the guard for M's build.
   An unverified merge commit never triggers a production build.
5. **Guard handling:** guard recorded before/after; cleared only
   for the exact accepted candidate's build; restored after
   (P-2 restore-after) unless retired by decision.
6. **Deploy + verify:** production deployment created from the
   accepted SHA; P-10 verification against production
   (SSO-gated): deployment id + SHA == accepted SHA, hosted DB
   revision == RC head, smoke checks, `/readyz`.
7. **Record:** six-field promotion record archived; any SHA
   inequality discovered post-deploy is a promotion defect —
   rollback per P-11 using measured app×schema cells
   (F-R09 matrix), never the pairing assertion alone.

## Compatibility proof obligation

At the authorized promotion gate, the procedure's GitHub/Vercel
compatibility is proven by the observed behaviour of steps 2–6
(protection read-back, guard behaviour, deployment SHA
read-back) — not assumed from this document. Repository-settings
changes, merges and deployments remain unauthorized until U-07.
