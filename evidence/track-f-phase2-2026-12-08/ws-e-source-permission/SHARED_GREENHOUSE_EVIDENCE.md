# Shared Greenhouse-layer documentary evidence (P2)

**Access date:** 2026-12-08 · **Reviewer:** Track F WS-E
(JI-PROMPT-2026-12-08-06). Public documents only. This file
records the Greenhouse (platform) layer; employer-layer evidence
is in the per-source records. Postings are employer content
served through Greenhouse infrastructure — platform evidence
alone can never grant derivation/retention rights over employer
content.

## 1. Job Board API documentation

Source: https://docs.greenhouse.io/job-board.html (accessed
2026-12-08).

- Purpose as documented: the API gives "easy access to a simple
  JSON representation of your company's offices, departments,
  and published jobs" so the customer can build its own careers
  pages (Introduction). The documentation is addressed to the
  Greenhouse customer, not to third-party aggregators.
- Authentication: only the application-submission POST requires
  Basic Auth; GET endpoints require no credential
  (Authentication section). Technical openness is recorded as
  feasibility, not permission.
- Terms/licence: the documentation page contains **no terms of
  use, no reuse licence, no redistribution statement, and no
  attribution requirement** (full-text searches for terms/rate
  language returned no matches in the fetched text). Third-party
  guides quote older "publicly available" wording; that phrase
  was **not found** in the current documentation text fetched
  2026-12-08, so it is not cited as evidence.
- Derivation/retention: the documentation is **silent** on
  processing descriptions into derived data and on storing
  derived data. Silence does not flip any M23 cell.
- Rate limits: the Job Board documentation publishes **no
  numeric rate limit** for GET endpoints (measured absence,
  2026-12-08). The documented `X-RateLimit-Limit` regime belongs
  to the separate Harvest API. "None published" is recorded;
  absence of a published limit is not an unlimited
  authorization — our conservative budget stands (0.5 rps
  per-source default, platform pacing 1 req/2 s, concurrency 1,
  429/`Retry-After` honoured).

## 2. Greenhouse Master Subscription Agreement (customer contract)

Source: https://www.greenhouse.com/master-subscription-agreement
(last updated 2026-02-01; accessed 2026-12-08).

- "Customer Data" expressly includes job descriptions entered
  into the services by the customer. Greenhouse retains rights
  in its Services; the customer's licence is for its internal
  recruiting use. The MSA binds Greenhouse↔customer; it grants
  **no rights to third-party aggregators** and confirms the
  employer is the content rights-holder for postings. No
  third-party derivation/retention grant found.

## 3. My Greenhouse User Agreement (scope-limited)

Source: https://my.greenhouse.io/users/agreement (accessed
2026-12-08).

- Scope: the agreement governs use of **My Greenhouse** (the
  candidate-facing service), by its own definition. Clause
  3(z) prohibits automated means (spiders/robots/crawlers) to
  access "the Services" so defined.
- Assessment: JobIndex does not use My Greenhouse accounts or
  that service; the Job Board API is a separate documented
  surface. The clause is therefore recorded as **scope-limited
  and not governing** Job Board API GETs, but it shows
  Greenhouse's expressed anti-automation posture in an adjacent
  service — one reason the clarification brief asks Greenhouse
  to confirm the Job Board API position expressly rather than
  leaving it to inference.

## 4. robots.txt (measured 2026-12-08)

- `https://boards-api.greenhouse.io/robots.txt`: `User-agent: *`
  with a single `Disallow: /embed/`. The `/v1/boards/…` API
  paths we use are **not disallowed**.
- `https://job-boards.greenhouse.io/robots.txt`: the disallow
  lines are present only as comments; **no active restriction**.
- Robots posture: **pass** for both hosts (no restriction on
  our routes). Per RFC 9309, robots rules are not access
  authorization — this resolves the robots dimension only and
  grants no collection/derivation/retention right.

## 5. Greenhouse-layer dimension summary

| Dimension | Greenhouse-layer evidence | Verdict |
|---|---|---|
| Collection | Documented public GET API for published jobs; robots unrestricted on API paths; no terms prohibiting third-party GET use found; docs addressed to customers building own careers pages | **partial** — documented-API basis exists; no express third-party aggregation permission |
| Derivation | No text addresses deriving structured data from descriptions | **not measured** (silence) |
| Retention | No text addresses storing derived data | **not measured** (silence) |
| Publication | No Greenhouse-layer grant or prohibition on third-party display found; MSA confirms employer content ownership | **partial** — employer layer + U-03 decide |
| Retention after withdrawal | No text found | **not measured** |
| Attribution | No imposed phrasing found in API docs or MSA excerpts reviewed | **pass** (no imposed phrasing at platform layer) |
| Robots | Measured 2026-12-08 (above) | **pass** |
| Request limits | No numeric limit published for Job Board GETs; conservative budget recorded | **pass** ("none published" + budget) |

Skipped/not checked: Greenhouse support/help articles beyond the
API docs and legal pages above; Harvest API terms (different
API, not our route); any non-public partner programme terms (no
public evidence of an aggregator programme was found — the
clarification brief asks). Risk: Greenhouse could publish API
terms or change robots posture at any time; P2 evidence is dated
2026-12-08 and must be re-verified at U-03 decision time.
