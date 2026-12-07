# Kill-switch verification — publication de-publish (P8)

**Track F, Workstream D · JI-PROMPT-2026-12-08-04 · 2026-12-08 IST**
Disposable testing only; no hosted system touched, no real source
approved. Repo `repo-integration` read-only at HEAD `42d1d16…`
(preparation baseline; see §7 for baseline separation).

Status words: pass / fail / partial / estimated / not measured /
blocked. Every count below was measured in run 3
(`kill_switch_tests/logs/run3.log`, `results.json`); runs 1–2 were
harness-defect iterations (missing `url_policies` argument, then a
`SourceRow` attribute error) and are preserved in the logs as
superseded, not as product evidence.

## 1. Verdict per matrix row

| # | Row | Verdict | Counts (measured) |
|---|---|---|---|
| 1 | Search results | **partial** | DB layer: approve → 5/5 jobs (alpha 3 + beta 2); revoke alpha → alpha 0, beta 2. HTTP (record-loaded policy at dependency seam): same. Production wiring: **blocked** — routes still bind the empty `default_policy()` and `SOURCE_URL_POLICIES` is unpopulated (F-KS-01/02), so the production path publishes nothing today (fail-closed, positive path not measurable until wiring lands). |
| 2 | Direct detail endpoints | **partial** | DB `get_canonical_job`: found while approved, `None` after revoke. HTTP: 200 while approved → **404** after revoke (exact behavior: `NotFoundError`, same contract as closed/noncanonical). Production wiring blocked as row 1. |
| 3 | Existing cursors | **partial** | Pre-revoke cursor (page 1 = 2 alpha jobs, newest) continued after revoke: HTTP **200**, returned the 2 beta jobs, **0 alpha jobs, no 500, no contract error**. Keyset boundary + re-applied visibility predicate fail closed by exclusion. Production wiring blocked as row 1. |
| 4 | Caches | **pass** | Inventory: 3 `lru_cache` sites (`default_policy`, settings ×2); no HTTP `Cache-Control` on search or detail responses (measured `None`). Per-request record load: revoke effective on the **next HTTP request, no restart** (measured). Stale windows quantified in §3. |
| 5 | Concurrent extraction | **pass** | Mid-run de-publish (revoke committed while page 2 was gated): ingestion completed `success`; new jobs ext-a9/ext-a10 persisted; **0 alpha jobs visible** after (5 in DB, 0 served); beta 2 unaffected. Incomplete run (page-2 failure): outcome `partial`, pre-existing absent job stayed `open` — incomplete extraction closes nothing. Scope: ingestion-engine level (`ingest_listing`); queue-worker claim fencing is covered by the repo suite, not re-measured here. |
| 6 | Accidental republication | **partial** | Guards pass: backdated approve does **not** reactivate; duplicate approves deterministic; append-only trigger blocks UPDATE/DELETE; unknown decision rejected by DB check. Findings: synthetic source **is** publishable via an approve record (F-KS-03, fail for the "never publishable" expectation); `PENDING_PUBLICATION_SOURCES` not enforced (F-KS-04); `source.enabled`/`tenant_status` not consulted (F-KS-05). |
| 7 | Resume-matching exposure | **not measured** | Track C interfaces do not exist yet. Pending integration checks listed in §5; never passed by inference. |

Positive control held throughout: beta's 2 jobs stayed visible in
every post-revoke assertion, and every absence claim was preceded by
a nonzero presence count on the same identity conditions (same DB,
same source keys `kstest-alpha`/`kstest-beta`, same client).

## 2. Environment proof (measured)

- PostgreSQL **16.15** (Ubuntu 16.15-0ubuntu0.24.04.1), fresh
  cluster `/tmp/trackf-killswitch-pg16`, port 55433, database
  `jobindex_test_disposable` (sibling `pg16-data` untouched).
- Alembic revision **0024_s7_coverage** (explicit target), platform
  count **78** after seed.
