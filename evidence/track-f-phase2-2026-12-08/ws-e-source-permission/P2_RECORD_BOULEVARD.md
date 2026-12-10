# P2 record — `greenhouse-boulevard` (Boulevard)

**Source:** platform `greenhouse`, tenant `boulevard`, source
key `greenhouse-boulevard`; hosted source ID
`882427ad-5ea0-4b78-b084-9cb99911f68e` (Phase H pack §3.1).
**Review date:** 2026-12-08 · **Reviewer:** Track F WS-E
(JI-PROMPT-2026-12-08-06). Public documents only; access date
2026-12-08 for every URL below. Greenhouse-layer evidence:
`SHARED_GREENHOUSE_EVIDENCE.md` (cited as [GH]).

## Employer-layer documents reviewed

1. **Boulevard Client Terms of Service** —
   https://www.joinblvd.com/legal/terms (last updated
   2026-07-08). Governs access/use of Boulevard's websites,
   receptionist services and applications (the booking
   "Platform"/"Services"). Prohibited-conduct list includes:
   (14) accessing or monitoring material on any Boulevard system
   via "robot, spider, scraper, or other automated means";
   (15) copying or storing any significant portion of the
   Content; (16) using the Services in any manner not expressly
   permitted.
2. **Boulevard Acceptable Use Policy** —
   https://www.joinblvd.com/legal/acceptable-use-policy-old
   (last updated 2023-11-23; incorporated into the customer
   MSA). §8 prohibits, in connection with the Services, "Web
   crawling or scraping" and automated bots.
3. **Boulevard Employee & Personnel Privacy Notice** —
   https://www.joinblvd.com/legal/boulevard-employee-and-personnel-privacy-notice
   (last updated September 2026). Covers candidate/employee
   personal data processing; contains no posting-reuse terms.
   Recorded for completeness; not permission evidence.
4. **Boulevard careers-specific terms:** no careers-page terms
   addressed to job-board readers or aggregators found (search
   2026-12-08). Boulevard postings are served from its
   Greenhouse board (`job-boards.greenhouse.io/boulevard`),
   linked from joinblvd.com/careers. Absence recorded
   explicitly.

**Scope assessment (the decisive ambiguity):** the Client Terms
and AUP govern Boulevard's booking Platform/Services and their
customers/clients. The job board is a Greenhouse system serving
Boulevard-authored postings; postings are not Platform
"Content" in the booking sense, and JobIndex is neither a
Boulevard customer nor client. Against that, Client Terms
(14)'s phrase "any Boulevard system" is broad, and (15) reaches
copying/storing content. Whether these clauses reach systematic
collection of Boulevard postings via Greenhouse's documented
API is **genuinely ambiguous** on the documents, and the text is
adverse on its face. Under M23 fail-closed rules this cannot
support a `permitted` recommendation; it requires Boulevard's
clarification or express permission.

## Dimension-by-dimension record

| Dimension | Evidence | Verdict |
|---|---|---|
| Collection | [GH] documented public GET API; robots unrestricted on `/v1/boards/…` (measured). Employer layer: Client Terms (14)/(15) adverse/ambiguous as above; AUP §8 anti-scraping (Services-scoped). No express permission for third-party aggregation found | **blocked** — documented-API basis exists, but employer clauses prevent a permitted recommendation without clarification |
| Derivation | No document permits deriving structured attributes (e.g. skills) from Boulevard posting text. Client Terms (15) copying/storing language adverse; [GH] silent | **blocked** (no evidence; adverse clause) |
| Retention | No document permits storing derived evidence. Client Terms (15) adverse on storing content; [GH] silent | **blocked** (no evidence; adverse clause) |
| Publication | No Boulevard-layer grant or prohibition on third-party display of postings found; (16) "not expressly permitted" language may reach republication; U-03 undecided | **blocked** (U-03 + clarification) |
| Retention after withdrawal | No text found in any reviewed document (Privacy Notice addresses personal data, not derived posting attributes) | **not measured** — M23 purge default governs operations |
| Attribution | No imposed attribution phrasing found in Boulevard terms/AUP or [GH] docs | **pass** — no imposed phrasing; prepared rendering "via Greenhouse · Boulevard" + original link stands; re-verify at U-03 |
| Robots | [GH] measured 2026-12-08: API host disallows `/embed/` only; board host no active disallow | **pass** (robots dimension only; not authorization) |
| Authorized request limits | [GH] no numeric Job Board limit published (measured absence); Boulevard terms publish no posting-access limits | **pass** — "none published" recorded; conservative budget applies (0.5 rps/source, 1 req/2 s platform pacing, concurrency 1, 429 honoured) |

## M23 cell recommendations (boulevard)

| Cell | Current | Recommendation | Basis |
|---|---|---|---|
| Collect | uncertain | **uncertain → fail-closed (unchanged)** | Documented-API + robots basis recorded, but Boulevard Client Terms (14)/(15) scope ambiguity is adverse; flip requires Boulevard clarification/permission |
| Derive | uncertain | **uncertain → no-derive (unchanged)** | Zero derivation-rights evidence; (15) adverse |
| Retain | uncertain | **uncertain → no-retain (unchanged)** | Zero retention-rights evidence; (15) adverse |
| Publish/use | not permitted | **not permitted (unchanged)** | U-03 two-key decision outstanding; P2 alone never flips this cell |

Occurrences remain `restricted_no_retain`, labelled
permission-blocked. **No cell-change-worthy evidence** for
Track C arises from this record; the coordinator is notified of
that negative result so Gate 3 scope stays honestly empty for
boulevard.

## P2 item state (pack §3.3 a–e)

- (a) API terms reviewed: **done** ([GH] §1–2) — outcome: no
  third-party aggregation/derivation grant; employer clauses
  adverse/ambiguous.
- (b) Employer terms/robots posture: **done** — Client Terms +
  AUP + Privacy Notice reviewed; robots measured ([GH] §4).
- (c) Rate-limit terms: **done** — none published; budget
  recorded.
- (d) Reviewer + date: Track F WS-E, 2026-12-08 (this record).
- (e) `robots_note`/`tos_note`: draft values below, for operator
  population at the hosted-schema gate (hosted writes not
  authorized under -06).

P2 overall: **partial** — review performed and recorded;
permission not established. Small-board caution from the pack
stands (full-listing sample if <20 jobs; mass-stale shadow
review at activation). P2 cannot be signed complete for a U-03
decision until the clarification outcome attaches.

Draft `robots_note`: "boards-api.greenhouse.io robots.txt
(2026-12-08): User-agent * Disallow /embed/ only; /v1/boards/
unrestricted. job-boards.greenhouse.io: no active disallow.
Robots is not authorization; see P2 record."
Draft `tos_note`: "Greenhouse Job Board API docs (2026-12-08):
public GET API, no reuse licence, no published rate limit.
Boulevard Client Terms (14)/(15) (2026-07-08) restrict automated
access/copying on Boulevard systems — scope over Greenhouse-
hosted postings ambiguous; clarification requested (brief
prepared). Derivation/retention rights NOT established;
restricted_no_retain."

Skipped/not checked: Boulevard customer MSA in full (customer
contract; AUP incorporation noted, MSA body not posting-reuse
evidence); legal enforceability of Client Terms against
non-clients (recorded as ambiguity, not resolved — that is the
clarification brief's purpose). Risk: Boulevard's small board
makes "significant portion of the Content" (15) easier to
trigger on any reading that reaches postings — another reason
clarification precedes any collection reliance.
