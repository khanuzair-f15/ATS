# ADP Workforce Now fixtures

`listing_page1.json` / `listing_page2.json` and `detail.json` are
sanitized derivatives of the live unauthenticated captures of
`GET https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions`
read on 2026-12-07 (cid `30b34f46-a9ae-44f4-935d-50f363bbe971`,
ccId `19000101_000001`, lang `en_US`, meta.totalNumber 36). The saved
samples were truncated at ~4 KB, so the fixtures keep the first
captured requisition's structural fields verbatim (itemID
`9202038194572_2`, ExternalJobID `757658`, SalaryRange, locations,
workLevelCode, postDate) and construct two further requisitions in the
identical shape to exercise $skip paging against totalNumber 3.
Employer-authored description text is replaced with a synthetic
one-liner. `empty.json` is synthetic (totalNumber 0).

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status.
