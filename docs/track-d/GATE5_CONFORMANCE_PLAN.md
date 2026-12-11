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

**Counts at plan time: C = 9 (M1, M2, M5, M6, M9, M10, M11, M12,
M13); W = 7 (M3, M4, M7, M8, M14, M15, M20); I = 4 (M16–M19).**
Every cell additionally requires its admission-trace assertion on
the integrated candidate; a C classification never closes a cell.

### Reconciliation 2026-12-10 (JI-PROMPT-2026-12-10-01 D-O1)

**Correction (visible supersession):** the coordinator summary
reported "15/20 D-side cells proven". That count was wrong. The
seven W cells were written and run D-side on 2026-12-09
(`tests/connectors/test_gate5_conformance.py`, commit `d4fc36f`;
M8 defect fixed `20b91c5`, ERR-D-2026-194), so the D-side halves
proven are **16/20**: the 9 C cells plus M3, M4, M7, M8, M14, M15,
M20. The earlier "15" apparently excluded one of the seven
(6/7 passing was reported before the M8 fix landed; with M8 green
the count is 7/7). Per-cell evidence:

| Cell | D-side verdict | Evidence (test node) |
|---|---|---|
| M1 | pass (send-path) | `test_shared_security.py::test_oversized_body_rejected` |
| M2 | pass (send-path) | `test_decompression_bomb_rejected` + A22 streaming suite |
| M3 | pass (send-path) | `test_gate5_conformance.py::test_m3_overdeclared_length_fails_closed`, `test_m3_underdeclared_length_never_materializes_extra_bytes`, `test_m3_malformed_length_fails_closed_on_wire`, `test_m3_malformed_length_streaming_cap_binds_actual_bytes` |
| M4 | pass (send-path) | `test_m4_live_gzip_content_length`, `test_m4_live_gzip_chunked`, `test_m4_live_gzip_behind_302`, `test_m4_double_encoded_decodes_exactly_once`, `test_m4_known_bad_rehearsal_fails_with_decoding_error` (real-socket server) |
| M5 | pass (send-path) | `test_redirect_chain_bounded` |
| M6 | pass (send-path) | `test_cross_origin_redirect_strips_credentials` |
| M7 | pass (send-path) | `test_m7_cross_origin_308_refused_hop_not_dispatched`, `test_m7_cross_origin_308_get_refused_fail_closed`, `test_m7_same_origin_308_preserves_method_and_body` (+ 307 in shared-security) |
| M8 | pass (send-path) | `test_m8_post_converted_to_bodyless_get` (301/302/303), `test_m8_post_303_cross_origin_also_strips_credentials`, `test_m8_post_303_real_wire_hop_headers` — green after ERR-D-2026-194 fix `20b91c5` |
| M9 | pass (send-path) | `test_public_read_does_not_follow_redirect` |
| M10 | pass (send-path) | `test_dns_rebinding_answer_blocked` |
| M11 | pass (send-path) | `test_destination_pinned_to_validated_ip` |
| M12 | pass (send-path) | `test_ip_literal_private_destination_blocked` + 12-case parametrization |
| M13 | pass (send-path) | `test_post_not_retried_without_read_only_verification` |
| M14 | pass (D-side halves) | `test_m14_retry_consumes_fresh_token_each_attempt`, `test_m14_readonly_post_retry_honors_retry_after`, `test_m14_non_readonly_post_never_retries_even_on_429` |
| M15 | pass (D-side halves) | `test_m15_retry_after_seconds_wait_applied`, `test_m15_retry_after_http_date_wait_applied`, `test_m15_persisted_cooldown_blocks_claim_until_expiry` (disposable PG16+PG17) |
| M16 | not measured (integrated-only) | B state assertion; no D analogue |
| M17 | not measured (integrated-only) | B spacing harness re-run on integrated candidate |
| M18 | not measured (integrated-only) | B/E fencing surface |
| M19 | not measured (integrated-only) | B fairness contention proof |
| M20 | pass (D-side halves) | `test_m20_robots_crawl_delay_group_scoped`, `test_m20_robots_gate_exposes_crawl_delay`, `test_m20_csod_declaration_matches_floor`, `test_m20_bucket_spacing_floor_mechanism` |

