# UltiPro fixtures

Synthetic derivatives in the shape captured 2026-12-07
(`platform-api-discovery-2026-12-07/samples/ultipro/`: POST
`LoadSearchResults` 200 JSON with `totalCount=16` for tenant
`NIP1000NIDP`; detail HTML 120,574 bytes with the
`new US.Opportunity.CandidateOpportunityDetail({...})` marker verified).
The discovery samples were truncated at ~4 KB, so listing items retain
the captured key set (`Id`, `Title`, `RequisitionNumber`, `FullTime`,
`Locations`, `PostedDate`, `BriefDescription`, `JobLocationType`,
`OpportunityType`) with synthetic values; `listing_page1/2.json` prove
the Skip/Top totalCount walk (50 + 10 = 60).

`detail.html` embeds a synthetic detail object using the spec's named
fields (`Description`, `CompensationAnnualMin/Max`,
`CompensationCurrency`, `Salaried`, `UpdatedDate` — INFERRED inner
names, pinned by contract tests). `detail_closed.html` is the
200-without-embedded-object closed-job shape (INFERRED).

`robots_disallow.txt` reproduces the captured 2026-12-07 robots.txt
(`Disallow: */JobBoardView` — the search path; this is why the
connector is DOCUMENTED under U-D3). `robots_allow.txt` is a synthetic
permissive variant used only to exercise the protocol offline; it does
not establish permission.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status or live permission.
