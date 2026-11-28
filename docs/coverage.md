# Connector coverage at dc6033c

| Evidence | Platforms | Scope |
|---|---:|---|
| Implemented | 1 | Greenhouse official Job Board API is registered. |
| Tested | 1 | Greenhouse has offline fixture tests and PostgreSQL ingestion and worker coverage. |
| Live-verified | 1 | Greenhouse (Boulevard and Figma), Preview tasks 5/6/7 — three successful controlled live extraction runs, complete listings of 11 and 140 jobs. |
| Partially implemented platform connectors | 0 identified | Shared transport, strategy mocks and registry entries do not provide another adapter. |
| Unsupported by this build | 77 | The other 57 ATS and all 20 job boards remain required. |

The first three rows overlap. Evidence for one tenant and method does not establish support for every Greenhouse tenant or fallback. The frozen inventory is 58 ATS plus 20 job boards.

## Offline CLI snapshot

The following generated inventory has no attached CI evidence file or live database evidence. Its TESTED and VERIFIED totals describe those inputs. The live evidence above comes from the [S3 Final Acceptance Report](../S3_FINAL_ACCEPTANCE_REPORT.md) and [S3C-2 acceptance audit](../S3C2_FINAL_ACCEPTANCE_AUDIT.md). When refreshing the generated section, write CLI output to a separate file and retain this evidence summary.

Data as of: no successful live fetch recorded

## Summary

- **Total platforms**: 78
- **Verified**: 0 / 78
- **Tested**: 0 / 78
- **Implemented**: 1 / 78
- **Outstanding**: 77 / 78

## Wave S3

| Platform | Family | Class | State | Reason | Tenants Proven | Last Success | Sample Job | Connector Path | Open Failures |
|---|---|---|---|---|---|---|---|---|---|
| Greenhouse | ats | C1 | IMPLEMENTED | connector registered with a fixture-backed test | — | — | — | src/jobindex/connectors/greenhouse.py | — |

## Wave S7

| Platform | Family | Class | State | Reason | Tenants Proven | Last Success | Sample Job | Connector Path | Open Failures |
|---|---|---|---|---|---|---|---|---|---|
| Ashby | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Breezy HR | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Comeet | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Lever.co | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Manatal | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Personio | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Pinpoint | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Recruitee | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| SmartRecruiters | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Workable | ats | C1 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |

## Wave S8

| Platform | Family | Class | State | Reason | Tenants Proven | Last Success | Sample Job | Connector Path | Open Failures |
|---|---|---|---|---|---|---|---|---|---|
| BambooHR | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Deel | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| HiBob | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Rippling | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Teamtailor | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Zoho Recruit | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |

## Wave S10

| Platform | Family | Class | State | Reason | Tenants Proven | Last Success | Sample Job | Connector Path | Open Failures |
|---|---|---|---|---|---|---|---|---|---|
| BrassRing | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| CSOD | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| iCIMS | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Oracle Recruiting | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Phenom People | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| SAP SuccessFactors | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Taleo | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Workday | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |

## Wave S11

| Platform | Family | Class | State | Reason | Tenants Proven | Last Success | Sample Job | Connector Path | Open Failures |
|---|---|---|---|---|---|---|---|---|---|
| ADP | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Dayforce | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Freshteam | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| HiringThing | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Paycom | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Paylocity | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| UltiPro | ats | C2 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |

## Wave S12

| Platform | Family | Class | State | Reason | Tenants Proven | Last Success | Sample Job | Connector Path | Open Failures |
|---|---|---|---|---|---|---|---|---|---|
| Niceboard | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| WP Job Manager | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JobKit | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Jobboardly | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Jobiqo | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JBoard.io | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JobBoardFire | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| SmartJobBoard | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JobBoard.io | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Wiley Madgex | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Talenetic | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JobMount | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| CareerSiteCloud | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JobBoard.com | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Artha | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| jobboardsoftware.com | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| jobBoardHQ | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Nodex | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| eJobBoard | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| ejobsitesoftware.com | board | C4 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |

## Wave S13

| Platform | Family | Class | State | Reason | Tenants Proven | Last Success | Sample Job | Connector Path | Open Failures |
|---|---|---|---|---|---|---|---|---|---|
| ApplicantPro | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Avature | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| CareerPlug | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Dover | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Eightfold AI | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| FirstStage | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Gem.com | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| GoHire | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| HireBridge | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| HireHive | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Hireology | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| iSolvedHire | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JazzHR | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Jobvite | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| JOIN.com | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Kula.ai | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| PageUp | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Paradox | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Paycor | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Polymer | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Recooty | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Rival | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| talentReef | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| Trakstar | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| TriNet | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
| WeRecruit | ats | C3 | OUTSTANDING | not started: no connector yet (owner: unassigned) | — | — | — | — | — |
