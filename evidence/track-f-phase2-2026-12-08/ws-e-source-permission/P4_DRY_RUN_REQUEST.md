# P4 dry-run execution request — figma + boulevard (request only)

**Status: REQUEST — not executed, not authorized.**
**Prepared:** 2026-12-08, Track F WS-E (JI-PROMPT-2026-12-08-06).
Execution requires Uzair's named dry-run approval (live requests
to a third party) **and** the G-16 prerequisite below. The
dry-run grants no publication, derivation, or retention rights;
it produces field-completeness + URL-policy sample evidence for
the P3/P4 pack items only.

## Purpose

Fresh P4 evidence per Phase H packs §2.5/§3.5: listing
completeness vs `meta.total`, mandatory-field completeness,
`absolute_url` policy pass rate + host/path distribution,
sampled apply-link reachability, payload size/duration. S3
evidence (2026-11-28) is stale and cannot be cited as current.

## Prerequisite (hard gate)

**G-16 real contact User-Agent.** Current default is the
placeholder `JobIndexBot/0.1 (+https://example.invalid/jobindex; …)`
(measured, WS-D §0). No dry-run request may be sent until the
UA carries a real contact URL/address approved by Uzair. The
dry-run uses that UA verbatim on every request.

## Exact request plan

Board listing fetches (2 requests total):

1. `GET https://boards-api.greenhouse.io/v1/boards/figma/jobs?content=true`
2. `GET https://boards-api.greenhouse.io/v1/boards/boulevard/jobs?content=true`

Reachability sample (bounded):

3. HEAD requests (fallback single GET on 405/501) on sampled
   `absolute_url` values from the two listings: ≤10 figma URLs
   (deterministic sample: first 10 by listing order after
   sorting by job id) and ≤10 boulevard URLs (all if the
   listing has ≤10 jobs; else first 10 by the same rule).

Budget: **≤22 requests total** (2 board GETs + ≤20 probes),
**≤0.5 rps**, concurrency 1, single attempt per URL, one 429
backoff honoring `Retry-After` permitted per URL (a second 429
stops the run). One run only; any re-run needs a new request.
No other endpoints. No application POSTs. No authentication.

## Data handling (persist-nothing)

- Fetch + validate only, on a disposable target (reuse the
  `assess_greenhouse_listing` split). Nothing is written to any
  hosted or local product database; no source rows, jobs, or
  occurrences are created or updated.
- Description text is parsed transiently for field-completeness
  checks and **not** written to evidence artifacts, logs, or
  disk beyond the process lifetime. **No skill derivation is
  performed** (derive cell is uncertain — derivation during the
  dry-run would itself breach fail-closed).
- Retained evidence (aggregates only): per board — listing
  count vs `meta.total` (equality or itemised mismatch),
  rejected count + reason classes, per-field completeness %
  (title/company/location/apply-link), `absolute_url`
  host + path-prefix distribution and URL-policy pass rate with
  every failure itemised, payload bytes, fetch duration;
  reachability sample: URL host/path class + status code per
  probe (no page bodies retained).

## Acceptance criteria

- `meta.total` equality per board, or every mismatch itemised
  with disposition.
- Mandatory-field completeness ≥95% each (figma: ≥20-job sample
  — full listing used; boulevard: full listing if <20 jobs,
  percentages over the full board).
- URL-policy pass rate 100%, or every failing URL itemised with
  disposition (extend policy with evidence, or leave invisible
  fail-closed).
- Reachability: status codes recorded for every probe; any
  non-2xx/3xx result itemised (reachability failure does not
  fail the dry-run; unrecorded results do).

## Stop conditions (any one stops the run immediately)

- HTTP 429 after the single permitted backoff; any 403/401
  (access posture changed — stop, do not retry around it).
- robots.txt change disallowing `/v1/boards/` (re-fetch robots
  first; if disallowed, do not run).
- Response shape materially different from the documented
  schema (stop and report; do not adapt the fetcher live).
- Any request would exceed the ≤22 budget.

## Sequencing and approvals

1. Uzair approves the G-16 contact UA value (separate small
   decision; WS-B owns the settings change under -06).
2. Uzair approves this dry-run request by name (live-request
   approval). Suggested wording: "Approve P4 dry-run per
   P4_DRY_RUN_REQUEST.md (≤22 requests, persist-nothing) for
   figma and boulevard."
3. Execution (operator or agent per approval wording) attaches
   the aggregate evidence to the P2 records as a P4 addendum;
   P3 sample verification closes or itemises failures.
4. U-03 publication decisions remain separate and later; P4
   evidence alone approves nothing.

Relationship to QF-01: the dry-run is a *collection* act for
validation purposes. It is requested under the documented-API +
robots-unrestricted basis recorded in the P2 records, at
minimal volume, persist-nothing, derivation-free. If Uzair
prefers employer clarification to land first, the dry-run waits
— the request stands either way, and Track C fixture work is
unaffected.
