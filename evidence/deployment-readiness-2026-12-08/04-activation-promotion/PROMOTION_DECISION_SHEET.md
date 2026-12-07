# Promotion decision sheet (Track F WS-E, JI-PROMPT-2026-12-08-04)

**Status: decision sheet prepared; no promotion authorized or
performed.** Each decision lists options, accept/reject
consequences, a recommendation, and whether it is decidable now or
gated on named evidence. Promotion itself (U-07) remains Uzair's
explicit go-live approval after the activation gates
(`ACTIVATION_GATES.md`) and the U-06 benchmark decision
(`BENCHMARK_PACK.md` §8).

Status words used here, and only these: pass / fail / partial /
estimated / not measured / blocked.

Baselines (amendment 3): promotion promotes the **final integrated
release candidate (RC)** — sibling change sets landed, S1 green at
that SHA — never the -06 preparation baseline by default. The
deployed revision after promotion is recorded (deployment id +
SHA + hosted DB revision) and every verification below binds to
that record.

> **ERRATA (2026-12-08, JI-PROMPT-2026-12-08-06 WS-F, F-R07/M8/D8):**
> P-1 Route A sequencing, P-8 timing, P-10 check 1 and P-12
> step 4 are superseded by `PROMOTION_PROCEDURE_EXACT_SHA.md` in
> this folder: fast-forward preferred (RC SHA deploys), merge-SHA
> route requires S1 at the merge SHA before the guard clears,
> five SHAs + DB revision reconciled as six fields. Original
> text preserved below.

## P-1 — Promotion route: Route A merge vs Route B branch switch

- **Route A (recommended):** merge `final-backend-integration` →
  `main`; the merge push triggers the production build; S1 runs on
  the merge; `main` becomes the single production truth.
- **Route B:** change the Vercel Production Branch to
  `final-backend-integration`; no merge.
- **Accept A / reject B consequence:** one merge decision; history
  shows the integration lineage; branch protection (P-8) has a
  meaningful target. Rejecting A (choosing B) leaves `main`
  permanently stale and makes every future integration push a
  production deploy — a standing footgun for a solo operator.
- **Status: decidable now** (the choice costs nothing until
  executed; execution is gated on the RC + P-2 guard decision).

## P-2 — Ignored Build Step guard: retire vs restore

Current state: `commandForIgnoringBuildStep = "exit 0"` restored
and behaviourally confirmed (no deployment record for push SHAs —
pass, measured). With the guard at `exit 0`, **no** git push
builds anything, including a Route A production merge.

- **Option retire:** permanently clear the guard at promotion;
  auto-builds thereafter (every `main` push deploys production).
- **Option restore-after:** clear the guard for the promotion
  build, then restore `exit 0`; future production builds are
  deliberate, manual-guard operations.
- **Either way:** record the guard value before and after (readable
  route), and verify behaviourally — a git-triggered deployment
  record for the promotion SHA (build ran), then, if restored, no
  deployment record for the next non-production push. A settings
  read-back alone is partial evidence; the deployment record is
  the measurement.
- **Recommendation:** restore-after for the first promotion (keeps
  the Phase G safety posture while production behaviour is new);
  retire only once production change cadence justifies auto-builds.
- **Status: decidable now; execution gated on promotion.**

## P-3 — Production environment matrix (names only)

Production envs are a separate Vercel target; nothing carries over
from Preview automatically. Values are entered by Uzair from his
password manager; Muse verifies names/scopes read-only, never
values.

| Variable | Production rule | Type |
|---|---|---|
| `PGSSLROOTCERT` | `/var/task/certs/prod-ca-2021.crt` (same bundled CA as Preview) | plain |
| `JOBINDEX_DATABASE_URL` | Operational URL (session pooler 5432, `ssl=verify-full`); role per P-3a | sensitive |
| `JOBINDEX_SEARCH_DATABASE_URL` | `search_reader` via transaction pooler 6543, `prepared_statement_cache_size=0`, `ssl=verify-full` | sensitive |
| `JOBINDEX_SEARCH_LIMITER_DATABASE_URL` | `search_limiter` via session pooler 5432, `ssl=verify-full` | sensitive |
| `JOBINDEX_SEARCH_CURSOR_SECRET` | **New production-only secret** (never reuse the Preview value); rotation invalidates outstanding cursors — acceptable at launch (no production cursors exist). Track C consumes this contract (DEP-C-21). | sensitive |
| `JOBINDEX_REAL_EXTRACTION` | `0` at promotion. Extraction stays hard-off until the U-04 activation gate; flipping to `1` is an activation act, not a promotion act. | plain |
| `JOBINDEX_USER_AGENT` | Production contact UA with a real contact address (not `example.invalid`); set correctly at promotion so activation never inherits a placeholder. | plain |
| `JOBINDEX_CRON_SECRET` | Per P-4 decision. | sensitive |

