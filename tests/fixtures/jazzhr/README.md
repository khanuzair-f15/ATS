# JazzHR fixtures

Derived from the discovery captures
(`platform-api-discovery-2026-12-07/samples/jazzhr/`, tenant `ilsos`,
2026-12-07): the feed envelope (`jobs` root, `publisher`,
`publisherurl`, `lastBuildDate`, `company`) and job 1
(`job_20261204221551_HOBSK9103Z9MLEJ7`, Executive III) field shape
and values are the captured live shape with the description trimmed.
Job 2 carries a `Closed` status in the identical shape to pin status
accounting (excluded but counted); job 3 is a second `Open` job.
`feed_empty.xml` is the well-formed zero-job shape. Board fixtures
mirror the `applytojob.com/apply` job-link shape used by the
empty-board cross-check. `detail.html` mirrors the verified
JobPosting JSON-LD shape (datePosted, employmentType, baseSalary,
identifier) from the discovery detail sample.
