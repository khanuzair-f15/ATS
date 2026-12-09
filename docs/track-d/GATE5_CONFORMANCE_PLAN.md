# Gate 5 §7 Conformance Plan — Track D execution preparation

Preparation only (Track D integration-support; the main coordinator
owns Step 6 execution). No integration operation is authorized by
this document. Input contract:
`GATE5_CONTRACTS_V1.md` SHA-256
`e2c78dae39c4ebfe09c595a9c5919bfb1fc8ebeb774eab86ef1be2fec1c393ac`
(B56 `21a1948`, local). §7 republishes the §2.6 merged-context
conformance matrix M1–M20 + §7.2 admission traces + §7.3 suites.
**Stop condition (contract): any matrix failure.**

Status words: pass / fail / partial / estimated / not measured /
blocked. Every D-candidate result below is local; nothing here
upgrades an integrated claim. The merged `ConnectorContext`
(B admission per attempt/per hop against actual-host domains around
D's send path) does not exist on the D candidate, so **the
admission half of every cell is integrated-only by construction**;
the mapping separates send-path behaviour (D-provable now) from
admission assertions (integrated candidate only).

## 1. Per-cell mapping M1–M20

Classes: **C** = send-path behaviour covered on D candidate
(admission half integrated-only); **W** = to-write (D-side test
missing or partial; write at Step 6 under coordinator, or now if
coordinator directs); **I** = integrated-only (no D-side analogue).

| Cell | Assertion (contract §7.1) | D-candidate coverage today | Class | PG16/17 |
|---|---|---|---|---|
| M1 A21 oversized | Streaming cap refuses; admission charged exactly once | `test_shared_security.py::test_oversized_body_rejected` — pass (local) | C | both (admission) |
| M2 A21 bomb | Bounded decode refuses; no unbounded materialization; trace intact | `test_decompression_bomb_rejected` + A22 streaming suite in same file (XML/HTML/JSON floods, billion-laughs) — pass (local) | C | both |
| M3 declared-length mismatch | Refused per A21; trace intact | `test_declared_content_length_over_wire_cap_rejected` covers declared > wire cap only. Declared ≠ actual (under/over-declared vs streamed bytes) has no D test — **partial** | W | both |
| M4 live-gzip | Decodes exactly once via live-gzip-shaped transport; rebuilt headers correct; admission once | `test_gzip_response_round_trips_without_double_decode` + per-connector gzip round-trips (teamtailor, jobvite, dover, jobboardly, jobiqo, pageup, hireology) — all MockTransport, which §7 explicitly deems insufficient — **partial** | W (§2 design) | both |
| M5 redirect bound | Hop limit; each hop re-admitted vs destination host | `test_redirect_chain_bounded` — pass (local); per-hop re-admission integrated | C | both |
| M6 credential strip | Authorization/Cookie absent cross-origin; destination charged | `test_cross_origin_redirect_strips_credentials` — pass (local) | C | both |
| M7 307/308 refusal | Fail closed; no body forwarded; hop not dispatched | `test_cross_origin_307_post_body_refused` covers 307; 308 untested (code set includes 308, `context.py:80`) — **partial** | W | both |
| M8 301/302/303 bodyless | Converted to bodyless GET; hop admitted vs destination | Implementation present (`context.py:1119` A23 path); no dedicated D test asserts POST→303 bodyless conversion — **not measured** | W | both |
| M9 public_read 3xx | Returned charged + unfollowed; target never fetched/admitted | `test_public_read_does_not_follow_redirect` — pass (local); no-admission-for-target integrated | C | both |
| M10 rebinding | Refused before dispatch; rejection consumes nothing | `test_dns_rebinding_answer_blocked` — pass (local); consumes-nothing is B M16 state assertion, integrated | C | both |
| M11 pinning | Pinned IP used; Host + SNI = validated host; admission vs pinned host | `test_destination_pinned_to_validated_ip` asserts host, Host header, `sni_hostname` — pass (local) | C | both |
| M12 private literal | Blocked before dispatch | `test_ip_literal_private_destination_blocked` + 12-case non-public parametrization (v4+v6) — pass (local) | C | both |
| M13 POST single-attempt | Exactly one attempt, one admission, no retry | `test_post_not_retried_without_read_only_verification` (calls == 1 at max_attempts=3) — pass (local) | C | both |
| M14 POST read-only | Retries only under declared semantics; fresh reservation each; shared cooldowns | `test_post_retried_when_read_only_verified` — pass (local, retry half); fresh-reservation + shared-cooldown halves integrated | W | both |
| M15 429/Retry-After | Full Retry-After persisted host+platform(+shared); no early dispatch; run-deferral composition never early | D-side: `parse_retry_after` + 429 wait strategy (`context.py:686-772`), `test_retry.py` — pass (local, in-process only). Persistence + cross-worker block are B `note_rate_limited` — integrated | W | both |
| M16 deadline rejection | Domain state byte-identical; `earliest` = common eligible time | B-side assertion; D `test_deadline.py` covers context deadline only — **not measured** D-side | I | both |
| M17 strict spacing | Server-received gaps ≥ nominal (margin + anchoring), reported apart from slots | B `gate2b-spacing` harness (B6: 0 violations PG16+PG17 on B candidate) — integrated re-run required (§7.3.2) | I | both |
| M18 claim fencing | Stale claim cannot dispatch; never retried in place | B/E surface (`StaleWorker`/`LostFence`, E `validate_persist_claim`) — no D analogue | I | both |
| M19 fairness | Round-robin + 30 s aging under multi-source contention | B waiter queue; proof by contention (§7.3.3) — integrated | I | both |
| M20 crawl-delay floor | `crawl_delay_s` floors spacing, caps rate 1/delay (admission-side) | D-side: `robots_crawl_delay` parse + RobotsGate (`test_html_engine.py::test_robots_other_groups_ignored_and_crawl_delay`), csod `CRAWL_DELAY_S = 10.0` declaration — pass (local, parse half); admission floor is B G3 — integrated | W | both |

**Counts: C = 9 (M1, M2, M5, M6, M9, M10, M11, M12, M13);
W = 7 (M3, M4, M7, M8, M14, M15, M20); I = 4 (M16–M19).**
Every cell additionally requires its admission-trace assertion on
the integrated candidate; a C classification never closes a cell.

### §7.2 admission traces (per connector family)

No admission trace exists on the D candidate (D's context limiter
is in-process; `test_ratelimit.py` covers token-bucket/host
buckets only). All §7.2 runs are **to-write, integrated-only**:
MockTransport per connector asserting exactly one admission per
send (list/detail/robots/sitemap/POST/hop/retry) against expected
source/host/platform(/shared) keys. **Count correction:** §7.2 and
D7 say "26 connectors" (Wave 1a-era inventory); the frozen
inventory is now **66 implemented connectors** — the coordinator
must run §7.2 over all 66 (coordinator disposition R5,
ERR-D-2026-192; the 26-count is superseded), with the D7 §2.2 host-attribution
checklist extended to Wave 2/3 families (feed hosts, sitemap
hosts, board-engine canonical hosts, html_engine adapters).
Self-hosted source+host-only sets and shared domains per §4 below.

## 2. M4 live-gzip cell — test design (implement at Step 6)

Defect class: D-measured `_send_bounded` double-decode (rebuilt
response retained `Content-Encoding: gzip` over already-decoded
bytes → httpx `DecodingError` on every gzip upstream; fixed
single-seam, regression `test_gzip_response_round_trips_without_double_decode`).
MockTransport is insufficient because it can pre-decode or bypass
the real transport decode path; the cell must prove the merged
stack decodes wire gzip exactly once.

**Design (one test module, e.g. `tests/db/test_gate5_m4_live_gzip.py`
or connectors suite with limiter fixture — coordinator picks):**

- Real-socket localhost server (stdlib `http.server` threaded
  handler or uvicorn ASGI; loopback only, ephemeral port). The
  server records the raw request (asserts `Accept-Encoding`
  includes gzip) and serves **raw gzip bytes** it compressed
  itself — no httpx response construction on the server side.
- Cases: (a) `Content-Encoding: gzip` + correct `Content-Length`;
  (b) chunked gzip, no `Content-Length`; (c) gzip body on the
  target of a 302 hop (decode + per-hop admission compose);
  (d) negative control: double-encoded `gzip(gzip(body))` must
  decode exactly once (response body = inner gzip bytes, surfaced
  as parse failure downstream — never silently double-decoded to
  `body`).
- Assertions per case: `response.content == body` (a/b);
  `content-encoding` absent from rebuilt headers;
  `content-length == len(body)`; no `DecodingError`; admission
  trace == exactly 1 reservation (case c: 2, second against the
  destination host domain); server hit count == attempts.
- Known-bad rehearsal: run the same test against a context
  variant that retains `Content-Encoding` on rebuild — it must
  fail with `DecodingError` (proves the test detects the defect
  class, per integrated-state-verification practice).
- Environment: disposable PG16 **and** PG17 (admission assertion
  needs the distributed limiter); proxy env sanitized
  (`NO_PROXY` covers 127.0.0.1 — ERR-D-2026-016 class); load
  recorded; server identity fixed (one port, one process) across
  phases.

## 3. Shared-security suite — current count and stop rule

The 932 baseline (§7.3.4) is the Wave 1a `pytest tests/connectors/`
total (932 passed, 2026-12-08, 11-connector era; evidence
`remaining67-wave1a-2026-12-08/shared-security/README.md`).
Recounted on the current D candidate (2026-12-09, collect-only,
`PYTHONPATH=src`, frozen HEAD `4142d0a`):

- `tests/connectors` collection: **2,883 tests** (2,891 incl.
  `tests/test_connector_boundary.py`).
- Shared-security core subset (shared_security + context +
  context_accept + retry + ratelimit + deadline + errors +
  logging + registry + strategy + boundary + url_security):
  **304 tests**.

**Stop rule for integration:** freeze the integrated candidate's
`tests/connectors` node-ID set before running; any shrink vs the
2,883 D-candidate set (decomposed added/removed/renamed — renames
must be proven, not assumed) stops the matrix. Growth from
merged-context tests is expected. Counts from different scopes
are never compared.

## 4. Caps verification — §1 encoded vs D declarations

| Platform | B §1 encoding | D declaration | Verdict |
|---|---|---|---|
| csod | rate 0.1, spacing 10 s, crawl_delay 10 | `CRAWL_DELAY_S = 10.0`, declares limiter floor | match |
| trakstar | rate 100/300 s per-IP (B57 61911e0 confirmed; jsapi applicability unverified) | **no cap declaration** in connector (Wave 1a, no DEP_C_16) | **gap — R1 (ERR-188 TRIAGED)**: B encoding confirmed; D declaration still due at §7 |
| icims | 10,000/day encoded (B57 61911e0) | declares conditional cap 10000/day | encoded — ERR-193 FIXED (B candidate); D §7 cross-check pending |
| taleo | 25,000/day encoded (B57 61911e0) | declares 25,000/day conditional | encoded — ERR-193 FIXED (B candidate); D §7 cross-check pending |
| sapsuccessfactors | 25/60 s burst 1 encoded (B57 61911e0) | `PLATFORM_RATE_CAP_PER_MIN = 25`, binds ~0.42 rps under 0.5 default | encoded — ERR-193 FIXED (B candidate); min-composition to prove at §7 |
| teamtailor | poll 28,800 s encoded (B57 61911e0) | `MAX_POLLS_PER_DAY = 3` declared | encoded — ERR-193 FIXED (B candidate); D §7 cross-check pending |
| freshteam | Trial 10/60 s burst 1 encoded (B57 61911e0) | Trial 10/min noted; plan-dependent (Growth/Pro 50, Ent 100) | encoded (Trial, conservative) — ERR-193 FIXED (B candidate); revisit only with plan evidence |
| jazzhr | host-derived split (B57 61911e0): api.resumatorapi.com → platform:jazzhr:api @4.0 rps; other/unknown hosts → 0.5 rps + daily poll, fail-closed; caller assertions never trusted | feed ≤1/day/tenant; 0.5 rps strict spacing on applytojob host | **split landed — R2 (ERR-189 FIXED, B candidate)**: D §7 route-scope assertions pending |
| jobvite | 500/day scoped to platform:jobvite:api only (B57 61911e0) | public feed route; 500/day is the paid authenticated Feed API, not used; 0.5 rps declared | **scoped — R3 (ERR-190 FIXED, B candidate)**: D §7 caps check pending |
| personio | source poll 900 s | pre-existing connector, no DEP_C_16 | confirm at §7.2 run |
| hirebridge | source poll 86,400 s (inferred) | daily cadence, ≤1/day declared | match (inferred both sides) |
| leverco | rate 1.0, spacing 1 s (zero margin) | pre-existing, no DEP_C_16 | confirm at §7.2 run; zero-margin caution stands |
| smartrecruiters | rate 10.0, concurrency 8 | pre-existing, no DEP_C_16 | confirm at §7.2 run |
| jobiqo, talenetic | crawl_delay floor 10 | per-instance robots crawl-delay admission-side | match (floor; activation read may only tighten) |
| self-hosted set | extended to D's 9 (B57 61911e0): wpjobmanager, ejobsitesoftwarecom, jobkit, exenzo, jobboardhq, nodex, artha, jobmount, talenetic — source+host only | exenzo, jobboardhq, nodex, artha, jobmount, talenetic also declare source+host-only ("self-hosted board engine; no platform aggregate") | **extended — R4 (ERR-191 FIXED, B candidate)**: §7 G1–G5 re-verification pending |
| shared domains | applicantpro+isolvedhire core; comeet operator (provisioned by derivation) | shared `/core/jobs/` core documented in both connectors; comeet token-blocked | match; proof by contention (§7.3.3), not config |
| zohorecruit, eightfoldai, kulaai | conditional caps recorded | DOCUMENTED/BLOCKED platforms | encode only if activated; no action now |

Encoding rule (contract): encoding a cap never loosens an
existing stricter constraint; the 0.5 rps/burst-1 undocumented
default stands until U-03 evidence + publication approval.

**Coordinator dispositions (2026-12-09) — register entries filed
ERR-D-2026-188…193. B57 update (2026-12-10): ERR-189/190/191/193
FIXED on B candidate 61911e0 (B-side 6/6 PG16+PG17, 41/41
regression; evidence GATE5_R1_R5.md); ERR-188/192 remain TRIAGED.
No entry is VERIFIED — D cross-check at §7 on the integrated
candidate is the closure condition for all six:**

| ID | Item | Disposition | Owner of fix | D verification |
|---|---|---|---|---|
| ERR-D-2026-188 | R1 Trakstar | B encoding 100/300 s per-IP confirmed (B57); D adds matching cap declaration at §7 — TRIAGED | D (declaration) | §7 caps check |
| ERR-D-2026-189 | R2 JazzHR | Host-derived split landed (B57 61911e0); unknown hosts fail-closed to public limits — FIXED (B candidate) | B (split, done) | §7 route-scope assertions |
| ERR-D-2026-190 | R3 Jobvite | 500/day scoped platform:jobvite:api only (B57) — FIXED (B candidate) | B (scoping, done) | §7 caps check |
| ERR-D-2026-191 | R4 self-hosted set | Provisioning extended to D's 9, source+host only (B57) — FIXED (B candidate) | B (provisioning, done) | §7 G1–G5 re-verification |
| ERR-D-2026-192 | R5 §7.2 count | B §7.2 now route-aware over 66 (B57); closure = traces executed — TRIAGED | coordinator (§7.2 run) | node-ID set vs 66-key registry |
| ERR-D-2026-193 | Pending encodings | Encoded (B57): iCIMS 10k/day, Taleo 25k/day, SAP 25/60 s burst 1, Teamtailor poll 28,800 s, Freshteam Trial 10/60 s burst 1 — FIXED (B candidate) | B (encodings, done) | §7 cross-check per platform |

No entry is CLOSED: closure requires §7 verification on the
integrated candidate (see each entry's closure justification).

## 5. Execution sequence for the coordinator

1. **Freeze**: integrated candidate SHA, exact commands, node-ID
   collection for `tests/connectors` + `tests/db`; diff vs §3
   baselines (2,883 / integrated DB count re-measured — never
   reuse D's 383). Shrink = stop.
2. **Limiter-state cells first** (disposable PG16, then PG17):
   M16 (byte-identical rejection), M20 (crawl-delay floor),
   M15 (cooldown persistence + composition), M19 (fairness
   contention), M18 (fencing). These need no connector sends and
   fail fast.
3. **Send-path cells**: M1–M14 in order, each with the
   distributed limiter active; M4 via the §2 live-socket design;
   M3/M7/M8 use the to-write tests (declared≠actual mismatch,
   308 refusal, POST→303 bodyless).
4. **M17 transport spacing**: B `gate2b-spacing` method on a
   quiet machine; record load + CPU limits beside every timing;
   contended timing = partial, rerun uncontended before verdict.
5. **§7.2 admission traces**: per family (original 11, Wave 1a,
   1b, 2, 3 — 66 total), MockTransport + real limiter; shared-
   domain contention proof (ApplicantPro+iSolvedHire seeded
   sources) inside this step.
6. **§7.3 suites**: `test_ratelimit_db.py` +
   `test_ratelimit_walopt_db.py` + `test_connector_ingestion.py`
   green PG16+PG17; full `tests/db` per Step 6 procedure;
   G1–G5 re-verification (incl. R4 self-hosted extension);
   enrichment §9.1–§9.11 (G5); PERF harness (G6–G8) with B's
   conflict-freedom corpora (C-3) alongside.
7. **Evidence per cell**: frozen SHA, exact command, collection
   count, node diff, environment sanitization, load record,
   baseline result — one verdict word per cell
   (pass/fail/partial/not measured/blocked). Missing field =
   partial until supplied. **Any cell fail = stop** (contract).
8. **Gate feed**: M1–M20 + §7.2 + §7.3.1–.5 close **G4** and
   complete **G3** (B Gate 5 contract re-verification); §7.3.6
   closes **G5**; §7.3.7 closes **G6/G7/G8**; PG16+PG17 runs feed
   **G14**; results append to checkpoint/register (**G18**).
   G1/G2/G9–G13/G15–G17 are unaffected by this matrix and close
   on their own evidence.

## 6. What this plan does not do

No test was written or run beyond collection counts; no caps were
encoded; the M4 test is designed, not implemented. Integrated, CI
and hosted verdicts for every cell remain **not measured**.
Update 2026-12-09: coordinator dispositions for R1–R5 + pending
encodings recorded (§4 table) and filed as register entries
ERR-D-2026-188…193 (all TRIAGED); the §7.2 scope correction to 66
is binding (ERR-D-2026-192). No §7 execution has occurred yet.