- S1-style grants applied (`kill_switch_tests/grants.sql`, mirrors
  the S1 workflow block): `search_reader` denied on
  `publication_approval_record` (**42501 measured** — policy loading
  must run on the operational session, F-KS-07).
- Search reads ran through the least-privilege `search_reader`
  session factory (REPEATABLE READ, read-only), mirroring
  `tests/db/test_search.py`.
- Repo regression cross-check: `test_publication_recording_db.py` +
  `test_publication_policy.py` + `test_publication_recording.py` —
  **31 passed** against the same disposable DB.
- Final DB state: 8 jobs, 15 approval records (9 approve / 6
  revoke), 2 fetch runs (1 success, 1 partial), 2 visible (beta).

## 3. Cache and stale-window measurements (row 4 detail)

- `default_policy()` is `lru_cache(maxsize=1)` and returns the empty
  policy; identity-stable across calls (measured). Record changes
  have **no effect** on it — by design, until wiring replaces it.
- With per-request record loading (the seam used in rows 1–3), a
  committed revoke excluded alpha on the very next HTTP request:
  stale window = **0 requests** beyond the revoke commit.
- A **stale policy object** on a fresh snapshot still authorized
  alpha (5/5 jobs): if the future wiring caches the policy per
  process, the stale window lasts until reload/redeploy. Wiring
  must load per request or carry a bounded TTL with recorded
  acceptance (F-KS-06).
- In-flight snapshot: a search transaction opened before the revoke
  kept alpha for that attempt (resolution and search both saw
  alpha); the next transaction excluded it. Bounded staleness = one
  in-flight attempt, itself bounded by the request deadline —
  consistent with `test_revocation_applies_at_snapshot_boundary`.
- HTTP layer: no `Cache-Control` header on search or detail
  responses (measured); no other cache layer exists in `src/`
  (grep: only the 3 `lru_cache` sites above). CDN/browser caching
  of API responses is therefore governed by client defaults, not
  by JobIndex headers — recorded for the security register
  (consider explicit `no-store` on search responses at wiring
  time; not measured as a defect here).

## 4. Findings (defect reports, not workarounds)

Cross-reference IDs for the Track F security findings register.
Remediation ownership: wiring findings belong to the activation
implementation change (separately approved); this workstream does
not implement competing changes.

- **F-KS-01 — Record-backed policy not wired into routes.**
  `search_routes.py` binds `Depends(default_policy)` (empty) at all
  four routes; `load_publication_policy` has no production caller.
  Measured: with approve records committed, unmodified HTTP search
  returned 0 jobs / detail 404. Fail-closed today; blocks every
  positive-path activation claim until wired.
- **F-KS-02 — Search-path URL policies unpopulated.**
  Routes pass `SOURCE_URL_POLICIES` (per-source registry), which no
  production code populates; the Phase H platform registry
  (`db/url_policies.py`) is consulted only by ingestion. Measured
  (`check_url_policy_wiring.py`): record-loaded policy + approved
  beta → HTTP search 0 jobs, sources 0, because occurrences fail
  URL validation without a per-source policy. Fail-closed; blocks
  positive path. Wiring must populate per-source policies (or
  consult the platform registry) in the same change as F-KS-01.
- **F-KS-03 — Synthetic validation sources are publishable.**
  No denylist guard exists in `record_publication_decision`,
  `build_policy_from_records`, or `resolve_approved_source_ids`.
  Measured: approve record for tenant `synthetic-validation` →
  its job became visible; revoke → invisible again. Exclusion
  today rests entirely on nobody recording an approval. The
  hosted validation source (`greenhouse-__phase5a_cloud_validation__`)
  needs either a code-level guard or a recorded standing EXCLUDE
  decision enforced by process (SOURCE_EVIDENCE.md §4).
- **F-KS-04 — `PENDING_PUBLICATION_SOURCES` not enforced.**
  Measured: an approve record for `greenhouse/figma` on the
  disposable DB made `greenhouse-figma` approved despite the
  pending set. The set is informational; the U-03 per-source
  approval process is the only gate. Acceptable if the process
  holds; record so nobody mistakes the constant for a control.