Not set in production: `JOBINDEX_SEARCH_LIMITER_MODE` (S4-only),
benchmark variables, any automation-bypass secret (count stays 0 —
standing rule; any future token is single-purpose, created and
revoked inside one authorized task).

- **P-3a — operational role (U-15):** replace `postgres` in
  `JOBINDEX_DATABASE_URL` with a dedicated minimal readiness role
  (recommended; small separately-approved change with G5-style
  negative tests), or record explicit acceptance of the
  owner-credential-in-env exception. Rejecting the hardening
  without recording acceptance leaves an owner credential in a
  production env by inertia — the sheet requires the acceptance
  to be a decision, not a default. **Status: decidable now;
  implementation gated on its own approval (WS-C pack).**

## P-4 — `JOBINDEX_CRON_SECRET`: Option 1 / 2 / 3

The secret gates `POST /api/extract`, `GET /api/monitoring/*`,
`GET /api/diagnostics/runtime` and the strategy maintenance
endpoint (fail-closed when unset — pass, measured in G7).

- **Option 1 — leave unset at promotion.** Search goes live;
  extraction and all operator diagnostics stay dark. Consequence:
  monitoring (P-6) has no diagnostics data source until the secret
  is set. Safest for a search-only launch.
- **Option 2 — set it, schedule nothing (recommended).**
  Diagnostics callable by Uzair with the bearer secret; extraction
  still blocked independently by `JOBINDEX_REAL_EXTRACTION=0`
  (two switches, defense in depth). Monitoring visibility from day
  one; activation still needs the separate U-04 flip.
- **Option 3 — set it + Vercel Cron.** Only meaningful at
  activation. Note the name bridge: Vercel Cron sends
  `Authorization: Bearer <CRON_SECRET>` from a `CRON_SECRET` env;
  the app reads `JOBINDEX_CRON_SECRET` — the bridge/adapter is
  **not measured** and must be verified before relying on it.
  Standing scheduler decision is pg_cron primary; Option 3 is not
  adopted at promotion.
- **Status: decidable now** (Option 2 recommended); the secret
  value is operator-entered at promotion, never recorded here.

## P-5 — Domain / SSO exposure

- **(a) SSO-gated launch (recommended first):** promote, verify
  production behind SSO (`all_except_custom_domains` keeps
  `*.vercel.app` gated), then decide public exposure separately.
  Separates first-production-build risk from first-public-traffic
  risk.
- **(b) Custom domain:** public immediately (custom domains are
  exempt from this SSO mode); needs DNS + domain purchase if none
  owned (paid step, own approval).
- **(c) Disable SSO for production:** public on the `vercel.app`
  URL; Preview stays protected only if protection scope is re-set
  to Preview-only — exact Vercel semantics **not measured**,
  verify at execution.
- Rate limiting (60/min/IP) is already enforced (pass, measured
  hosted), so exposure risk under (b)/(c) is bounded — but there
  is no reason to combine the two firsts.
- **Caveat carried into P-6:** while SSO-gated, external uptime
  checkers receive 302, not application health.
- **Status: decidable now** (recommend (a), then (b) as the public
  step); (b) purchase gated on its own approval.

## P-6 — Monitoring minimum

Principle: use what exists (Supabase Reports/Logs, Vercel logs,
`/healthz`, `/readyz`, `/api/monitoring/*`,
`/api/diagnostics/runtime`) before buying anything.

- **Uptime check route while SSO-gated:** external checkers get
  302 (P-5 caveat), so the minimum is an authenticated or
  operator-side check of `/readyz` (and `/healthz`) at 1–5 min
  cadence with alerting to the P-6 destination; external checks
  start at public launch. Setup status: **not measured** (to be
  built at promotion; a Muse cron hitting the URL under SSO
  session constraints is one candidate route — its reliability is
  measured at setup, not assumed).
