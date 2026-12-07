# P2 record — `greenhouse-figma` (Figma)

**Source:** platform `greenhouse`, tenant `figma`, source key
`greenhouse-figma`; hosted source ID
`32c12813-f53c-483b-a84b-4f425c54b075` (Phase H pack §2.1).
**Review date:** 2026-12-08 · **Reviewer:** Track F WS-E
(JI-PROMPT-2026-12-08-06). Public documents only; access date
2026-12-08 for every URL below. Greenhouse-layer evidence:
`SHARED_GREENHOUSE_EVIDENCE.md` (cited as [GH]).

## Employer-layer documents reviewed

1. **Figma Acceptable Use Policy** —
   https://www.figma.com/legal/aup/ (last updated 2026-10-07).
   Scope: applies to "anything that Figma makes available",
   including its SaaS platform, websites and APIs
   (collectively "Services"). Clause (j) prohibits users to
   "scrape, data mine, systematically extract, collect,
   aggregate, or compile substantial quantities of Figma or
   Figma content", or access Figma content programmatically,
   except as expressly permitted by Figma or where the
   restriction is impermissible under applicable law.
2. **Figma Terms of Service** —
   https://www.figma.com/legal/tos/ (effective 2026-03-11).
   Governs Figma Websites and the Figma Platform; §2.3
   incorporates the AUP; §2.8 reserves all rights not expressly
   granted and excludes implied licences.
3. **Figma careers-specific terms:** no careers-page-specific
   terms of use found (search 2026-12-08). Figma's public job
   listings are served from its Greenhouse board
   (`job-boards.greenhouse.io/figma`); no Figma-published terms
   addressed to job-board readers or aggregators were found.
   Absence recorded explicitly.

**Scope assessment (the decisive ambiguity):** Figma job
postings are Figma-authored content, but they are made available
through Greenhouse's hosted board and Job Board API — not
through Figma's own Services (platform/websites/APIs as defined).
AUP clause (j) is written against "Figma content (including
third-party content made available through Figma)". Whether
systematic collection of Figma postings via Greenhouse's API is
collection of "Figma content" within clause (j), or outside the
AUP's Services scope entirely, is **genuinely ambiguous** on the
documents. The clause is adverse on its face to systematic
extraction/aggregation/compilation of Figma content. Under M23
fail-closed rules, an ambiguous adverse clause cannot support a
`permitted` recommendation; it requires Figma's clarification or
express permission.

## Dimension-by-dimension record

| Dimension | Evidence | Verdict |
|---|---|---|
| Collection | [GH] documented public GET API; robots unrestricted on `/v1/boards/…` (measured). Employer layer: AUP (j) adverse/ambiguous as above; ToS §2.8 no implied licence. No express permission for third-party aggregation found | **blocked** — documented-API basis exists, but employer clause prevents a permitted recommendation without clarification |
| Derivation | No document permits deriving structured attributes (e.g. skills) from Figma posting text. AUP (j) "compile/aggregate" language is adverse; [GH] silent | **blocked** (no evidence; adverse clause) |
| Retention | No document permits storing derived evidence. [GH] silent; Figma terms silent on posting-derived data | **blocked** (no evidence) |
| Publication | No Figma-layer grant or prohibition on third-party display of postings found; AUP (j) aggregation language may reach republication-at-scale; U-03 undecided | **blocked** (U-03 + clarification) |
| Retention after withdrawal | No text found in any reviewed document | **not measured** — M23 purge default governs operations |
| Attribution | No imposed attribution phrasing found in Figma AUP/ToS or [GH] docs | **pass** — no imposed phrasing; prepared rendering "via Greenhouse · Figma" + original link stands; re-verify at U-03 |
| Robots | [GH] measured 2026-12-08: API host disallows `/embed/` only; board host no active disallow | **pass** (robots dimension only; not authorization) |
| Authorized request limits | [GH] no numeric Job Board limit published (measured absence); Figma terms publish no posting-access limits | **pass** — "none published" recorded; conservative budget applies (0.5 rps/source, 1 req/2 s platform pacing, concurrency 1, 429 honoured) |

## M23 cell recommendations (figma)

| Cell | Current | Recommendation | Basis |
|---|---|---|---|
| Collect | uncertain | **uncertain → fail-closed (unchanged)** | Documented-API + robots basis recorded, but Figma AUP (j) scope ambiguity is adverse; flip requires Figma clarification/permission |
| Derive | uncertain | **uncertain → no-derive (unchanged)** | Zero derivation-rights evidence; AUP (j) adverse |
| Retain | uncertain | **uncertain → no-retain (unchanged)** | Zero retention-rights evidence |
| Publish/use | not permitted | **not permitted (unchanged)** | U-03 two-key decision outstanding; P2 alone never flips this cell |

Occurrences remain `restricted_no_retain`, labelled
permission-blocked. **No cell-change-worthy evidence** for
Track C arises from this record; the coordinator is notified of
that negative result so Gate 3 scope stays honestly empty for
figma.

## P2 item state (pack §2.3 a–e)

- (a) API terms reviewed: **done** ([GH] §1–2) — outcome: no
  third-party aggregation/derivation grant; employer AUP (j)
  adverse/ambiguous.
- (b) Employer terms/robots posture: **done** — AUP + ToS
  reviewed; robots measured ([GH] §4).
- (c) Rate-limit terms: **done** — none published; budget
  recorded.
- (d) Reviewer + date: Track F WS-E, 2026-12-08 (this record).
- (e) `robots_note`/`tos_note`: draft values below, for operator
  population at the hosted-schema gate (hosted writes not
  authorized under -06).

P2 overall: **partial** — review performed and recorded;
permission not established. P2 cannot be signed complete for a
U-03 decision until the clarification outcome attaches.

Draft `robots_note`: "boards-api.greenhouse.io robots.txt
(2026-12-08): User-agent * Disallow /embed/ only; /v1/boards/
unrestricted. job-boards.greenhouse.io: no active disallow.
Robots is not authorization; see P2 record."
Draft `tos_note`: "Greenhouse Job Board API docs (2026-12-08):
public GET API, no reuse licence, no published rate limit.
Figma AUP cl.(j) (2026-10-07) restricts systematic extraction/
aggregation of Figma content — scope over Greenhouse-hosted
postings ambiguous; clarification requested (brief prepared).
Derivation/retention rights NOT established; restricted_no_retain."

Skipped/not checked: Figma candidate privacy notices (personal
data, not posting reuse); Figma Community/product-specific terms
(not careers surfaces); legal enforceability of AUP (j) against
non-customers (recorded as ambiguity, not resolved — that is
the clarification brief's purpose). Risk: treating the
documented-API basis as sufficient while AUP (j) is unresolved
would stockpile derived evidence ahead of rights — exactly what
M23 prohibits.