Reconciled classification: **16 D-side-proven (M1–M15, M20),
4 integrated-only (M16–M19), 0 to-write remaining.** Every cell's
admission half remains integrated-only; no cell is closed by
D-side evidence. The W rows in the table above describe plan-time
state and are superseded by this table.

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

**Trace preparation executed 2026-12-10 (D-O1):**
`tests/connectors/test_gate5_traces.py` (265 passed, 1
integrated-only skip, run on pristine `c6a1fb6` + this file)
drives every connector's listing route through a recording
transport seam and asserts, per request: domain derivation from
the actual destination host (route-aware platform keys; JazzHR
`api.resumatorapi.com` → `platform:jazzhr:api`, all other hosts
public; Jobvite `api.jobvite.com` → `platform:jobvite:api`, public
route otherwise — observed live in-trace: jobvite drove
`app.jobvite.com`, public derivation); the 9 self-hosted platforms
derive source+host only (no phantom platform domain); shared
cores for applicantpro/isolvedhire/comeet; no dispatch to
non-public IP literals; D-side limiter buckets exist only for
recorded hosts (entry host charged per `request()` call; redirect
hops do not re-charge D-side — per-hop re-admission is the merged
context's M5 admission half). Context-seam probes per connector:
rejected destination (A24 pinning seam) dispatches nothing;
redirect hop re-derives the destination host; retry attempts each
recorded. Per-connector verdicts (evidence
`integration/evidence/overnight-2026-12-10/d-o1-o7/`):
**10 pass** (listing completed on stub bodies: ashby, careerplug,
eightfoldai, gohire, manatal, paycom, pinpoint, talenetic,
teamtailor, workable), **55 partial** (requests recorded, all
trace assertions green, connector failed closed on the generic
stub body — routes past the first response not exercised; parse
correctness itself is proven by the per-connector suites),
**1 not-measured** (comeet — publisher-token-blocked,
`MissingTokenError` before dispatch, by design). 66/66 trace
completion is **not** claimed: the distributed-admission half
(exactly-one PostgreSQL reservation per attempt) remains
integrated-only (ERR-D-2026-192 closure condition unchanged).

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

**Baseline supersession 2026-12-10 (D-O7):** the 2,883 count is
superseded by the frozen node-ID baseline at `c6a1fb6`:
`tests/connectors` **2,917** nodes (SHA-256 `e1bd3fc6…`), shared-
security core **304** (`efb949ae…`), broad scope (tests − db −
benchmarks) **3,533** (`5ededb08…`). Delta 2,883 → 2,917 is purely
additive (+34: the `test_gate5_conformance.py` file, 26 passed +
8 integrated-only/env-gated skips; zero removals — verified by
node-ID set comparison, not by totals). Frozen sets and the
diff-classification procedure (added / renamed / removed /
parametrization / consolidated / deselected / skipped; unexplained
loss = stop) live in `node-id-baselines/` beside this plan. The
stop rule now binds against the 2,917-node set.

**Baseline refresh 2026-12-10 (D-O3 integration):** the frozen
sets were refreshed on the integrated tree (`1ca7b36`):
connectors **3,247** (`ec266bac…`), broad **3,863**
(`917825aa…`), shared-security core **304** byte-identical
(`efb949ae…`). Delta vs the 2,917 freeze is purely additive
(0 removed / +330 added: 266 gate5 traces, 42 o4_o5 audit, 15
runtime-compat, 7 D-O2). The stop rule then bound against the
3,247-node set.

**Baseline refresh 2026-12-10 (D-O6 landing):** refreshed again
at `97fd708` (prescan fix): connectors **3,249** (`97ab8e3d…`),
broad **3,865** (`844cc603…`), shared-security core **306**
(`edfe879c…`; prior 304 preserved as subset). Delta purely
additive (0 removed / +2 prescan regression tests in every
scope). The stop rule now binds against the 3,249-node set.

**R-D1 correction 2026-12-10 (JI-PROMPT-2026-12-10-02):** the
broad 3,865 baseline excluded `tests/benchmarks`; the regression
scope (`tests --ignore=tests/db`) collects **3,920** — the
55-node delta is exactly `tests/benchmarks/test_benchmark_offline.py`
(scope difference, proven by set diff). Authoritative broad
baseline is now `broad-3920.txt` (`ab6b2d81…`). Connectors 3,249
and shared-security 306 re-verified byte-identical at `93c8c2c`.
See `TEST_COLLECTION_RECONCILIATION.md` R-D1/R-D2/R-D3.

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

At plan time no test had been written or run beyond collection
counts and the M4 test was designed, not implemented. Superseded
2026-12-09/10: the seven W-cell tests were written and run
(`test_gate5_conformance.py`), M4 implemented with the real-socket
design, the M8 defect found and fixed (ERR-D-2026-194), and the
§7.2 trace harness prepared (`test_gate5_traces.py`, D-O1).
Integrated, CI and hosted verdicts for every cell remain
**not measured**.
Update 2026-12-09: coordinator dispositions for R1–R5 + pending
encodings recorded (§4 table) and filed as register entries
ERR-D-2026-188…193 (all TRIAGED); the §7.2 scope correction to 66
is binding (ERR-D-2026-192). No §7 execution has occurred yet.

## Contract pin update 2026-12-10 — V2

GATE5_CONTRACTS_V3.md (B59 `88c38d7`, SHA-256
`ad028552009c589d86cf2ab143808dd5e872b22fe5320f8310f8789e2121c882`)
supersedes V1 (`e2c78dae…`) as the §7 execution pin. Verified by D:
§7 is byte-identical between V1 and V2 (6,185 chars; cells M1–M20
unchanged), so all cell mappings, test verdicts and the M4 design in
this plan carry over without change. §1 now carries the B57
route-aware caps in-body (JazzHR host-derived split, Jobvite
API-scoped quota, 9-member self-hosted set, iCIMS/Taleo/SAP/
Teamtailor/Freshteam encodings) — spot-checked present; full D
cross-check remains the §7 integrated-candidate step (ERR-189/190/
191/193 closure conditions unchanged).

## 9. Contract V3 pin (2026-12-10, B70 dd1ce47)
GATE5_CONTRACTS_V3 (SHA-256 9688ee29...) supersedes V2. D-verified: SHA matches; §7 byte-identical V2->V3 (6,186 chars) — the 16/20 D-side results and trace harness remain valid against V3. §1 adds B60 poll-token semantics (poll caps gate poll initiation only; pagination/detail are rate-governed, not poll-capped) and B65 limiter fixes. Trace implication: §7.2 admission expectations must charge pagination/detail attempts to rate domains only, never to poll-cap buckets; D-side trace assertions already model per-attempt rate accounting (poll-cap charging was never asserted D-side), so no trace change is required — the integrated trace run must assert the poll-token rule explicitly.

## 10. Contract V3.1 pin (2026-12-10, B73 3492041)
GATE5_CONTRACTS_V3.md amended to V3.1 in place (SHA-256 9747214c...; supersedes 9688ee29). D-verified: §7 byte-identical to V2/V3 (6,186 chars) — 16/20 D-side results and trace harness remain valid. B final candidate regression: offline 1,434/1,434, DB 418/420 PG16+PG17 (timing-class only). Step 6 checklist: TRACK_B_FINAL_REPORT.md. Integrated §7 execution against V3.1 remains coordinator-gated.

## 11. Contract V3.2 pin (2026-12-10, B78; B closed @d659d051) — INT-05 re-pin 2026-12-11
GATE5_CONTRACTS_V3.md amended to V3.2 (SHA-256 ad028552...; supersedes V3.1 9747214c). INT-05 verified on candidate 9a4f44d: §7 byte-identical V3.1→V3.2 (6,186 chars, SHA-256 prefix 45b7a779) and §2A byte-identical (8,271 chars incl. heading, prefix a048e550) — M1–M20 cells and §2A sizing unchanged. V3.2 deltas: B77 Retry-After fail-closed quarantine (§1, migration 0036 provisional → candidate 0046 via INT-02), B53 preserved-experimental disposition (§2B/§4B), B76 restart-spacing harness verdict, base-state/matrix updates. Integrated §7 execution against V3.2: docs/track-d/int-05-conformance-2026-12-11.md.