- **Grafana one-click (U-14):** Supabase's Grafana Cloud
  integration (all plans; 200+ metrics, alerting; free-tier
  retention — dated external fact, re-verify) closes the
  "dashboards don't page" gap. It shares metrics (not data) with
  Grafana Cloud — a data-sharing decision for Uzair, not a
  default. **Status: decidable now.**
- **Alert destination:** email vs chat vs both — Uzair's choice;
  the sheet requires one named destination before promotion, plus
  the daily-digest habit during activation batch weeks (weekly
  otherwise) recorded as an operator runbook item.
- **Signal thresholds (starting points, from WS6 Packet 3):**
  5xx >1% over 10 min; search 503s >5 in 10 min; `/readyz` 2
  consecutive failures; function p95 >2 s sustained (diagnostic
  baseline warm median 412 ms via proxy — diagnostic only, not
  the 300 ms gate); DB connections >45/60 sustained, limiter
  session pool >10/15; 429 rate >10% of search requests; DB size
  alerts bound to Track E's triggers (referenced, not finalized
  here); backup freshness >8 days without a verified backup;
  `pg_stat_ssl` spot check after any SSL change.
- **Status: decidable now** (tool + destination); live wiring
  gated on promotion + P-4 Option 2 for diagnostics signals.

## P-7 — S4 route decision (CI-13)

S4 was deferred by route (c) under -05; S4 acceptance is **not
claimed**. `workflow_dispatch` for S4 against the integration
branch was unavailable without a `main` change; the tag route
would run unauthorized diagnostic-50000.

- **Options:** (i) after a Route A merge, dispatch S4
  `diagnostic-10000` from `main` (dispatchable once workflows
  live on the default branch); (ii) keep S4 deferred and rely on
  the BENCHMARK_PACK protocol as the performance evidence (S4
  10K diagnostics are not acceptance and are never relabelled);
  (iii) operator workflow change to add a dispatch route (manual
  push; own approval). `full` and `diagnostic-50000` modes stay
  unauthorized under every option.
- **Recommendation:** (ii) now, (i) opportunistically after the
  merge — the benchmark pack, not S4, carries the promotion
  performance verdict.
- **Status: decidable now.**

## P-8 — Branch protection requiring S1

First S1 green exists (`c9fe125…`, run 47836387341 — pass), so
this is decidable now: require the S1 check on `main` (Route A)
so no merge lands without PG16+PG17 green at the merge SHA.
Consequence of rejecting: a future merge can land on red CI by
inattention. Settings change needs Uzair's approval; it is not
part of the merge itself.
**Status: decidable now; execution gated on Route A + approval.**

## P-9 — Supabase / Vercel Pro timing triggers (U-11)

- **Supabase plan tier of `jobindex-staging`: not measured** —
  dashboard check named as the first step (Free projects pause
  after ~1 week of inactivity — dated external fact; pre-launch
  inactivity makes this a live risk if the project is on Free).
  Pro ($25/mo/org — dated external fact, re-verify at purchase)
  removes pausing and adds managed daily backups (7-day
  retention); it does not replace off-platform logical backups
  (managed backups die with the project).
- **Triggers (pre-committed, not drift):** Supabase Pro at the
  DB-size/egress tier trigger (Track E T-S4 class) or at public
  launch, whichever first; Vercel Pro at commercial launch / CPU
  trigger; PITR add-on only if activation write volume makes a
  lost batch day expensive (deferred today — re-derivable job
  data keeps logical-backup RPO acceptable, estimated).
- **Status: gated** — tier check first (operator dashboard read),
  purchases each need their own approval; pricing re-verified at
  decision time.

## P-10 — Promotion verification (script shape)

Run against production immediately after the promotion build,
SSO-gated, G7-checker shape; archive results as the promotion
record. Collect-all: every check runs, all failures reported
together.

1. Identity: deployment id + SHA == RC; hosted DB revision ==
   expected head; guard value before/after recorded (P-2).
2. `/healthz` 200; `/readyz` 200 DB-ok.
3. `/v1/jobs` empty-page contract (deny-by-default: zero
   publication approvals ⇒ empty public results are correct);
   `/v1/sources` + `/v1/coverage` deny-by-default shapes.
4. Limiter spot check on **one persistent connection**: 60×200
   with `X-RateLimit-Remaining` 59→0, 429 at request 61 with
   `Retry-After` + contract body; forged `X-Forwarded-For`/
   `X-Real-IP` cannot override trusted identity.