- **F-KS-05 — `source.enabled` and `tenant_status` not consulted
  by publication resolution.** Measured: beta stayed visible with
  `enabled=false` and with `tenant_status='candidate'`. This
  matches the documented design (`source.enabled` is the
  extraction switch, never a publication permission), but the
  operational consequence must be explicit in runbooks: **the
  kill-switch is a revoke record, not disabling extraction**;
  disabling a source does not de-publish it.
- **F-KS-06 — Stale-policy window if wiring caches.** See §3.
  Per-request loading measured at 0-request staleness; a cached
  policy object authorizes until reload. The wiring change must
  choose per-request loading (records table is one row per human
  decision; load cost is small) or record a bounded-TTL acceptance.
- **F-KS-07 — Policy loading cannot run on the search role.**
  `search_reader` is denied on `publication_approval_record`
  (42501, by grant design). Wiring must load the policy on the
  operational session and pass the policy object into the search
  path; do not "fix" this by granting the reader access.

## 5. Pending integration checks (not measured)

1. **Production wiring re-run (F-KS-01/02):** after the wiring
   change lands, re-run rows 1–3 against the unmodified app (no
   dependency overrides, no manual `SOURCE_URL_POLICIES`
   population). Rows 1–3 upgrade from partial only on that
   evidence.
2. **Track C resume-matching (row 7):** after Track C integration —
   (a) matched results include only publication-approved sources;
   (b) de-publish removes the source's jobs from match results,
   match counts and any skill-frequency/metadata surfaces;
   (c) pre-revoke match cursors fail closed; (d) restricted-source
   skills never influence score/rank/presence (Track C M17/M22
   tests are the primary evidence; this row re-verifies the
   publication interaction).
3. **Hosted positive-path (H3):** per-source V1/V5 checks in
   Preview after hosted 0022–0024 + wiring + U-03 approvals.
   Hosted behavior is **not measured** by this disposable work.
4. **Queue-worker kill-switch:** de-publish racing the
   claim-fenced worker finalize path (this run exercised
   `ingest_listing` directly). Re-run row 5 through the worker
   harness when Track B's limiter/persistence disposition lands.

## 6. How to re-run

`kill_switch_tests/README.md` — fresh DB per run via
`setup_db.sh` (records are append-only, so runs cannot share a
DB), then `run_kill_switch.py`. Verdicts land in `results.json`.

## 7. Baseline separation

- **Preparation baseline (this run):** repo HEAD `42d1d16…`,
  disposable PG16 at 0024. All verdicts above describe this code.
- **Gate 0:** preservation + operator pass (measured); fresh S1
  run 47900828363 at `e17b5633…` completed successfully (both
  legs green); Track A final acceptance approved by Uzair
  2026-12-08 01:21 IST — **Gate 0 pin is `e17b5633…`**
  (supersedes this document's earlier "pin pending" wording,
  written before Track A's verification record landed). This
  run's preparation baseline `42d1d16…` is the local checkpoint
  commit on the preserved content; verdicts must still be
  revalidated at the final release candidate (next bullet).
- **Final release candidate:** readiness must be revalidated
  against the exact approved final candidate after sibling-track
  integration (Tracks B/C/E changes touch limiter, schema and
  storage paths adjacent to publication). Rows 1–6 re-run at that
  pin; row 7 runs after Track C lands.
- **Deployed revision:** hosted remains 0021, extraction off, zero
  approvals — nothing in this document describes hosted behavior.

Skipped/not checked: hosted anything (blocked by authorization);
PG17 leg (PG16 only here; S1 covers PG17 in CI); queue-worker
fencing race (pending check 4); browser/CDN cache behavior beyond
response headers; load/concurrency beyond one gated ingestion.
Risk: rows 1–3 are partial until the wiring change is re-run
unmodified — do not cite them as production kill-switch proof.
