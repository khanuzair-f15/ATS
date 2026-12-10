# Clarification / permission-request briefs (QF-01)

**Prepared:** 2026-12-08, Track F WS-E (JI-PROMPT-2026-12-08-06).
**Status: prepared, not sent.** Sending any brief requires
Uzair's approval (outward communication). Until a reply grants
permission, both sources stay `restricted_no_retain`
(fail-closed). No brief asks for candidate/personal data; all
concern public job postings only.

## Why clarification is the path

The P2 review (per-source records) establishes: a documented
public GET API with unrestricted robots posture on API paths and
no published rate limit (Greenhouse layer), **and** employer
anti-automation clauses whose scope over Greenhouse-hosted
postings is ambiguous (Figma AUP clause (j); Boulevard Client
Terms (14)/(15)). No document grants derivation or retention
rights. M23 forbids inferring those rights from public
accessibility, robots permission, or feasibility — so the only
compliant route to `permitted` cells is express clarification/
permission from the rights-holders.

## Brief 1 — Greenhouse (platform layer)

Recipient: Greenhouse partnerships/API team (public contact
route to confirm at send time). Asks:

1. Confirm that third-party retrieval of published listings via
   the Job Board API (`GET /v1/boards/{token}/jobs?content=true`)
   by a job-search aggregator is an accepted use of the API, or
   state the terms that govern it.
2. State any published or enforced rate limits, caching
   expectations, or User-Agent requirements for Job Board API
   GETs (our budget: ≤0.5 rps per board, concurrency 1,
   identified UA, 429 honoured).
3. Confirm the My Greenhouse User Agreement's automated-means
   clause (3(z)) does not govern Job Board API GET access, or
   state the governing terms.
4. State any attribution requirements for third-party display
   of listings retrieved via the API.
5. Confirm Greenhouse claims no rights in employer posting
   content that would require Greenhouse (rather than employer)
   permission for derivation/retention — i.e. that employer
   permission is the operative grant.

Value of a reply: settles the platform layer for all Greenhouse
sources (QF-02 route), leaving only employer-layer permission
per source. A negative or conditioned reply is equally
decision-grade: cells stay fail-closed with a cited basis.

## Brief 2 — Figma (employer layer, `greenhouse-figma`)

Recipient: Figma recruiting/legal contact (public route to
confirm at send time; Figma's AUP abuse/legal contact is the
fallback). Asks, expressly:

1. Does Figma's Acceptable Use Policy clause (j) apply to
   systematic retrieval of Figma's public job postings via
   Greenhouse's Job Board API (a Greenhouse-hosted surface), or
   is it scoped to Figma's own Services?
2. May JobIndex retrieve Figma's published listings via that
   API for indexing in a job-search product (metadata +
   description fetch, ≤0.5 rps, identified UA, links back to
   the original posting)?
3. May JobIndex derive structured attributes (e.g. skills,
   seniority signals) from posting description text?
4. May JobIndex retain derived attributes after a posting is
   removed or the permission is withdrawn, and for how long?
   (Our default absent permission: purge on withdrawal.)
5. Any attribution wording Figma requires for third-party
   display of its postings?

Draft letter (send only on Uzair's approval):

> Subject: Permission request — indexing Figma's public job
> postings via the Greenhouse Job Board API
>
> Hello Figma team — JobIndex is a job-search product that
> indexes public job postings and links candidates back to the
> employer's original application page. We would like to
> retrieve Figma's published listings through Greenhouse's
> documented Job Board API (the same public feed behind your
> careers board), at a polite rate with an identified
> User-Agent, display them with attribution to Figma and a link
> to the original posting, and derive structured attributes
> such as skills from the description text to power matching.
> Description text itself is processed transiently and never
> republished. We reviewed your Acceptable Use Policy clause
> (j) and want to confirm whether it reaches postings served
> via Greenhouse, and to request express permission for the
> retrieval, derivation, and retention described above —
> including what should happen to derived attributes if a
> posting is removed. We are happy to comply with any
> conditions (rate, attribution wording, retention limits).
> Thank you for your time.

## Brief 3 — Boulevard (employer layer, `greenhouse-boulevard`)

Recipient: Boulevard legal contact (`legal@blvd.co` per Client
Terms; confirm at send time). Asks, expressly:

1. Do Client Terms (14)/(15) or AUP §8 apply to retrieval of
   Boulevard's public job postings via Greenhouse's Job Board
   API, or are they scoped to the Boulevard booking Platform?
2. May JobIndex retrieve Boulevard's published listings via
   that API for indexing in a job-search product (metadata +
   description fetch, ≤0.5 rps, identified UA, links back to
   the original posting)?
3. May JobIndex derive structured attributes (e.g. skills)
   from posting description text?
4. May JobIndex retain derived attributes after a posting is
   removed or permission withdrawn, and for how long? (Our
   default absent permission: purge on withdrawal.)
5. Any attribution wording Boulevard requires for third-party
   display of its postings?

Draft letter (send only on Uzair's approval):

> Subject: Permission request — indexing Boulevard's public
> job postings via the Greenhouse Job Board API
>
> Hello Boulevard team — JobIndex is a job-search product that
> indexes public job postings and links candidates back to the
> employer's original application page. We would like to
> retrieve Boulevard's published listings through Greenhouse's
> documented Job Board API (the public feed behind your
> careers board), at a polite rate with an identified
> User-Agent, display them with attribution to Boulevard and a
> link to the original posting, and derive structured
> attributes such as skills from the description text to power
> matching. Description text itself is processed transiently
> and never republished. We reviewed your Client Terms
> (14)/(15) and Acceptable Use Policy §8 and want to confirm
> whether they reach postings served via Greenhouse, and to
> request express permission for the retrieval, derivation,
> and retention described above — including what should happen
> to derived attributes if a posting is removed. We are happy
> to comply with any conditions. Thank you for your time.

## Handling rules

- Replies are recorded verbatim (date, sender, full text) in a
  follow-up P2 addendum; cells flip only on cited reply text
  covering the specific cell (collect/derive/retain separately).
- Silence/no-reply after a reasonable window = cells unchanged
  (fail-closed); a second attempt may be proposed to Uzair, not
  assumed.
- Any conditioned grant (rate, attribution, retention cap) is
  encoded in the source record + limiter/retention config
  before reliance.
- Track C is notified via the register only when a reply
  legitimately changes a cell (DEP-C-22/DEP-C-27).
