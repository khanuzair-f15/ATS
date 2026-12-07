# Ashby fixtures

`board.json` job 1 is **live-captured 2026-12-07** from the public,
unauthenticated `GET https://api.ashbyhq.com/posting-api/job-board/Ashby?includeCompensation=true`
(HTTP 200, `apiVersion: "1"`, 72 postings, 3,035,977 bytes at capture time),
then sanitized and reduced. Jobs 2–4 are **doc-derived variants** built on the
live-verified field structure to cover shapes the captured board did not
exhibit (it was uniformly `Remote`/`FullTime` with compensation displayed):
`Hybrid` + `PartTime` with USD compensation, `OnSite` + `Contract` with
compensation not displayed and a plain-text-only description, and an
`isListed: false` posting (direct-link only; excluded from listings).

Sanitization (live job 1): employer-authored copy (`descriptionHtml`,
`descriptionPlain`) replaced with synthetic text. Structural fields (`id`,
`title`, `department`, `team`, `employmentType`, `location`,
`secondaryLocations`, `address`, `isRemote`, `workplaceType`, `publishedAt`,
`isListed`, `shouldDisplayCompensationOnJobPostings`, `jobUrl`, `applyUrl`,
`compensation`) are verbatim from the capture. The raw capture is not
committed.

Also verified live at capture time: the endpoint needs no auth or API key,
returns every published posting in one response (no pagination), and each job
carries `id`, `jobUrl` (`https://jobs.ashbyhq.com/{org}/{id}`), `applyUrl`
(`.../application`), `publishedAt`, `workplaceType`, `employmentType`,
`isListed`, and — with `includeCompensation=true` — a `compensation` object
with `scrapeableCompensationSalarySummary` and `summaryComponents`.

| File | Purpose |
|------|---------|
| `board.json` | Live-captured job 1 (sanitized) + 3 doc-derived variants; 3 listed postings |
| `board_empty.json` | Empty board (`jobs: []`) — a valid complete listing |
| `board_malformed.json` | Derived from `board.json` — second job has a string `compensation` |
