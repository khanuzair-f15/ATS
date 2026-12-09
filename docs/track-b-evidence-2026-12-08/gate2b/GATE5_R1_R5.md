# Gate 5 §7 coordinator dispositions R1–R5 + pending encodings (B57)

JI-PROMPT-2026-12-08-01, 2026-12-09. Input: Track D
`GATE5_CONFORMANCE_PLAN.md` §4 (caps verification table + proposed
register entries R1–R5). All results local disposable PostgreSQL;
hosted NOT measured. Contract updated in place:
`../GATE5_CONTRACTS_V1.md` §1A/§1C/§1E/§7.2/§7.3/§9 (Amendment B57).

## Dispositions

- **R1 Trakstar — encoding stands, no code change.** B keeps
  `rate 100/300 s` (100 req / 5 min per egress IP; jsapi
  applicability unverified, conservative). D adds the connector cap
  declaration D-side (D connector was silent, Wave 1a, no
  DEP_C_16). B-side: unit test pins the encoding.
- **R2 JazzHR route split — encoded.** Route classification derives
  from the request's actual host (`route_of`): `ROUTE_API` iff host
  is the documented keyed-API host `api.resumatorapi.com` (official
  API Overview, verified 2026-12-09: "240 calls/minute",
  `https://api.resumatorapi.com/v1/`). API route derives
  `platform:jazzhr:api` at 4.0 rps; public routes (`app.jazz.co`
  feed, `{company}.applytojob.com` boards) derive `platform:jazzhr`
  at the 0.5 rps default with the source daily-poll floor
  (86,400 s). Classification never trusts a caller assertion, so a
  public request cannot be admitted under the API domain. Source
  poll caps are public-route semantics; an API-route source does
  not inherit the feed poll floor. Cooldowns are route-distinct.
- **R3 Jobvite quota scope — encoded.** The 500/day quota now lives
  only on `platform:jobvite:api` (host `api.jobvite.com`, official
  Job Feed API guidelines: "We have a rate limit of 500 calls per
  day", paid add-on, key + secret). The public route keeps the
  0.5 rps default with no daily quota; per-board crawl-delay may
  only tighten via the G3 mechanism at activation.
- **R4 Self-hosted set — extended to D's declared 9.**
  `SELF_HOSTED_PLATFORMS = {wpjobmanager, ejobsitesoftwarecom,
  jobkit, exenzo, jobboardhq, nodex, artha, jobmount, talenetic}`.
  The six additions declare source+host-only in their DEP_C_16
  `rate_domain` entries ("self-hosted board engine; no platform
  aggregate"). All 9 derive source + host only; platform caps still
  apply to the host domain (talenetic crawl-delay 10 floor →
  spacing 10 s, rate 0.1).
- **R5 §7.2 inventory — corrected.** §7.2 now runs over the 66
  implemented connectors (original 11 + Waves 1a/1b/2/3), with the
  D7 §2.2 host-attribution checklist extended to Wave 2/3 families
  and route-aware trace assertions for jazzhr/jobvite.

## Pending conditional caps encoded (from D declarations)

| Platform | Encoding | Note |
|---|---|---|
| icims | `daily_quota 10000` | conditional vendor cap, D-declared |
| taleo | `daily_quota 25000` | conditional cap, D-declared |
| sapsuccessfactors | `rate 25/60 rps`, burst 1 | 25/min sustained; burst-1 token bucket admits ≤25 in any rolling minute (verified through the real `_eligible` math) |
| teamtailor | source `poll_interval 28800 s` | ≤3 polls/day (86,400/3) |
| freshteam | `rate 10/60 rps`, burst 1 | Trial-plan 10/min encoded conservatively pending plan evidence (Growth/Pro 50, Ent 100); D uses the public HTML route (limit unpublished) — encoding only tightens |

Per-minute encodings use rate+burst rather than a daily-equivalent:
the token bucket with burst 1 spaces dispatches ≥ 60/25 = 2.4 s
(SAP) / 6.0 s (Freshteam) apart sustained, so no rolling minute
contains more than the cap. A daily-equivalent would permit
minute-scale bursts the vendor cap forbids.

## Verification (disposable PG16 :55490 + PG17 :55491, chain to 0034)

- `tests/test_ratelimit_provisioning.py` (new, 11 tests): route
  classification incl. trailing-dot + unknown-host fail-closed,
  public-never-API-caps, API-route caps, Jobvite scope, 9-member
  set equality, source+host-only derivation for all 9, talenetic
  floor, pending encodings, rolling-minute simulation through
  `_eligible`/`_avail`, Trakstar pin. **11/11.**
- `tests/db/test_ratelimit_gate5_db.py` (new, 6 tests): public
  JazzHR admission never touches `platform:jazzhr:api` (row absent,
  permit keys asserted); API admission uses only the API domain;
  Jobvite API quota exhaustion (500 seeded) rejects API admissions
  while public admissions still succeed; self-hosted platforms
  provision no platform row; pending caps provision as declared;
  public-route 429 does not cool the API domain. **6/6 PG16;
  6/6 PG17 spot.**
- Regression: `test_ratelimit_db.py` + `test_ratelimit_walopt_db.py`
  + provisioning unit tests **41/41 PG16**.
- Ruff clean on touched files; mypy: only the 2 pre-existing
  Greenhouse union-attr errors (unchanged).
- Clusters stopped, data dirs removed, ports 55490/55491 free —
  0 test DBs remain. (A VM restart mid-run destroyed the first
  PG17 attempt and the `postgres` OS user; PG17 was rebuilt on
  workspace disk and re-run — results above are from the rebuilt
  cluster.)

## Residuals

- R1's D-side declaration is D-owned (connector silent today).
- JazzHR 4.0 API ceiling: zero headroom, scope unstated — U-03
  clarification remains gated (no messages sent).
- Freshteam plan evidence would let the encoding rise to the
  plan's cap; until then Trial binds.
- Integrated §7.2 traces over all 66 remain Step 6 work (D
  executes, B reviews the limiter surface).
