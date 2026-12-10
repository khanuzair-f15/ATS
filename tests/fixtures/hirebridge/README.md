# HireBridge fixtures

Derived from the discovery capture
(`platform-api-discovery-2026-12-07/samples/hirebridge/feed_sample.json`,
Sovos `cid=6875`, 2026-12-07): the envelope (`?xml` + `source` with
`publisher`/`publisherurl`/`lastBuildDate`/`job`), job 1
(`referencenumber` 610678) field shape and values, and the
document-wrapped `jobdesc` (DOCTYPE/html/head/style/body) are the
captured live shape with the description body trimmed. Job 2
(610700) is built in the identical shape with a populated `salary`
string to pin the salary-signal rule. `feed_single.json` pins the
single-object `job` normalization; `feed_empty.json` is the
well-formed zero-job shape. HTML list fixtures mirror the
`list.aspx?cid=` JobDetails-anchor shape used by the superset
cross-check (discovery: Sovos HTML carried 76 JobDetails links
against 112 feed jobs).