5. `POST /api/extract` fail-closed (503-class) with
   `REAL_EXTRACTION=0`; monitoring/diagnostics respond per P-4
   option (200 with secret under Option 2, 503 under Option 1).
6. Credential-leak scan clean over all responses; error-contract
   shapes (validation errors, 404/405) match the G7 contract.
7. Connection snapshot: backends vs `max_connections`, limiter
   pool vs 15 (G7 companion shape).
8. Env inventory read-back: names/scopes match P-3 exactly;
   bypass count 0; SSO state matches P-5 decision.

Any failure: A7 response (`ACTIVATION_GATES.md` G-G) — redeploy
prior known-good; DB untouched unless restore is invoked.
**Status: gated on promotion execution; script shape decidable
now.**

## P-11 — Rollback

- **App-only (first promotion):** no prior production deployment
  exists; rollback = remove the production deployment (domain
  serves nothing / prior state). Acceptable because P-5(a) means
  no public traffic exists yet. Later promotions roll back by
  promoting the previous production deployment / redeploying the
  prior production SHA.
- **App+schema pairing rule:** the backend lineage and the DB
  revision move together — a backend built for revision N never
  runs against revision N−1 schema and vice versa. Promotion
  itself carries no schema change (hosted schema moves only
  under G-E approvals), so promotion rollback is app-only unless
  a future migration is bundled — bundled migrations ship with
  their own backup/restore pairing (G-E discipline).
- **Data rollback:** restore from the verified logical backup
  (WS-B pack route); rehearsed at the pre-activation drill with
  timed RTO (estimated tens of minutes at 125K scale until the
  drill measures it).
- **Env rollback:** env changes apply to new deployments only;
  reverting an env means edit + redeploy. Cursor-secret rotation
  invalidates cursors (clients restart pagination; no data loss).
- **Status: decidable now** (posture); RTO **not measured** until
  the WS-B restore drill runs.

## P-12 — Promotion sequence (checklist, in order)

1. Preconditions: activation gates G-A…G-F pass on RC evidence;
   U-06 decision taken (benchmark pass, or option (b) NOT
   MEASURED recorded); fresh verified backup live; monitoring
   minimum ready (P-6); P-9 tier check done.
2. Guard: record value; clear per P-2 decision.
3. Envs: Uzair enters P-3 production envs; Muse verifies
   names/scopes read-only.
4. Promote: Route A merge (P-1); production build runs; record
   deployment id + SHA.
5. Verify: P-10 script against production (SSO-gated); archive
   the promotion record.
6. Guard final state: restore or retire per P-2; behavioural
   verification (deployment record evidence).
7. Public exposure: separate step per P-5 (custom domain or SSO
   change), with external uptime checks starting then.

## Decision summary

| # | Decision | Status |
|---|---|---|
| P-1 | Route A vs B | decidable now (recommend A) |
| P-2 | Guard retire vs restore-after | decidable now (recommend restore-after) |
| P-3a | Operational-role hardening vs recorded acceptance | decidable now; implementation own approval |
| P-4 | CRON-secret Option 1/2/3 | decidable now (recommend 2) |
| P-5 | Domain/SSO (a)/(b)/(c) | decidable now (recommend (a) first) |
| P-6 | Grafana data-sharing; alert destination; uptime route | decidable now; wiring gated on promotion |
| P-7 | S4 route | decidable now (recommend defer + post-merge dispatch) |
| P-8 | Branch protection requiring S1 | decidable now; execution gated on Route A |
| P-9 | Pro/PITR timing | gated on tier check (not measured) + purchase approvals |
| P-10 | Verification script shape | decidable now; execution gated on promotion |
| P-11 | Rollback posture | decidable now; RTO not measured until drill |
| U-06 | Benchmark gating (a)/(b) | gated on RC (BENCHMARK_PACK §8) |
| U-07 | Production promotion go-live | gated on G-A…G-F + U-06 + P-1…P-12 |

Skipped/not checked: no live Vercel/Supabase settings were read or
changed for this sheet; plan tier, SSO-scope semantics for option
(c), and the Vercel Cron secret bridge are not measured and are
named as execution-time verifications above. Dated external
pricing/limits (Nov 2026) must be re-verified at purchase time.
Risk: the two cheapest-looking shortcuts — promoting on the -06
baseline instead of the RC, and treating a settings read-back as
guard verification — are explicitly fenced by the baseline rule
and P-2's behavioural check.
