# Track B — Final Implementation Handoff (JI-PROMPT-2026-12-08-01)

Prepared 2026-12-09 under Uzair Decision 5 (2026-12-09 14:58 IST);
reconciled 2026-12-09 under the final decisions (17:57 IST, §39.35);
updated through B50+ under Uzair Decision 5 (2026-12-09 23:48 IST,
Gate 5 contract publication); reconciled through **B78** (2026-12-10: overnight directive
candidate B73 `3492041` + B74 packaging; B75 post-push
verification; B76 restart-spacing investigation; B77 Retry-After
quarantine; B78 closeout under Uzair's acceptance decisions
§39.77, on `ji-2026-12-08-01-gate5`, worktree `track-b-gate5`).
The final report is
[TRACK_B_FINAL_REPORT.md](TRACK_B_FINAL_REPORT.md).
The normative contract pin is now
[GATE5_CONTRACTS_V3.md](GATE5_CONTRACTS_V3.md) **V3.2** (V3.1
superseded by the B78 amendment, retained for audit; V2
`30b7a817…` and V1 `e2c78dae…` superseded); the cumulative
acceptance matrix is [ACCEPTANCE_MATRIX.md](ACCEPTANCE_MATRIX.md)
(46 rows: 31 PASS local / 11 PARTIAL / 1 BLOCKED / 3 NOT
MEASURED / 0 FAIL classifications — distinct from the four
retained regression timing failures). Remote verified through
**B74** @ `2fbe74374f4b26faf20f02a79f96c0ebac798dea` (B60–B74
53/53 @ `ae287a7a`; stale-migration deletions `c981a814` +
`2fbe7437` landed; remote tree is a runnable chain; main and
final-backend-integration unchanged). B75–B78 ride the
consolidated preservation batch (§39.78).

**Final status (Uzair, 2026-12-10):** Track B core
implementation — **COMPLETE**. Local verification —
**SUBSTANTIALLY COMPLETE**, with explicitly retained timing
failures and acceptance conditions. GitHub preservation —
**COMPLETE through B74**. Integration handoff — **ACCEPTED FOR
PREPARATION** (this document transfers the candidate to the
master coordinator). Integrated acceptance — **PENDING**.
Hosted acceptance — **PENDING**. Activation readiness — **NOT
APPROVED**. The 291-file base-lineage divergence is retained;
do not blindly merge the preservation branch (§1.2). All
permanent problem IDs and original failure evidence remain
preserved.

**Status vocabulary:** pass / fail / partial / estimated /
not measured / blocked. Every claim below is labelled. **Hosted
behaviour is NOT measured anywhere in Track B** — all results are
local disposable PostgreSQL 16/17 unless stated otherwise. Hosted
production state throughout: revision 0021, 152 jobs, extraction
off, zero publication approvals (unchanged by this track).

**Scope:** PERF-2026-12-07-06 (distributed rate limiter),
PERF-2026-12-07-07 (large-board persistence deadline),
PERF-2026-12-07-08 (deferred-enrichment convergence), plus
PERF-2026-12-08-01…04 found during execution. Prompt approved
2026-12-08 01:02 IST with amendments M22–M29; verbatim approved
prompt: `docs/track-b-evidence-2026-12-08/APPROVED_PROMPT_JI-PROMPT-2026-12-08-01.md`.
Authoritative running record: `IMPLEMENTATION_CHECKPOINT.md` §39
(§39.1–§39.78; §39.57 Gate 5 publication, §39.61 V2
reconciliation, §39.71 V3 + acceptance matrix, §39.77 Uzair
acceptance decisions). B28–B78 results are folded in below;
B53's partitioned reserve is approved as preserved experimental
research only — permanent adoption NOT approved — see §10.

**Gate 0 pin:** `final-backend-integration` @
`e17b5633cc5d720f7e91a4737274c40c62271520`; `main` @
`58ba693eab9ca00247d7d00be57c3cf749f409ac` (unchanged throughout);
S1 run 47900828363 green PG16+PG17 (247/247 DB tests twice per
leg). Pin record:
`integration/evidence/distributed-limiter-2026-12-08/gate0/GATE0_PIN_2026-12-08.md`.

---

## 1. Milestone branches and remote SHAs

Remote repository: `khanuzair-f15/ATS`. Preservation method:
push-files raw bytes, explicit staging, 100% blob verification
(per-file pre-2026-12-09; bulk `verify_tree.py` under
JI-PROMPT-2026-12-09-01 thereafter). Sync record:
`~/workspace/jobindex-q22/repo-integration.muse-github-snapshot-sync.json`.

### 1.1 Branch heads (remote, verified)

| Branch | Remote head | Contents |
|---|---|---|
| `track-b/gate1b-b1-2026-12-08` | `32b74765…` (coordinator head after B4) | B1–B4 (Gate 1A/1B/3 Step 1 evidence) |
| `track-b/gate2-limiter-2026-12-08` | `2fbe74374f4b26faf20f02a79f96c0ebac798dea` | B4-G2…B74 cumulative (see §1.2); runnable chain |
| `final-backend-integration` | `e17b5633…` (pin; untouched by Track B) | integration base |
| `main` | `58ba693e…` (untouched) | — |

### 1.2 Per-milestone register

Remote SHAs are snapshot commits on the branches above; local SHAs
are commits on `ji-2026-12-08-01-limiter` (or its merged
workstreams). "Remotely verified" = blob equality confirmed after
push. Cumulative supersession applies to
`IMPLEMENTATION_CHECKPOINT.md`: each preservation carries the
final cumulative checkpoint state, superseding intermediate
states (recorded §39.29/§39.33).

| Milestone | Content | Local | Remote | Status |
|---|---|---|---|---|
| B1 | Gate 1A prototype + evidence | — | `0ccba1712c347e5811c43dfe06d0e97d4a98e5a1` | remotely verified |
| WIP | evidence snapshot | — | `47589c39…` | remotely verified |
| B2 | Gate 3 Step 1 closeout, PERF-2026-12-08-01 registered, prompt preserved | `739b88f` | `f8256a53c4430fc7c349c54e77916039042ff664` | remotely verified (28/28) |
| B3 | WAL investigation start / Gate 3 segments 15–20 | — | `421b49606359e439d5d55a8cec36f3a594a85143` | remotely verified |
| B4 | Gate 1B checkpoint preservation | — | `32b74765…` | remotely verified |
| B4-G2 | Gate 2 limiter implementation | `7648b3b…` | `02bec4d02ef6cad6c64edc669aaaf6b662d2f785` | remotely verified (16/16); **base deviation**: branch parented on `main` (create_branch ignored from_sha) — contents exact, ancestry reconciled at integration, do not blindly merge |
| B5 | Gate C changes (0026 RLS/revokes, lock order) | — | `0c2fdb4107bf51c09e0de811784f6f2bec7a235d` | remotely verified (4/4) |
| B6 | Strict-spacing fix | `cb7629f` | `94e43bcec6ea99ed8a25ccfd6102c1afc67a4635` | remotely verified (9/9) |
| B7 | Vendor quota research | `1f59c45` | `2629aca3…` (final, after CRLF byte fix; sync record also holds pre-fix snapshot `5d8ad1fb…`) | remotely verified (8/8) |
| B8 | D7 gap dispositions G1–G5 + merge behaviours | `b896761` | `9b3f1253…` | remotely verified (4/4) |
| B9 | Gate 4 enrichment contract v1 + verification | `19fc158` | `1699a10cbedc590117495547f0e860452acdd297` | remotely verified (6 files) |
| B10 | WAL investigation + decision packet | `3247d42` | `000c3b29aa71b2faf8804ee14bb06db22c4d65cc` | remotely verified (24 files) |
| B11 | Gate 4 enrichment implementation | `c994144` | `e9e6e3433860f1e3d6b48e2bb8ef27138e0426cc` | remotely verified (16/16) |
| B12 | Dedup profiling (PERF-01 root cause, PERF-02/-03 found) | `17192b1` | `69426883d4801f486034eb208db9141f60f6ac41` | remotely verified (43 files) |
| B13 | WAL + Gate 3 Step 2 decisions recorded | `0ec4497` | `f4bcc932…` (with B16) | remotely verified |
| B14 | WAL optimizations C1–C8+C10 | `c27acdc` | `4bf5cd04c2045074f8907ab0cbed29352acd6b46` | remotely verified |
| B15 | OP-A dedup integrity + V3fix | `c010726` | `dd7326f47c4c1a5099de81a8ea4c167b0b96f7c0` | remotely verified |
| B16 | PG17 verification + Retry-After composition | `0ba34ad` | `f4bcc932…` (with B13) | remotely verified |
| B17 | Track E B14 deadlock re-verification PASS recorded | `e326c9c` | `789d5581ce8c5670477ceedd57d549fa961e11f5` | remotely verified |
| B18 | Phase D approval with amendments (§39.20) | `6a771c8` | `0ce1f427…` (consolidated) | remotely verified |
| B19 | Phase D staged persistence + PERF-04 fix | `f9e662e` | `0ce1f427…` | remotely verified |
| B20 | Phase D verification, reserve re-derivation | `872f434` | `0ce1f427…` | remotely verified |
| B21 | JI-PROMPT-2026-12-09-01 adopted | `0852a75` | `0ce1f427…` | remotely verified |
| B22 | Track D Step 6 PERF reproductions recorded | `23d68fe` | `0ce1f427…` | remotely verified |
| B23 | Step 6 harness re-run + preservation package | `8d01cc4` | `0ce1f427…` | remotely verified |
| B24 | PERF-02 union-completeness fix | `6fb4696` | `0ce1f427…` | remotely verified |
| B25 | Benchmark refresh under B24 semantics | `4c161b7` | `0ce1f427…` | remotely verified |
| B26 | Pairs coefficient approved; outstanding verification recorded | `d6b7618` | `0ce1f427…` | remotely verified |
| B27 | Consolidated preservation package B18–B26 | `4c2c716` | `0ce1f427…` | remotely verified (verify_tree 39/39 + manifest blob; §39.33) |
| B28 | Memory + full-invocation timing + convergence verification (Decision 3 items 1, 2, 5; §39.30) | `4478749` | `ebc1db70…` (consolidated) | remotely verified |
| B29 | Dedup adversarial verification (Decision 3 item 3; §39.31) | `e81d6e2` | `ebc1db70…` | remotely verified |
| B30 | Staging physical-storage verification + superseded-generation cleanup (Decision 3 item 4; §39.32) | `93fcf54` | `ebc1db70…` | remotely verified |
| B31 | Preservation landing record (§39.33) | `bd93ef2` | `ebc1db70…` | remotely verified |
| B32 | This handoff (Decision 5) | `bea43d4` | `ebc1db70…` | remotely verified |
| B33 | Column-light closure inputs — finalize memory 74.5→33.2 MB @10k (§39.34) | `55ec6ac` | `ebc1db70…` | remotely verified |
| B34 | Final decisions recorded: conflict-freedom, partitioned dedup, preservation (§39.35) | `cbf0cb6` | `ebc1db70…` | remotely verified |
| B35 | C-3 component conflict-freedom implementation + verification (§39.36) | `8134543` (+ merge `6079add`) | `701eb73c…` | remotely verified (verify_tree 11/11) |
| B36 | Partitioned dedup prototype + oversized-pool blocking (§39.37) | `ac5e33b` | `227dd2be…` (consolidated) | remotely verified |
| B37 | Global byte-aware staging concurrency bound (§39.38) | `1aadf37` | `227dd2be…` | remotely verified |
| B38 | Handoff reconciliation + B28–B34 preservation package (§39.39) | `b5a1d2c` (package) | `ebc1db70a0eef856258345ad35b5521491103f3b` | remotely verified (33/33 + manifest blob) |
| B40 | B35 preservation package (§39.41) | (package) | `701eb73cd78259b72ce1a953ae2b9dce141352f2` | remotely verified |
| B42 | B35/B36 merge resolution — partitioned path feeds conflict-free partition (§39.43) | `1d9359f` | `227dd2be…` | remotely verified |
| B43 | E-R08 lone oversized-board verification (§39.44) | `9acafc0` | `227dd2be…` | remotely verified |
| B44 | B37+B43 merge; staging-bound migration renumbered 0031→0032 (§39.45) | `c847c6a` | `227dd2be…` | remotely verified |
| B45 | B36–B44 preservation package (§39.46) | `736c1dd` | `227dd2be229b3b91bee51875491597caa7e79eb6` | remotely verified (24/24 entries; 5 header-token artefacts corrected §39.47) |
| B46 | B36–B45 landed record + verify_tree correction (§39.47) | `2e0e48e` + `a99236d` | `3bb9c3a7…` (consolidated) | remotely verified |
| B47 | DEP-C-32 ceiling-addendum disposition (§39.48) | `6ca818e` | `3bb9c3a7…` | remotely verified |
| B48 | Storage-aware lone-board admission, E-R08 Option (a) (§39.49) | `f29e8b3` | `3bb9c3a7…` | remotely verified |
| B49 | E S-1 contract alignment — usable-headroom cap, lock order 1→4 (§39.50) | `6cb9e30` | `3bb9c3a7…` | remotely verified |
| B50 | B46–B49 preservation package (§39.51) | `66830c0` | `3bb9c3a7dc182c969b608080d7200c1dfe8cac64` | remotely verified (9/9 + manifest blob; parent `227dd2be…`) |
| B51 | B46–B50 landed record (§39.52) | `f1545d9` | — | local; rides next batch |
| B52 | Uzair decisions 2026-12-09 23:48 recorded (§39.53) | `cae4071` | — | local; rides next batch |
| B53 | Partitioned reserve re-derivation: fitted `R_part`, frontier-closure admission, `node_cap` revalidation (§39.54) | `4f40c06` | `ae287a7a` (B60–B74 batch) | merged B67; flag OFF; **approved as experimental research only (2026-12-10); adoption NOT approved** |
| B54 | B35 convergence + `_apply_partition` fix + reconciliation plan (§39.55) | `ffeb45f` | — | local; merged B59 |
| B55 | Storage coordination: cadence refresh, token-carry fixes, reclamation, prefix costs (§39.56) | `34dc000` | — | local; merged B59 |
| B56 | Gate 5 contract publication V1 + handoff update (§39.57) | `21a1948` | — | local; superseded by V2 |
| B57 | Gate 5 R1–R5 route-aware caps + pending encodings (§39.58) | `61911e0` | — | local; merged B59 |
| B58 | 0027 role guards; S-1 de-duplication, head `0033_lone_reservation_token` (§39.59) | `f9e34a6` | — | local; merged B59 |
| B59 | Gate 5 V2 reconciliation: merges, lock-order audit, privilege verification, 0030 revoke guard (§39.61) | `88c38d7` | `734b22b9…` | remotely verified (B51–B62 batch, 32/32) |
| B60 | Poll-token semantics: poll caps govern initiations only, `0034_poll_anchor` (§39.62) | `b84d8a2` | — | merged B67; local |
| B61 | Reconciliation sweep job + pricing, `0035_reconcile_sweep` (§39.63) | `276c848` | — | merged B67; local |
| B62 | B51–B59 preservation package (§39.64) | — | `734b22b9…` | remotely verified 32/32 (§39.68) |
| B63 | Migration & schema verification, full chain matrix PG16+PG17 (§39.65) | `de1dd84` | — | local |
| B64 | Storage lifecycle vs E S-1; PERF-2026-12-10-06…09 fixes (§39.66) | `68673d3` | — | local |
| B65 | Workstream B correctness sweep; PERF-2026-12-10-01…05 fixes (§39.67) | `bc0c7bd` | — | local |
| B66 | B51–B62 post-push verification; stale-migration deletion BLOCKED (§39.68) | `f6b5138` | — | local; deletion later landed `c981a814`/`2fbe7437` (B75) |
| B67/B68 | Unified candidate assembly: B60+B61+B53 merges, 0034/0035 renumbering (§39.69) | `d7960d77` | — | local candidate |
| B69 | Workstream F repairs: PERF-2026-12-10-10…12 + schema parity (§39.70) | `e177783` | — | local |
| B70 | Gate 5 V3 supersession + acceptance matrix + handoff (§39.71) | `dd1ce47` | — | local; V3.1 amendment B74 |
| B71 | B63 invariants at head 0035; FK re-cycle (§39.72) | `2746982` | — | local |
| B72 | PERF-2026-12-10-13 SUSET GUC fix (§39.71 F) | `513862e` | — | local |
| B73 | Workstream F full regression evidence (§39.72) | `3492041` | — | local final candidate |
| B74 | Final packaging: PERF renumbering, matrix/V3.1, preservation manifest, final report (§39.73) | `42da6a6` | `ae287a7a` | remotely verified 53/53 (B75) |
| B75 | B60–B74 preservation + deletions verified @2fbe7437; matrix 31/11/1/3 (§39.74) | `a5c406e` | — | local; B75–B78 batch |
| B76 | Restart-spacing investigation: harness basis defect, slot-anchored assertions (§39.75) | `aba40c6` | — | local; B75–B78 batch |
| B77 | Retry-After fail-closed quarantine, migration 0036 provisional (§39.76) | `53acebf` | — | local; merged `fc74cc6`; B75–B78 batch |
| B78 | Closeout: merge verification, V3.2, report/matrix/handoff reconciliation, preservation batch (§39.78) | (this commit) | — | local; push approval pending (§18 of final report) |

Merge commit `6f233b4` joins `ji-2026-12-08-01-phase-d` (B19/B20)
into the main Track B branch. Workstream branches (local):
`ji-2026-12-08-01-limiter` (main), `ji-2026-12-08-01-wal-opt`
(B14), `ji-2026-12-08-01-dedup-opa` (B15),
`ji-2026-12-08-01-phase-d` (B19/B20),
`ji-2026-12-08-01-partitioned` (B36, merged B42),
`ji-2026-12-08-01-staging-bound` (B37+B43, merged B44),
`ji-2026-12-08-01-gate5` (B56, this update).

**Base divergence (integration disposition required, unchanged):**
the full-tree diff between the local lineage and
`track-b/gate2-limiter-2026-12-08` @ `789d5581` is 330 files; 39
were milestone scope (pushed), the other **291 are pre-B18 base
divergence** (pin lineage vs the main-parented branch base,
unchanged since B17) plus the remote-only `LICENSE` (main
lineage, untouched). Recorded §39.29; the same divergence recurs
in every milestone-range manifest since (B27/B38/B45/B50 method:
milestone-range files only). Disposition at integration:
milestone preservation, **not** base replacement — the coordinator
reconciles the 291 pin-lineage files against the pin
(`e17b5633…`) and the B4-G2 main-parented ancestry (contents exact,
no blind merge) when the B slice lands; the remote-only `LICENSE`
is retained from the main lineage. No Track B milestone push has
attempted to replace the base.

---

## 2. Migration dependencies and allocated order

All Track B migration numbers are **provisional**; final numbers
and `down_revision` are set at central allocation. Allocated
ingestion order: **-02 (Track E) → -01 (Track B) → -05 (Track C)
→ -03 (Track D)**.

| Order | Revision (provisional) | Owner | down_revision (current local) | Content |
|---|---|---|---|---|
| 1 | `0025` (storage) | Track E | (E lineage) | single storage migration incl. size-cache/sub-budget state |
| 2 | `0026_limiter` | B | `0024_s7_coverage` locally; **rebase to 0025 at allocation** | `rate_domain`, `rate_reservation`, waiter/fairness state; RLS + revokes (anon/authenticated/search_reader/search_limiter denied) |
| 3 | `0027_enrichment` | B | `0026_limiter` | `job_enrichment` (RLS + revokes), task-queue index split (one-running-per-source, one-live-refresh, enrichment idempotency), dispatcher re-scoped to refresh kind |
| 4 | `0028_cluster_canonical_fix` | B | `0027_enrichment` | PERF-02 fix: deferred canonical trigger re-reads current cluster row; deferred job-membership trigger |
| 5 | `0029_limiter_wal_opt` | B | `0028_cluster_canonical_fix` | C7 drop `source_idx`; C8 partial dispatch index |
| 6 | `0030_staged_ingestion` | B | `0029_limiter_wal_opt` | `ingest_generation`, `ingest_staged_posting` (RLS + revokes) |
| 7 | `0031_partitioned_dedup_proto` | B | `0030_staged_ingestion` | B36: `blocked_reason/blocked_pool_size/blocked_attempts/next_retry_at` on `ingest_generation`; `job.dedup_prefix` + `dedup_token_count` + GIN (prototype; §3.3) |
| 8 | `0032_staging_bound` | B | `0031_partitioned_dedup_proto` | B37: `reserved_bytes/admission_requested_at/admission_deferrals/drain_until/last_progress_at` + 2 partial indexes. **Renumbered** from `0031_staging_bound` at the B44 merge (B36 took 0031); §39.38 "0031" references superseded |
| 9 | `0033_lone_reservation_token` | B | `0032_staging_bound` | B58: B-owned storage-deferral + lone-token columns + guarded FK to E's `storage_admission_reservation`. B48 `0033_storage_footprint` and B49 `0034_e_s1_contract` **deleted** — E `0025` canonical S-1 schema; no B migration creates E tables |
| 10 | `0034_poll_anchor` | B | `0033_lone_reservation_token` | B60: `rate_domain.last_poll_at` poll-initiation anchor |
| 11 | `0035_reconcile_sweep` | B | `0034_poll_anchor` | B61: `dedup_reconcile_checkpoint` sweep checkpoint |
| 12 | `0036_retry_after_quarantine` | B | `0035_reconcile_sweep` | B77 (provisional): `rate_domain.quarantine_reason` + `quarantine_review_required` (PERF-2026-12-10-15) |

Verification (local, disposable): every B migration up/down/re-up
**pass** PG16; PG17: 0027 (B16), 0029 (B14), 0030 (B20), chain
0030→0031→0032 (B44), full 0026→0033 cycle PG16+PG17 (B58);
role-privilege matrix identical under both role-creation orders
(B59; 0030 revokes guarded at B59). **Full-chain verification on
the integrated lineage (0026 rebased to E 0025, continuation
0026→0033) is outstanding** — Track E's B14 deadlock fixture ran
0029-on-0027 with schema diff-proven identical; the integrated
chain must be re-verified at the integration reservation (§6/§7).
Final numbers for 0031–0033 are set at the same central
allocation; the vendored E functions in `storage_admission.py`
are replaced by E's `retention.py` at integration (no semantic
divergence permitted).

**S1 workflow guard:** stays at 247 in the workflow. The DB test
collection grew 247 → 262 (Gate 2) → 263 (Gate C) → 277 (B11) →
288 (B15/B14/B20 era), and further with the B35/B36/B37/B48/B49
suites (§5.1 counts at B52; storage-aware alone +20, B48). The
guard change is an **operator-owned patch at integration**,
re-measured cumulatively **once** on the integrated candidate
(Track D's candidate guard is 383, never reuse 277) — never summed
from per-track counts.

---

## 3. Contracts

The normative, versioned contract set is
[GATE5_CONTRACTS_V2.md](GATE5_CONTRACTS_V2.md) (B59, Gate 5 v2;
V1 `e2c78dae…` superseded): limiter, adaptive segment sizing
(complete `choose_segment_size` contract for Track C),
persistence, dedup, enrichment, storage admission, plus the §2.6
conformance matrix (§7 there). This section summarizes the same
contracts with their evidence; where wording differs,
GATE5_CONTRACTS_V3.md governs.

### 3.1 Rate limiter (`src/jobindex/cloud/ratelimit.py`, `PgRateLimiter`)

Architecture (Gate 1B Option 1A, approved 2026-12-08 14:50 IST):
PostgreSQL-backed per-request reservations; **no slot leasing**
(fallback only with evidence + separate selection). Per-source
single-task claim exclusion + atomic stale-reclaim fencing are
mandatory and independent of the limiter.

**Domains.** Configurable source / host / platform / shared quota
domains (`DomainConfig`: `rate_rps`, `burst`, `max_concurrency`,
`daily_quota`, `min_spacing_s`, `poll_interval_s`,
`crawl_delay_s` — distinct semantics, never conflated).
`crawl_delay_s` floors spacing and caps rate at 1/delay (G3).
Domain derivation per request (`_configs_for`): source domain
(with `_SOURCE_CAPS`), host domain (actual request host via
`host_of`, trailing dots stripped — G4), platform domain (with
`_PLATFORM_CAPS`) unless self-hosted, shared domain where
provisioned.

- `SELF_HOSTED_PLATFORMS = {wpjobmanager, ejobsitesoftwarecom, jobkit}`
  → source+host only, no platform domain (G1).
- `SHARED_CORE_KEYS`: applicantpro/isolvedhire →
  `applicantpro-isolvedhire-core`; comeet → `comeet-operator`,
  provisioned by default; `source.config["shared_domain_key"]`
  overrides (G2).
- Undocumented platforms: **0.5 rps, burst 1** initial
  conservative default (`DEFAULT_RATE_RPS = 0.5`) for platform +
  host domains — an operating default pending U-03 vendor
  evidence and publication approval, **not** permanent policy and
  **not** evidence-based (B7 research: 0.5 rps has no official
  evidence on unverified routes; REPORT `6bc10e82…`).

**Encoded caps** (from Gate 1B domain table
`21280589…` + B7 research; code `_PLATFORM_CAPS` / `_SOURCE_CAPS`):

| Platform | Encoding | Basis |
|---|---|---|
| csod | rate 0.1, spacing 10 s, crawl_delay 10 | robots Crawl-delay 10 (verified) |
| leverco | rate 1.0, spacing 1 s | documented floor (zero margin — caution) |
| smartrecruiters | rate 10.0, concurrency 8 | documented (per-credential scope; encoding conservative) |
| jazzhr | rate 4.0; source poll 86,400 s | 4.0 = keyed-API ceiling, zero headroom; feed ≤1/day/account. **Route-aware domain split pending at Step 6** (§8) |
| trakstar | rate 100/300 s | 100 req / 5 min per egress IP (jsapi applicability unverified) |
| jobiqo, talenetic | crawl_delay floor 10 | boards declaring Crawl-delay 10; per-board robots read at activation may only tighten |
| personio | source poll 900 s | ≤1 poll / 15 min / board |
| hirebridge | source poll 86,400 s | ≤1/day, inferred (U-03) |
| jobvite | daily_quota 500 | documented |

Conditional caps recorded but not all encoded (B7 §39.8):
freshteam Trial 10/min, icims 10,000/day, kulaai 1,000/hr
(official conflict unresolved), sapsuccessfactors 25/min, taleo
25,000/day, zohorecruit Free 5,000 credits/day, eightfoldai
20/min customer-API-only, teamtailor feed ≤3 polls/day,
recruitee 2027-02-10 token deadline, polymer throttling
confirmed / numeric unpublished. Track D encodes quota caps in
its limiter sections at Step 6 against this contract.

**Admission.** Atomic multi-domain admission under the merged
Gate C lock order: `storage_budget_state → retention_state →
rate_domain (key order) → rate_reservation → job → job_cluster →
job_occurrence → change_event → job_tombstone →
storage_admission_reservation`. Dedup paths additionally take
the per-company advisory lock `dedup:<company>` (B29) in the
order claim/share → advisory → job → cluster, before pool
snapshots. The staging-bound refinement is resolved (B44/B49):
admission paths take E's budget lock (1, committed as the lone
token) → staging-bound advisory lock (4) → generation rows; the
persist path takes generation claim → `dedup:<company>` → job →
occurrence → cluster and never the staging lock (Gate 5 §8). C1 advisory locks
(`lock_domains`, merged-order hook exported) guard every
domain-mutating path. M24: common eligible dispatch time across
all domains; a deadline rejection (`RateLimitRejected`) consumes
nothing. Grace `min(50 ms, 0.2/max_rate)` plus
ordering-preserving late-dispatch rule. C4 unlocked poll
pre-check and C5 deadline pre-check **never authorize** — the
locked path is authoritative. C6 provisioning is
SELECT-compare (preserves concurrent updates). C2 folded fairness
counter; C3 single-transaction waiter; C10 revalidation retry
floor 50 ms.

**Pacing and spacing.** Persistent pacing: waits sleep outside
transactions; no connection is pinned while waiting (measured 0).
Strict minimum-spacing domains: dispatch-only send margin
(DB-row derived, `min(0.25, max(0.1, 0.1·spacing))` s) +
post-send anchoring (`_finish` re-stamps `last_dispatch_at`).
Post-fix: **0 transport violations** PG16 (scenarios
1/1b/3/4/5/6/7, min gaps 1.153–10.4084 s) and PG17 (1/3/4/6, min
1.1204–1.2218 s). Trade-off: strict-domain throughput couples to
response time (gaps 1.2–1.6 s @1.0 s nominal). Admission
correctness / measured dispatch pacing / residual races are
separately classified; **no maximum race window is claimed**
(M28). Hosted spacing re-measurement outstanding.

**Fencing.** Claim fencing at dispatch revalidation:
`StaleWorker` → `LostFence`, terminal, never retried in place.
Recorded caveat (Gate C): claim revalidation is an unlocked
SELECT (M28) — dispatch is not proof of claim validity at
persist; persist-side fencing is enforced by Track E's
`validate_persist_claim` share-lock before job locks.

**Cooldowns.** `note_rate_limited` persists the **full**
Retry-After on the domain (B14 Decision 3), so no worker sharing
the domain can dispatch early. Valid values beyond 86,400 s
persist in full as a fail-closed quarantine (B77,
PERF-2026-12-10-15; `quarantine_reason`, >30-day review flag,
migration 0036 provisional) — never silently truncated;
malformed values take a bounded 1.0 s default and never
quarantine. Cross-worker block, restart persistence and expiry
release regression-tested PG16+PG17 (9/9 both engines). Storage
fail-closed defers new postings; the rate slot is not refunded
(Gate C).

**Fairness.** Round-robin + 30 s aging across sources.
Opportunistic pruning; reservation retention 600 s, waiter
retention 300 s.

**Redirects / retries (merge behaviours, B8):** public_read 3xx
passthrough (charged, unfollowed); per-hop redirect
re-admission with re-attribution to the actual request host;
cross-origin redirects strip Authorization/Cookie; 307/308
cross-origin bodies fail closed; every retry consumes a fresh
reservation. POST retries: fresh reservations, shared cooldowns
(D reviews POST paths; B reviews limiter surface — Gem/JOIN
flips reviewed and supported; Taleo flip review pending, §8).

**WAL bounds** (approved framework, Uzair 2026-12-08 18:43 IST;
B14 measured, local disposable PG16+PG17; hosted **not
measured**). Original 600 B/slot bound + replacement rationale
preserved in `gate2b-wal/REPORT.md` §2.3 (prototype basis:
domain updates only — cannot cover the mandated lifecycle).

| Quantity | Approved bound | B14 measured | Verdict |
|---|---|---|---|
| Lifecycle (3-domain, ≤4w, ≤5 rps, optimized) | ≤3,200 B | 2,633–3,199 B | pass (local) |
| Lifecycle (current-code framework ceiling) | ≤4,000 B | — | framework |
| Attempt | ≤2,200 B | ≤1,581 B | pass |
| Rejection | ≤100 B | ≤96 B | pass |
| Poll | ≤50 B | 0 B | pass |
| Provisioning | ≤100 B/task | 0 B | pass |
| Readmits @≤5 rps | ≤0.05 | 0.015–0.040 (least-contended) | pass; **contended-run failures remain visible** (§5) |
| Aggregate @9,000 tenants | ≤2.5 GB/day | 0.94–1.11 GB/day | pass (**modelled**, not hosted disk) |
| 4-domain lifecycle (≤4w, ≤5 rps) | ≤3,600 B (derived, approved 2026-12-09) | 3,030–3,206 B | pass (local) |
| 10-rps lifecycle @4w | ≤5,200 B conditioned on admission p95 ≤250 ms (derived, approved) | 4,214–4,601 B least-contended; contended to 8,647 B (readmit-dominated) | pass conditioned; contended visible |

Lifecycle WAL is flat 2,623–2,624 B from 549 → 20,081 domains.
Admission p95: 63 ms (1w) / 97–104 ms (4w) local contended VM
(Gate 2B). Integrated + hosted re-measurement required before
final WAL acceptance.

**Storage (DEP-E-S5, accepted 2026-12-08 15:43 IST):**
`rate_domain` 0.547 MiB at beta cardinality (1 MiB target met,
beta-only); 4.57 MiB @10k tenants (B14 cardinality run);
reservation **9.28 MiB conservative provisional @10,000 tenants**
(range 5.2 estimated – 9.28 measured); thresholds unchanged
(400 MiB, T-S1 320, T-S2 360, tombstone 24/40, U-6 A). Track E
reconciles at integration; no double-counting with staging
storage (§3.2).

### 3.2 Staged persistence (`src/jobindex/db/staged.py`, Phase D)

Durable generations (`ingest_generation`) + staged postings
(`ingest_staged_posting`), migration 0030. Contract:

- **Generation identity + fencing:** durable generation rows;
  superseded generations are fenced (stale generations never
  overwrite newer observations); claim-token + generation
  fencing on every segment.
- **Atomic segment + checkpoint:** segment persistence and
  checkpoint advancement commit in one transaction.
  SIGKILL-mid-segment test: checkpoint == persisted rows ==
  jobs; continuation converges exactly (B20, pass).
- **Idempotent retry / continuation:** worker termination at any
  boundary (before commit, after commit, during checkpoint
  advancement, during finalization) resumes safely; finalization
  retries are safe; staged rows are deleted at finalization.
- **Complete-generation proof before closure:** closures are
  evaluated only after the generation's complete listing is
  proven; partial pages / interrupted extraction / changing
  upstream pagination never close anything. Staging hands Track
  E's seam the complete listing without pre-filtering unknown
  identities (Gate C lookup seam).
- **E seams:** tombstone lookup at finalization; storage
  admission defers **new** postings only (updates/closures
  persist) under storage fail-closed.
- **Worker routing:** generic ingestion dispatches `staged=True`
  with claim fencing; `defer_finalize` preserved.

**Reserve (approved 2026-12-09, Decision 1):**

```
R = 1.25 × (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N + 0.001·pairs))
```

- S = actual segment size, **maximum 500**, chosen adaptively by
  candidate-pool cardinality N (same-company cross-source pool,
  **not** board size), touched count T (`T_seg = S`
  conservatively when unknown), actual remaining deadline, and
  memory availability (`choose_segment_size`).
- Index-construction cost (0.00047·N) is charged **per
  invocation** — never amortized across independent invocations;
  omitted only where the path demonstrably avoids index
  construction.
- `pairs` ≈ N / distinct_titles over pool ∪ staged titles —
  an **estimated candidate multiplicity, not a guaranteed upper
  bound** on matching work. Coefficient 0.001 (fitted 0.00086,
  rounded up); **do not lower without separate evidence +
  approval**. Skewed title distributions, oversized duplicate
  groups, cross-source pools and expensive component unions must
  be verified at integration.
- Admission: R ≤ **12.0 s** ceiling within the **15 s** task
  budget, **and** R must fit the actual remaining invocation
  deadline with subsequent-operations time reserved
  (`SUBSEQUENT_RESERVE_S = 3.0`, provisional). B28 measured the
  phases independently (local): subsequent-operations total
  1.0–1.5 s (imports ~0.9 s, connect 0.05 s, limiter ~0.07 s,
  synthetic fetch+validate ~0.05 s — no network; hosted fetch /
  cold start / multi-worker waits **not measured**). Fail closed
  / defer safely when no feasible segment fits.
- **Oversized-pool liveness bound (corrected, B30/B34/B36):** the
  index term alone, 1.25 × (1 + 0.00047·N) = 12, gives
  **N ≈ 18,298** (not 19,318 as first reported — that figure
  implied a 12.6 s ceiling). Implementation-exact bounds (B36
  144-cell grid): touched (S=1,T=1) **18,252**; zero-touched
  18,288; 14 s-remaining 16,552; memory-structural 31,208.
  B25 verified N=15,000. **Blocking behaviour implemented (B36,
  migration 0031):** structural infeasibility records
  `oversized_pool_reserve|memory` + pool size + attempts +
  `next_retry_at` (backoff 300 s→3600 s cap); retries inside the
  window return `blocked` immediately; retained staged count+bytes
  accounted; `generation_status()` exposes `coverage_limited`;
  closure protection verified (no pool job closed; explicit
  `blocked_reason is None` finalize proof term); first feasible
  segment clears the block. Deadline-only infeasibility stays
  `deferred`. Relief: signature-partitioned dedup prototype
  (B36, feature-flagged OFF — §3.3); permanent adoption gated on
  the partitioned reserve re-derivation (approved 2026-12-09,
  in flight) returning an approved formula + operating envelope.
  Durable serialized index snapshots NOT implemented. Permanent
  extraction starvation is not accepted as the final architecture.
- Validation (B20 + B25, independent subprocess per segment,
  local PG16+PG17): base reserve invalidated for duplicate-dense
  pools (worst 17.23 s > 15 s); with pairs term: duplicates
  10,000 max 8.12 s (B20) / 7.51 s (B25 refresh shape), worst
  measured/reserve ratio 0.65, all other scenarios max ≤6.13 s;
  multi-source pool N=15,000 (board 10,000) max 1.65 s — sizing
  used pool, not board. B29 skew re-validation (dedup phase):
  post-fix measured/reserve 0.27–0.90 across skew shapes;
  chain/variants at 0.87–0.90 for the dedup phase alone under
  contention — full-segment re-validation at integration still
  required; no coefficient change. B28 full-invocation timing
  (honest 15 s from process start, load ~2.2): max wall
  **4.11 s** across 1,500/10,000 normal+duplicates, zero
  deferrals; under load 4–13 segments defer fail-closed as
  designed (contention artefact, recorded).

**Memory:** strict 64 MB segment-attributable target
(`SEGMENT_MEMORY_BUDGET_MB = 64.0`), unchanged. B28
matched-baseline measurement (same-process baseline 67 MB, not
~77): finalizing invocation incremental 74.5 MB (initial-10k) /
73.0 MB (duplicates-10k) — **target NOT met** (exceedance
~10 MB); every non-finalizing segment ≤36 MB; finalize at
5,000 ≤43 MB. Cause: `_finalize_locked` whole-board ORM
materialization. **B33 fix** (column-light closure inputs,
same lock order/semantics): finalize incremental **33.2 MB**
(initial-10k), 28.5 MB (duplicates-10k), 24.5/19.1 MB @5,000;
non-finalizing max 36.4 MB — **strict 64 MB target met
locally**; hosted re-measurement (incl. native allocations,
larger cross-source pools) still required.

**Staging storage (B30, physical — logical deletion ≠ physical
reclamation):** physical peak @10,000 staged **6.898 MiB**
(heap 5.586 + indexes 1.219 + generation 64 KiB); logical
payload+hash 4.871 MiB (511 B/row), physical/logical 1.40×;
jobs displaced at peak **2,951** (measured 2,451 B/job).
Finalization deletes rows; physical retained pre-vacuum
10.125 MiB (full-run transient ≈10.2 MiB ≈ 4,359 jobs);
VACUUM truncates heap to 0 with exact reuse (run-2 heap peak ==
run-1); indexes retain a high-water mark (1.273→2.070 MiB
after one cycle; 5.51 MiB after four abandonment cycles) —
periodic REINDEX/VACUUM FULL is a Track E ops item. The
**27.21 MiB rapid-cycle measurement remains visible**; no
universal 2×-single-run physical bound is claimed. **Orphan
defect fixed (B30):** superseded generations previously kept
all staged rows forever (unbounded); `create_generation` now
deletes superseded generations' staged postings in the same
transaction (generation rows retained as audit). Concurrent
3×10,000 peak 20.77 MiB (8,887 jobs, linear). Storage-admission
deferral bounded (staged rows stable at 10,000 across repeated
closed-admission calls). Track E consumes the physical peak
into G5 (replacing the 6.84 MiB logical placeholder), no
double-counting vs the 9.28 MiB limiter reservation;
pre-staging admission, dormant-generation expiry, audit
retention and index maintenance coordinated with E (B36).
**Concurrent envelope + lone-board admission (B37/B48/B49,
§3.5):** ≤3 boards AND ≤30 MiB charges (peak staged physical
28.297 MiB under envelope); lone boards above the envelope
(~30,570 postings) admitted only against E S-1 usable headroom
(340 MiB) — the B43 400 MiB bypass at E-cap corpus is closed on
the staging side.

**Convergence (B28):** duplicates-10,000 = **580 invocations,
1,487 s total, overhead fraction 0.51** (~1.3 s
startup/connect/limiter/fetch per invocation); initial-10,000
= 56 invocations, 133 s, 0.53. Provisional-correctness
evidence only, **not** a final efficiency guarantee; invocation
count is pairs-coefficient-bound (lowering needs separate
approval, not adopted).

### 3.3 Deduplication (`src/jobindex/db/ingestion.py`, OP-A + B24)

- **V3fix:** column-light pool loaded once per call,
  tokenize-once, prefix-filtered inverted index with exact
  Jaccard bound (no candidate caps — caps rejected, recall
  0.03–0.07). Partition equals brute-force reference exactly on
  randomized/adversarial boards (B15). Peak pool+index memory
  21.26 MB @10,000 (≈2.1 KB/job); index build 0.00047·N s.
  OP-B (stored tokens, 163 B/job) preserved as future
  alternative only, not approved.
- **Touched-filter:** new / content-changed / reopened /
  stale-version postings plus enrichment-path invalidation
  (full invalidation set); identical refresh touches 0.
- **Duplicate decision:** `is_duplicate_with_tokens` at
  **0.85** direct-match threshold (contract C-3). **Do not
  change threshold semantics** to satisfy harness expectations;
  sub-threshold pairs (e.g. 0.75/0.80) correctly stay
  unclustered.
- **Component formation (B24 → B35):** each touched job's full
  duplicate component — transitive closure over duplicate edges
  plus existing cluster co-membership — is partitioned by
  `dedup.partition_conflict_free` (C-3 amendment, below) and
  applied via `_partition_and_apply`/`_apply_partition`
  (plan-then-write, Gate C lock order job→job_cluster by id,
  canonical ownership recomputed per group, emptied clusters
  deleted, no orphans). B24's `_union_component` (first-match
  union completeness) is superseded by the B35 partition; its
  completeness property (whole component, signature-grouped
  scoring) is preserved. Neighbours scored once per (company,
  tokens, country, employment, city, remote) signature through
  the prefix index — duplicate-dense pools stay linear.
  Deterministic canonical selection (`choose_canonical`: live,
  first_seen_at, description length, stable tie-breaks, id).
  **Adversarial verification (B29, PG16+PG17):** bridge chain +
  diamond — all 24 ingestion permutations give identical
  partition + canonical (**pass**); hard negatives — direct
  country/employment/city/remote conflicts and
  partial-signature bridges never link (**pass**); skew timing
  — pre-fix dedup phase exceeded reserve on every skew shape
  (chain 2.85×, variants 5.99× contended), three
  exactness-preserving fixes (signature prefix index +
  per-signature scoring, prefix probing, bulk union UPDATEs +
  token cache), post-fix ratios 0.27–0.90 (see §3.2);
  **two concurrent-union defects reproduced and fixed:**
  (1) canonical-flip commit abort when a concurrently created
  cluster row was invisible to the pre-lock snapshot — fix:
  lock members, re-expand co-membership from locked rows until
  closed; (2) concurrent cross-source split clusters that
  identical refreshes never re-bridge — fix: **per-company
  advisory lock (`dedup:<company>`)** before the pool snapshot
  and before `load_existing` in generic/staged/Greenhouse
  paths (lock order: claim/share → advisory → job → cluster).
  Post-fix: one survivor, no orphans, no deadlock in tested
  scenarios. **C-3 amendment implemented (B35, accepted locally
  2026-12-09; `DEDUP_VERSION = phase-h-v2-conflict-free`):**
  component-level conflict-freedom — a cluster contains no pair
  with a known hard-attribute conflict (country, employment,
  city unless both remote, remote-vs-onsite). Kruskal-style
  partition (duplicate edges first, then co-membership edges;
  signature-ordered; an edge unions iff the merged group stays
  pairwise conflict-free). Unknown bridges attach to the
  signature-smallest conflict-free side, never merge conflicting
  sides; a bridge conflicting everywhere stays unclustered.
  0.85 + remote exceptions retained. Verification PASS:
  120-permutation order independence, unknown bridges, hard
  negatives, pre-amendment cluster split on touch, concurrent
  unions conflict-free PG16+PG17, enrichment flips split,
  cross-source recall. **Recall trade-off (synthetic corpus, 125
  postings / 132 true pairs — not production proof): false
  merges 530→53 (477 prevented), false splits 0→35, recall
  1.000→0.735**; residuals are inherent unknown-attribute
  ambiguity. Untouched pre-amendment clusters reconcile on first
  touch; backfill sweep = integration decision (no hosted
  backfill authorized). Skew timing: ratios 0.134–0.497 at
  loadavg 1.72; contended 0.94–1.97 (and 1.52–1.63 in the B44
  combined run, reproduced pre-merge) — controlled-load
  integrated re-verification required (§5.2).
- **Partitioned dedup prototype (B36+B42, feature-flagged OFF):**
  stored lexicographic prefix tokens + token count (GIN, ~100
  B/job incl. index for E accounting); exactness via
  prefix-filter theorem + token-count bound + frontier fetch
  closure + NULL-prefix fetch; components close across
  partitions before union/conflict evaluation (B35-safe).
  **0 mismatches vs full-pool reference at 25,000 / 40,000 /
  degenerate-25,000;** segments progress where the default path
  blocks (25k: 10 segments max 11.9 s; 40k: 17 max 10.6 s).
  Reserve at N_eff bounds most segments but exceedances reach
  1.47× + one degenerate segment 22.8 s — **adoption requires
  the partitioned reserve re-derivation** (approved 2026-12-09,
  in flight; must price frontier expansion/component
  cardinality and test the single-touched-posting
  oversized-component case). No serialized snapshots; no
  coefficient changed.
  scenarios. **C-3 amendment landed (B35, accepted locally
  2026-12-09):** an unknown-attribute bridge can merge components
  with known hard-attribute conflicts under pairwise
  connected-components semantics; component-level
  conflict-freedom (`partition_conflict_free`) is implemented:
  unknown-attribute bridges must not merge conflicting
  components, ambiguous bridges attach deterministically to at
  most one conflict-free side, 0.85 threshold + remote-location
  exceptions retained. **Measured recall trade-off (synthetic
  corpus only — not production-quality proof):** false merges
  530 → 53, false splits 0 → 35, recall 1.000 → 0.735 on the
  supplied 125-posting ground-truth corpus (`conflict_recall.py`);
  residuals are inherent unknown-attribute ambiguity.
  **Convergence (B54):** final partitions verified identical to
  the from-scratch conflict-free reference across forged
  pre-amendment, first-match, and partially enriched histories,
  enrichment flips, concurrent cross-source updates, and touch
  orders (PG16; PG17 spot) — see
  `gate3-opa/ADDENDUM_CONVERGENCE.md`, which also carries the
  reconciliation plan for untouched pre-amendment clusters
  (touch-driven vs scheduled sweep vs integration-time one-off,
  with measured local costs; no hosted backfill authorized).
- **PERF-02 fix:** migration 0028 (deferred trigger re-reads
  current state; membership trigger) + B24 union completeness.
  Invalid canonical moves still abort.
- **PERF-03 fix:** atomic cluster union; two-session concurrency
  verified; no cross-cluster steal, no orphans.
- **PERF-04 fix:** `persist_greenhouse_posts` now invokes shared
  `_assign_dedup` with generic-equivalent touched/version-check
  semantics; regression test proves duplicate merge + canonical.
  **Greenhouse closure logic remains its own implementation —
  ingestion paths are NOT declared fully equivalent**;
  Greenhouse closure equivalence is a Step 6 item (§7).
- Dedup marginal cost (B15): 5.78/7.28/10.04 ms/job @1,500/
  5,000/10,000. Initial ingest 2.38/24.53/81.80/179.56 s
  @140/1,500/5,000/10,000 (single-task, pre-staging).

### 3.4 Enrichment (`src/jobindex/cloud/enrichment.py`, Gate 4)

Contract: `gate4/CONTRACT_V1.md` (`83cd2486…`), REPORT
`306e509d…`. Implementation conformance §9.1–§9.11: **11/11
pass** B-side (`tests/db/test_enrichment_db.py`).

- Task kind `enrichment_followup`; enqueued immediately on
  observation of an eligible posting (never deferred to next
  listing cycle); idempotency key `(job_origin_identity,
  detail_revision)`.
- Six-state machine: `needs_detail`, `enriched`,
  `stale_detail`, `detail_unavailable_transient`,
  `detail_unavailable_permanent`, `closed`; every transition
  records trigger + timestamp; M26 triggers incl. 7-day
  freshness expiry, detail change, reprocessing, source
  reactivation; closure cancels pending follow-ups.
- Claim: fairness-ordered aging → round-robin → FIFO; claim-time
  budget 20/source/run; max-4 jittered retries; fenced
  persistence (`LostFence` terminal); detail fetches admitted
  through the limiter via the existing `fetch_detail` path.
  `observe_listing` seam in both generic and Greenhouse persist
  paths.
- Verification (prototype, disposable PG16, synthetic):
  Figma-like 136/140 eligible converged in 8 cycles, 0 budget
  violations; RR+aging bounds small-source wait 5.5–7.7 s
  (FIFO gradient 6.3→12.5 s was the PERF-08 mechanism); retry
  20% converges in 13 cycles, 1.30× overhead, no unbounded path.
- **DEP-C-33 published: planning f = 0.20** (mechanics measured,
  change rates assumed; steady f ≈0.18, spike ≈0.30; budget 20
  marginally insufficient at W=6 — needs ≥23/cycle or W≥8,
  recorded as Step 2 input; re-measure post-beta). Track C
  stability re-check: N≈70 sustainable at f=0.20 (47 during
  spike).

### 3.5 Storage admission (B37 envelope + B48/B49 E S-1 lone path)

Full contract: GATE5_CONTRACTS_V3.md §6. Summary:

- **Layer 1 (B37):** ≤3 admitted boards AND ≤30 MiB effective
  charges, DB-enforced in `stage_postings` under one advisory
  xact lock (before generation row lock; persist path never
  takes it). Charge = `max(count_est×700 B, logical×1.40)×1.47`.
  Drain charges (300 s provisional window) count against the
  budget; reservations idempotent per generation; crash →
  dormant expiry (3600 s TTL + cap 8 idle) via B30 cleanup;
  persist deferrals bump `last_progress_at`. Fairness FIFO by
  first-deferral stamp; `concurrency-deferred` 60 s cadence.
  Bench: peak charge 29.44 MiB, peak staged physical 28.297 MiB
  (≈12,100 jobs displaced — G5 staging term), FIFO held, crash
  reclaim PASS.
- **Layer 2 (B43 finding → B48 → B49):** lone boards exceed the
  envelope by design above 30,570 postings; B43 proved the
  400 MiB contract bypassable at E-cap corpus (60k→~415.9 MiB,
  100k→~445 MiB; storage boundary ~39,972 @362.4 MiB corpus).
  B49 consumes E's `reserve/revalidate/release_lone_board` +
  `storage_footprint_snapshot` (vendored verbatim, E-owned);
  lone cap = **340 MiB usable headroom** (400 hard never
  bypassed); B37 charge passed as `candidate_peak_bytes`.
  Lock order **budget (1) → staging (4)**: E token commits
  before B's staging lock; releases post-commit; exactly-once
  fenced release. Deferrals: `accounting_stale` (missing /
  >120 s / drift >1 MiB, fail-closed, lone path only),
  `storage_headroom`, `oversized_blocked` (with
  `supported_max_postings`). Persistent non-fit (5 attempts):
  boundary report + alternatives in `generation_status()`;
  parked generations don't FIFO-block fitting boards. Verified
  41/41 PG16, 33/33 PG17 spot; competing workers reserve exactly
  once; eventual progress proven (corpus drain admits deferred
  board). **Cadence requirement:** E reconciles 300 s vs the
  120 s lone staleness bound — integration aligns cadence
  without relaxing freshness; until then lone admission fails
  closed between reconciliations.
- E-R08 closes on integration + E-R10 (E-side). Partitioned
  staging tranches: future candidate, not authorized.

---

## 4. Permanent PERF register

PERF-2026-12-07-01…05 were CLOSED 2026-12-08 at code/CI level
(hosted explicitly not verified) — outside this track's scope,
recorded for completeness.

| ID | Defect | Status | Closure condition |
|---|---|---|---|
| PERF-2026-12-07-06 | Process-local limiter state lets concurrent workers exceed upstream quotas (distributed rate-limiter activation blocker) | **OPEN** — Gate 2B bounds pass locally (WAL, spacing, storage disposition, Decision 5, E deadlock re-verification) | Integrated Step 6 verification + hosted re-measurement (activation phase) |
| PERF-2026-12-07-07 | Mandatory persistence can exceed the task deadline on large boards | **OPEN** — staged persistence verified locally (B19/B20/B25); reserve approved; B28 full-invocation wall max 4.11 s local; oversized-pool blocking implemented (B36); partitioned prototype exact but reserve-insufficient (B36/B42) | Integrated verification + hosted re-measurement; partitioned reserve re-derivation approved + oversized-pool relief verified |
| PERF-2026-12-07-08 | Deferred-enrichment convergence / starvation | **OPEN** — code/CI closure supported locally (design + 11/11 conformance) | Integrated Step 6 conformance + hosted verification |
| PERF-2026-12-08-01 | Dedup bottleneck: whole-board ORM materialization + 4× tokenization per candidate (candidate SQL 7.6 ms) | Root cause **VERIFIED** (B12); fixed by V3fix (B15), 13–40×, recall 1.0 | Integrated verification (Step 6) |
| PERF-2026-12-08-02 | Deferred `cluster_has_canonical` trigger aborts whole ingest commit on mid-transaction canonical flips (stale `NEW.canonical_job_id`) | **FIXED locally**: 0028 (B15) + union completeness (B24) + concurrent-flip lock/re-expand fix (B29); D harness PASS PG16+PG17 | D's integrated Step 6 re-run (G6) |
| PERF-2026-12-08-03 | Cross-cluster steal without union → UniqueViolation + orphaned cluster (silent corruption) | **FIXED locally**: atomic union (B15, B24 component form) + per-company advisory lock against concurrent splits (B29); harness 03b PASS; organic case = threshold-scope disposition (0.75/0.80 < 0.85, contract behaviour) | D's integrated Step 6 re-run with corrected harness expectation (G7) |
| PERF-2026-12-08-04 | Greenhouse path never invoked dedup (`persist_greenhouse_posts` left `cluster_id` NULL; reverse path excluded the Greenhouse job) | **FIXED locally**: shared `_assign_dedup` invocation (B19); harness PASS both directions; closure equivalence verified locally (B65, PERF-2026-12-10-04) | D's integrated Step 6 re-run (G8) |
| PERF-2026-12-10-01 | Crash after dispatch leaks `rate_domain.inflight` slot permanently (source blocked at max_concurrency=1) | **FIXED locally (B65)**: DISPATCH_TTL_S=120 expiry in prune + cap-blocked revalidation; regression test PG16+PG17 | Integrated verification |
| PERF-2026-12-10-02 | Revalidation could dispatch before `dispatch_at` under app/DB clock skew | **FIXED locally (B65)**: DB-authoritative early check + DB-derived retry sleep | Integrated verification |
| PERF-2026-12-10-03 | 429 cooldown landing inside strict-spacing margin hold did not stop the send | **FIXED locally (B65)**: post-hold cooldown recheck + dispatch abort/re-reserve; sub-ms residual race (M28) | Integrated verification |
| PERF-2026-12-10-04 | Greenhouse closure path lacked C-4 mass-closure guard (closed 25/30 where generic defers) | **FIXED locally (B65)**: identical guard semantics; equivalence tests both directions | D's integrated Step 6 re-run (G8) |
| PERF-2026-12-10-05 | Enrichment aged tier ordered by lifetime admissions → unbounded wait under churn | **FIXED locally (B65)**: aged tier FIFO by created_at; fresh tier RR unchanged | Integrated verification |
| PERF-2026-12-10-06 | Storage-coord suite passed only when a sibling suite seeded E tables first (missing `e_s1_tables` fixture) | **FIXED locally (B64)**: fixture pinned via pytestmark; standalone PG17 8/8 | Integrated verification |
| PERF-2026-12-10-07 | Multi-board growth deadlock: oldest-growth backstop required an E token Phase B never reserved for aggregate growth | **FIXED locally (B64)**: Phase B reserves for admitted+growth+aggregate breach; Phase C re-verifies oldest; regression FAIL→PASS | Integrated verification; Gate 5 successor note |
| PERF-2026-12-10-08 | Lone reservation expiring (300 s TTL) mid-staging wedged board in `accounting_stale` forever | **FIXED locally (B64)**: revalidate only live rows, else fresh reserve; regression FAIL→PASS | Integrated verification; hosted TTL vs staging duration |
| PERF-2026-12-10-09 | Vendored E snapshot resident = whole DB size double-counted staged bytes on growth revalidation (lone 100k wedged at 98,000, DB 188 MiB) | **FIXED locally (B64)**: resident excludes staging relations per E S-1; regression FAIL→PASS | E confirmation in canonical retention.py; integrated verification |
| PERF-2026-12-10-10 | `test_perf_deadline` teardown predated staged generations + cross-source clusters (harness) | **FIXED locally (B69)**: `_cleanup_source` CTE cleanup; suite 8/8 PG16+PG17 | Integrated verification |
| PERF-2026-12-10-11 | Staged segment persist never revalidated task-queue claim (claim steal committed jobs) | **FIXED locally (B69)**: `_lock_generation` fences on token mismatch; regression PASS | Integrated verification |
| PERF-2026-12-10-12 | Staged crash outcome PARTIAL for zero-page/zero-found errors | **FIXED locally (B69)**: FAILURE parity with non-staged path; regression PASS | Integrated verification |
| PERF-2026-12-10-13 | Admission timeouts set SUSET `deadlock_timeout` GUC — admission crashed for non-superuser roles (vendored E module) | **FIXED locally (B72)**: SET removed; 40P01 classified as admission timeout; storage suites 45/45 PG16 | E mirrors in canonical `retention.py`; integrated verification |
| PERF-2026-12-10-14 | Restart-spacing regression elapsed 0.10 s vs ≥0.8 s (Workstream F) — investigated as potential pacing violation | **Harness defect, FIXED (B76)**: instrumented reproduction proved slot gap 1.000 s + persisted bucket + no early dispatch in every run; elapsed metric subtracted first-dispatch latency. Slot-anchored assertions replace it (strictly stronger); ratelimit 20/20 PG16+PG17 | Controlled-load integration re-verification; hosted spacing re-measurement |
| PERF-2026-12-10-15 | Persisted Retry-After silently truncated at the 86,400 s sanity cap — shared domains could resume before a valid upstream restriction expired | **FIXED locally (B77)**: valid values beyond the threshold persist in full as fail-closed quarantine (`quarantine_reason`, >30 d review flag, migration 0036); malformed values bounded, never quarantine; cross-worker + restart + expiry verified 9/9 PG16+PG17 | Integrated cross-worker re-verification (Step 6); hosted re-measurement |
| C-3 amendment (B35) | Pairwise connected-components semantics let unknown-attribute bridges merge components with known hard-attribute conflicts (530 false-merge pairs on synthetic corpus) | **Policy amended + implemented locally** (component-level conflict-freedom, 0.85 retained); synthetic-corpus trade-off: false merges 530→53, false splits 0→35, recall 1.000→0.735 — **synthetic evidence, not production-quality proof**; convergence across histories verified (B54) | Integrated Step 6 conflict-freedom cases (G6/G7) + production matching-quality measurement on real boards; untouched-cluster reconciliation per B54 plan (no hosted backfill authorized) |

D reproduced PERF-02/-03/-04 on clean candidate `25aed6d` @0026
(PG16.16); harness:
`integration/evidence/step6-2026-12-09/coverage-perf-operator/`
(`perf_repro.py`, `perf_results.json`). B-side re-runs:
`step6-perf-rerun/` (B23 results, B24 addendum). D retains the
original harness evidence; the corrected threshold-scope
expectation is documented separately (D accepted 2026-12-09:
steal scenario will use ≥0.85 pairs; threshold unchanged).

---

## 5. Test inventory and original failure dispositions

### 5.1 Track B test files (counts at B52 HEAD `cae4071`, `grep -c 'def test_'`)

| File | Tests | Covers |
|---|---|---|
| `tests/db/test_ratelimit_db.py` | 20 | limiter admission, pacing, fencing, fairness, spacing, cooldowns, RLS/role denial |
| `tests/db/test_ratelimit_walopt_db.py` | 10 | C1–C8+C10 WAL optimizations, Retry-After full-persist |
| `tests/db/test_rate_limiter_db.py` | 4 | (earlier limiter DB cases) |
| `tests/db/test_enrichment_db.py` | 11 | Gate 4 conformance §9.1–§9.11 |
| `tests/db/test_staged_db.py` | 8 | generations, checkpoints, fencing, termination, closure proof, superseded-generation cleanup regression (B30) |
| `tests/db/test_staging_bound_db.py` | 8 | B37 envelope: charges, drains, FIFO fairness, dormant expiry, lone admission |
| `tests/db/test_storage_aware_db.py` | 15 | B48/B49 E S-1: usable-cap boundary, headroom/oversized split, stale/drift fail-closed, lock-order audit, competing workers, growth revalidation, boundary reports |
| `tests/db/test_dedup_opa_db.py` | 14 | OP-A integrity, V3fix equivalence, B24 component unions (3 regression tests) |
| `tests/db/test_dedup_adversarial_db.py` | 17 | B29 adversarial: bridge determinism, hard negatives, skew, concurrent unions (landed `e81d6e2`) |
| `tests/db/test_dedup_conflict_free_db.py` | 5 | B35 C-3: 120-permutation determinism, pre-amendment split, enrichment flip split, concurrent unions, cross-source recall |
| `tests/db/test_partitioned_dedup_db.py` | 5 | B36: partitioned == production exactness, NULL-prefix, liveness arithmetic, oversized progress, blocking |
| `tests/test_dedup_partition.py` | 7 | B35 offline partition: bridge non-merge, order independence, remote waiver, multi-bridge chain |
| `tests/db/test_ingestion_generic.py` | 13 | generic persist path (touched by staged refactor) |
| `tests/db/test_greenhouse_ingestion.py` | 14 | Greenhouse persist incl. PERF-04 regression |
| `tests/connectors/test_ratelimit.py` (+ offline math/unit) | 19 (grep across ratelimit test files) | M24 mathematics, domain derivation |

Suite results by milestone (local disposable; load conditions in
evidence): Gate 2 — limiter DB 15/15 PG16+PG17, fresh-PG17 full
DB suite 262/262; B11 — full DB 277/277 PG16, offline 1,415;
B14 — DB 287/287 PG16, limiter/WAL-opt/enrichment 40/40 PG17,
offline 1,415; B15 — DB PG16 286/288 (see §5.2), PG17 affected
35/35, offline 1,414 + 1 pre-existing failure; B20 — staged 7/7
PG16, 6/6 PG17, combined staged+ingestion+greenhouse 38/38;
B24 — dedup-OPA 14/14 PG16+PG17, combined 63/63 PG16; B29 —
adversarial+OP-A 31/31 PG16, adversarial 17/17 PG17, ingestion/
greenhouse/staged/enrichment regression 50/50 PG16; B30 —
staged 8/8, combined 64/64 PG16; B33 — 46/46 PG16
(staged+ingestion+dedup-OPA+enrichment) + 35/35
(adversarial+greenhouse), PG17 spot 35/35; B35 — offline 7/7,
conflict-free 5/5 PG16 + PG17 spot 7/7, adversarial+OPA 31/31,
staged/enrichment/greenhouse/ingestion 50/50; B42 merge —
combined 39 passed + regressions 50/50 PG16, PG17 spot 22/22;
B44 merge — chain 0030→0031→0032 up/down/re-up PASS PG16+PG17,
combined 68 passed / 4 failed contended (§5.2), PG17 spot 21/21;
B48 — storage-aware 20/20 PG16+PG17, combined 36/36 PG16;
B49 — storage-aware 25/25, combined 41/41 PG16, PG17 spot 33/33,
ingestion+greenhouse+enrichment 42/42 PG16. Ruff +
mypy strict clean on B-owned modules (2 pre-existing
greenhouse union-attr mypy errors on base; 1 pre-existing S311
on the seeded B15 fixture RNG).

Evidence roots: `docs/track-b-evidence-2026-12-08/` (gate2,
gate2b-spacing, gate2b-wal, gate2b-wal-opt, gate3-profiling,
gate3-opa, gate3-phased, gate4, gate1b-quota-research,
step6-perf-rerun) and
`integration/evidence/distributed-limiter-2026-12-08/` (gate0,
gate1a, gate1b, gate3). Key report SHA-256s: gate2 REPORT
`07424448…`; gate2b-wal `bdc4989b…`; gate2b-wal-opt
`ea1c3b03…`; gate3-profiling `e785e3c1…`; gate3-opa
`69f320ca…`; gate3-phased `00bd82d9…`; gate4 CONTRACT_V1
`83cd2486…`, REPORT `306e509d…`; quota research `6bc10e82…`;
spacing `7ebc1ecf…` (fix addendum `c80b5845…`).

### 5.2 Original failure dispositions (preserved, not hidden)

| Failure | Disposition |
|---|---|
| Gate 3 quiet attempt 1: `AssertionError` at `tests/benchmarks/figma_persistence.py:273` | Harness/database-state defect suspected; not a product verdict; root cause not verified; superseded by attempt 2 (§39.1) |
| Gate 3 quiet attempt 2: stopped paginated-10000 segment 14/20 | **Partial** (segments 15–20 completed in B3); VM load ~14–16 during "quiet" runs — timings load-contended, labelled |
| Gate 2 full tests/db on reused local DB: 252 passed / 10 failed | Same failure classes reproduced on unmodified baseline (local DB-reuse artifacts); fresh PG17 database: 262/262 pass |
| Proxy-env artifact: bracketed `no_proxy` entries break httpx URL parsing | Environment-only; isolated and reproduced; matches Track E env-artifact class. **Tests must unset proxy vars incl. `no_proxy`/`NO_PROXY`** (§9) |
| Strict-spacing pre-fix: 10/132 receive gaps <1.0 s (worst 0.9336 s) | Real FAIL, fixed B6 (margin + post-send anchoring); margin alone insufficient under load (0.7889 s) — combined fix verified |
| Fairness timing flake (B8, B16 concurrent full-suite, B15) | Load-timing class: passes isolated / under controlled load (loadavg 1.99–4.22, B20 re-runs PASS); originals preserved; **suite re-verification at integration gate** |
| Greenhouse scale wall-clock: 66.6 s vs 60 s bound (B15, DB 286/288) | Load-timing; re-run PASS under controlled load (B20) |
| B16 concurrent full-suite: 3 environment errors | Environment class under parallel-agent load; suite re-verification at integration gate |
| WAL contended runs: readmits 0.67–0.97 @10 rps, lifecycle to 8,647 B; 50 rps lifecycle 6.6–6.9 KB | **Visible, not hidden**: readmit bound is scoped to ≤5 rps as approved; 10-rps bound conditioned on admission p95 ≤250 ms; contended evidence in `gate2b-wal-opt/` (lifecycle_contended JSON) |
| B20 base reserve: worst segment 17.23 s > 15 s budget (duplicate-dense) | Real model invalidation → pairs term re-derived (B20), re-validated B25; coefficient approved 2026-12-09 |
| B25 environment incidents: /tmp tmpfs fill; VM restart mid-run | Recorded in addendum; clusters relocated; partial state discarded, not measured |
| PERF-03 organic harness fail | Threshold-scope: pairs 0.75/0.80 < 0.85 contract threshold; D corrects harness expectation, original evidence retained |
| B28 finalize memory 74.5 MB vs strict 64 MB @10,000 | Real exceedance (matched baseline 67 MB); **fixed B33** (column-light closure inputs → 33.2 MB); original measurement preserved in `ADDENDUM_MEMORY_TIMING.md` |
| B29 skew dedup phase up to 5.99× reserve (contended) | Real defects (per-job scoring, full-token probing, per-member flush); fixed exactness-preserving; post-fix 0.27–0.90, chain/variants margin thin — full-segment re-validation at integration |
| B29 concurrent canonical-flip abort + cross-source split | Two defects reproduced deterministically; fixed (lock/re-expand; per-company advisory lock); exotic double-bridge via direct `_assign_dedup` callers holding job locks outside the three persist paths: PG deadlock detection aborts one txn, correctness preserved (documented) |
| B30 superseded generations kept staged rows forever | Real unbounded-orphan defect; fixed transactionally in `create_generation`; regression test added |
| B30 liveness bound first reported as ~19,318 | Arithmetic corrected: **N ≈ 18,298** (1.25 × (1 + 0.00047N) = 12); reconciliation vs `choose_segment_size` in B36 |
| B28/B30/B33 VM restarts + /tmp tmpfs fills mid-run | Recorded in addenda; partial state discarded or preserved as labelled fail-closed evidence, never measured as pass |
| B35 skew timing under contention: chain/variants ratios 0.94–1.97 (loadavg 3.1–7.8) | Contention class: 0.134–0.497 at loadavg 1.72; contended runs are not acceptance evidence; uncontended integrated run is the closure check |
| B36 partitioned reserve exceedances: ratios to 1.47×, one degenerate segment 22.8 s > 15 s budget | Real insufficiency of N_eff pricing (closure expansion beyond the admission window) + contention; adoption blocked on the partitioned reserve re-derivation; prototype stays flag-OFF |
| B42/B44 load-timing flakes: partitioned 25k COMMIT TimeoutError; adversarial ratios 1.52–1.63 | Reproduced identically on pre-merge trees (B36 `ac5e33b`, B42 `1d9359f`) under sibling load 4–9 — environmental, not merge-caused; functional assertions pass; timing re-verification at integration gate under controlled load |
| B43 E-R08: lone-board 400 MiB bypass at E-cap corpus (60k ~415.9 MiB, 100k ~445 MiB) | Real accounting bypass (staging admission never consulted resident corpus); closed on the staging side by B48/B49 storage-aware admission; original measurement preserved in `ADDENDUM_ER08.md` |
| ERR-D-2026-183 (D-owned): contention wall-clock flakes (greenhouse ×2, bamboohr ×1) | D register disposition NOT_REPRODUCIBLE locally (host variance, not regression); **open until integrated CI disposition** — the integrated run dispositions it together with B's contended timing findings |

---

## 6. Integrated Step 6 acceptance requirements

Step 6 is Track D's central integration (separately gated; B
supplies the candidate + contracts). B-side acceptance items:

1. **D PERF harness on the integrated candidate:** gates G6
   (PERF-02), G7 (PERF-03 mechanism via 03b + corrected organic
   case), G8 (PERF-04) close only when `perf_repro.py` passes
   on the integrated candidate — B-candidate passes (B23/B24)
   are necessary, not sufficient.
2. **Greenhouse closure equivalence:** dedup invocation is
   equivalent (B19); Greenhouse closure semantics verified
   against the generic path at Step 6. No connector ingestion
   path declared equivalent until verified.
3. **B8 G1–G5 + §2.6 conformance matrix** re-verified by D
   against the Gate 5 versioned contract
   ([GATE5_CONTRACTS_V3.md](GATE5_CONTRACTS_V3.md) §7, B56/B70),
   including the live-gzip case (D measured a `_send_bounded`
   double-decode defect D-side; matrix cell M4). Any matrix
   failure is a stop condition.
4. **Enrichment conformance** §9.1–§9.11 in the integrated
   suite (B-side 11/11 is local).
5. **Cumulative test collection re-measured once** on the
   integrated candidate (B 288-era + B35–B49 suites + D growth);
   S1 guard updated by the operator patch to the measured
   cumulative number. Never sum per-track counts.
6. **Full integrated migration chain:** E 0025 → B
   0026→…→0036 (0036 provisional) on the integrated lineage,
   up/down/re-up PG16+PG17 (closes the 0029-on-0027 fixture
   caveat; final numbers at central allocation).
7. **Full controlled-load regression on PG16 and PG17:**
   fairness flake + 3 environment errors (B16), the four
   retained Workstream F timing failures, and the full DB suite
   under controlled load; timing results recorded with load.
   The suite is not declared unconditionally green until this
   passes (Uzair Decision 2).
8. **Cross-system deadlock test** (E Phase 4, merged lock
   order) on the integrated candidate — B14 PASS (10/10
   PG16+PG17, counters 0) must be re-proven integrated.
9. **Base-divergence disposition:** 291 pin-lineage files +
   remote-only LICENSE (§1.2); B4-G2 main-parented ancestry
   reconciled against the pin (contents exact, no blind merge).
10. **Merge order:** A → B1 → E#1-rebased (coordinator-owned);
    checkpoint divergence reconciled into one checkpoint;
    shared-file ownership + migration landing order verified
    before every push; raw-byte equality + post-push blob
    verification (100% via `verify_tree.py`).
11. **Reserve integration checks:** skewed title distributions,
    oversized duplicate groups, cross-source pools, expensive
    component unions (pairs is an estimate, not a bound);
    full-segment re-validation of B29's thin chain/variants
    margins (0.87–0.90 dedup phase alone).
12. **C-3 conflict-freedom (B35, implemented):** component-level
    conflict-free formation re-verified integrated (order
    independence, unknown bridges, hard negatives, cluster
    reconciliation/splitting, canonical ownership, concurrent
    unions, recall, false merges/splits, enrichment-driven
    changes, convergence across pre-existing cluster histories)
    before Step 6 G6/G7 closure; reconciliation plan for
    untouched pre-amendment clusters decided (no hosted
    backfill).
13. **Oversized-pool relief (B36/B53):** blocking behaviour is
    implemented and locally verified; B53 is approved as
    preserved experimental research only (adoption NOT approved,
    flag OFF for beta). Any future adoption requires:
    wall-clock-based reserve validation; fail-closed handling of
    unstable or truncated frontier estimates; deadline and
    memory enforcement during expansion, not merely after
    fetching; explicit bounds on component-signature memory;
    exactness and interruption-safety verification; Track E
    storage accounting (~100 B/job planning bound + backfill);
    integrated and hosted verification. Until then explicit
    blocking records, bounded retries, coverage limitation
    exposed; no universal liveness claimed.
14. **Storage admission (B37/B49):** all admission/growth paths
    consume E's reservation contract integrated; cadence
    alignment (300 s reconcile vs 120 s freshness) implemented
    without relaxing freshness; blocked-generation reclamation
    policy finalized with E; E-R10 completion closes E-R08.
15. **D-5 operator action** (D-owned, noted): `GRANT SELECT
    (tenant_status) ON source TO search_reader` rides the D-5
    patch before S1 dispatch.
16. **B35 timing verification** under controlled load (§2C.3;
    matrix BLOCKED row) — distinct from item 12's semantic
    re-verification.
17. **Route-aware limiter conformance** on the integrated
    candidate (B57 encodings; §1 route-aware domains).
18. **Actual transport spacing:** strict-spacing re-measurement
    incl. restart behaviour (B76 slot-anchored assertions;
    PERF-2026-12-10-14); no spacing or quota assertion weakened.
19. **Retry-After quarantine re-verification:** cross-worker
    block, restart persistence, expiry release and
    no-shortening on the integrated candidate (B77,
    PERF-2026-12-10-15) before integrated acceptance.
20. **Track E canonical retention replacements:** vendored
    `storage_admission.py` replaced by E's `retention.py` with
    semantics parity re-proven (D-E-37 resident, D-E-38 SUSET).
21. **Track C adaptive sizing verification:** DEP-C-32 segment
    re-proof against V3.2 §2A on the integrated candidate.
22. **B61 reconciliation sweep sizing within the actual task
    deadline:** per-company batch sizing (500-cluster batches
    exceed 15 s uncontended); one-off sweep + backstop scheduled
    with WAL/storage priced; no hosted sweep without approval.
23. **Final role privileges and SEC-18 timeout verification**
    on the integrated candidate (non-superuser roles; 14.5 s
    local basis; hosted rollback re-measurement in §7).
24. **Hosted measurement requirements** (§7) retained in full.

---

## 7. Hosted verification requirements (all NOT measured)

Nothing below may be inferred from local results. Each item
requires the activation-phase hosted re-measurement (separately
gated; hosted mutations/migrations 0022–0024, extraction
activation, publication approvals, SSL, Vercel changes all need
their own approvals):

- Limiter: admission p95 under the hosted pooler (NullPool,
  pre-ping ON, read retries 0 — production defaults unchanged);
  transport spacing with hosted network jitter; WAL per
  lifecycle/attempt/rejection at hosted rates + hosted disk
  aggregate; `rate_domain` storage + bloat at real tenant
  cardinality; fairness under hosted concurrency.
- Persistence: reserve coefficients (0.0045, 0.00047, 0.005,
  0.0000006, 0.001·pairs) re-measured hosted; full invocation
  wall time incl. cold start; segment memory / process RSS on
  the hosted runtime (maxDuration 30 s; task budget 15 s);
  staging transient peaks vs the 400 MiB budget with real data.
- Dedup: component-union cost on real cross-source pools;
  canonical determinism on real boards.
- Enrichment: measured f on real change rates (planning 0.20
  assumed); convergence under hosted pacing (0.5 rps modelled,
  5 rps scaled in prototype).
- Storage admission: drain window / dormant TTL vs hosted
  autovacuum; S-1 staleness/drift bounds under hosted
  reconciliation; prefix-index (~100 B/job) cost if partitioned
  adoption proceeds.
- End-to-end: hosted p95 for website refresh + DB visibility
  (seconds-scale objectives retained; upstream detection
  latency is tier-bound — Gate 1B model, estimated).

---

## 8. Remaining security, storage and cross-track dependencies

| ID | Item | Status / owner |
|---|---|---|
| SEC-18 | Statement timeout for persistence path | **OPEN (local basis accepted by F).** B28 local derivation: abort/rollback by ≈14.65 s of the 15 s budget (0.5 s headroom → **14.5 s timeout**, provisional local input only; use actual remaining deadline, not a fresh per-statement timeout). Rollback measured: write-txn 0.6–1.7 ms, finalize-failure 0.337 s. Hosted rollback re-measurement required before final |
| SEC-11 | Limiter security disposition | Gate 2B local acceptance supported (notified to F); hosted activation blockers SEC-08/36 remain F-owned |
| DEP-C-32 | Reserve contract for Track C | **Locally supported** (approved reserve + 12 s ceiling; complete `choose_segment_size` contract published in Gate 5 v1 §2, B56; C accepted adaptive sizing, fixed-500 recorded as not an approved mode §39.48); integrated/hosted verification outstanding |
| DEP-C-33 | Enrichment f for Track C | Delivered: planning f = 0.20 (§3.4) |
| DEP-E-S5 | Limiter storage reservation | Accepted: 9.28 MiB provisional @10k; E reconciles integrated; staging **physical** peak 6.898 MiB @10k (full-run transient ≈10.2 MiB; 27.21 MiB rapid-cycle visible) consumed by E G5 without double-counting; index high-water maintenance = E ops item |
| C-3 amendment | Component-level conflict-freedom | **Implemented + accepted locally (B35; Uzair 2026-12-09).** 0.85 + remote exceptions retained; recall trade-off recorded (530→53 / 0→35 / 0.735 synthetic); untouched-cluster reconciliation plan at integration |
| E-R08 | Lone-board 400 MiB bypass | **B-side closed (B48/B49, Option (a) approved); closes on integration + E-R10.** 340 usable / 400 hard; cadence alignment (300 s vs 120 s) is an integration requirement, freshness not relaxed |
| Partitioned reserve | Oversized-pool relief formula | **Re-derivation approved 2026-12-09, in flight.** Returns proposed formula + measured envelope (25k–100k) for approval; flag OFF; limits unchanged |
| DEP-D-2026-12-08-01 | Tenant-host URL policy | D-owned fix verified D-side; lands at integration |
| U-03 | Vendor quota clarification (71 platforms drafted) | **Gated** — no messages sent; sending needs Uzair approval. 0.5 rps default stands until evidence + publication approval |
| JazzHR split | Route-aware domain split (API host 4.0 vs feed daily-poll domain) | B encodes at Step 6 contract refresh; input = D3 feed declaration from D |
| Taleo flip | POST-path flip candidate | B reviews limiter surface when D's evidence pack arrives (Gem/JOIN pattern) |
| Recruitee token | 2027-02-10 token deadline | D-owned; recorded B7 |
| S1 guard | Collection guard 247 → cumulative | Operator-owned patch at integration (§2) |
| Storage thresholds | 400 MiB, T-S1 320, T-S2 360, tombstone 24/40, U-6 A | Unchanged; E-owned |

Cross-track notifications sent 2026-12-09: C/D/E/F + coordinator
(Phase D approval, PERF-04 registration, reserve approval,
DEP-C-32 locally supported, SEC-18 derivation requirement).

---

## 9. Continuation and reproduction instructions

### 9.1 Worktrees and branches

- Main Track B worktree: `~/workspace/jobindex-q22/worktrees/track-b-limiter-01`
  (branch `ji-2026-12-08-01-limiter`, HEAD `cae4071` B52 at this
  update). Workstream worktrees: `track-b-phase-d`, `track-b-wal-opt`,
  `track-b-dedup-opa`, `track-b-conflict` (B35), `track-b-partition`
  (B36), `track-b-staging-bound` (B37/B43) — all merged into the
  main branch; `track-b-gate5` (`ji-2026-12-08-01-gate5`, B56,
  this update). Remote: `track-b/gate2-limiter-2026-12-08` @
  `3bb9c3a7dc182c969b608080d7200c1dfe8cac64` (B1–B50 verified).
- Evidence: `docs/track-b-evidence-2026-12-08/` in the worktree;
  earlier gates under
  `~/workspace/jobindex-q22/integration/evidence/distributed-limiter-2026-12-08/`.
- Checkpoint: `IMPLEMENTATION_CHECKPOINT.md` §39 in the worktree
  (append-only; §39.1–§39.53 landed on the main branch, §39.57 =
  Gate 5 publication B56; note some sections appear out of
  numeric order — append order from concurrent workstreams,
  content complete; §39.54–§39.56 belong to parallel B53–B55
  workstreams).
- Pre-existing working-tree modification to leave alone:
  `docs/track-b-evidence-2026-12-08/gate1b-quota-research/quota_research.csv`
  (CRLF).

### 9.2 Environment (disposable only — never hosted)

- Python: `~/workspace/jobindex-q22/venv/bin/python`,
  `PYTHONPATH=src`.
- PostgreSQL binaries: PG16 `~/workspace/pg16root/usr/lib/postgresql/16/bin`,
  PG17 `~/workspace/pg17root/usr/lib/postgresql/17/bin`
  (re-extracted from PGDG debs after a VM replacement removed
  system PG). Run clusters as the `postgres` user (shell is
  root); create roles via asyncpg (extracted psql lacks libpq
  symbols). Ports used: PG16 55470, PG17 55471 (Phase D era);
  B36 55477, B37 55478, B42 55479/55481, B43 55480, B48
  55483/55484, B49 55485; earlier gates 55441/55442, Gate 1A
  55450/55451. Pick a free port per run and record it with the
  evidence.
- DSNs: `postgresql+asyncpg://jobindex@127.0.0.1:<port>/jobindex_test_disposable`
  (database name **must** contain `disposable`); search DSN uses
  `search_reader`. Local disposable credentials live only in
  `~/workspace/jobindex-q22/env.local` (mode 600) — never print
  values.
- **Unset proxy variables including `no_proxy`/`NO_PROXY`**
  before running tests (bracketed `[::1]` entries break httpx
  URL parsing — §5.2).
- Alembic: **explicit revisions only** (`alembic upgrade
  0033_lone_reservation_token`); never bare `alembic upgrade
  head`. Chain: 0026 → 0027 → 0028 → 0029 → 0030 → 0031 → 0032
  → 0033 (all provisional; §2).
- After use: stop clusters, drop disposable DBs, verify 0 test
  DBs remain. Record machine load beside every timing result;
  timing failures under contention are partial until re-run
  quiet.

### 9.3 Key commands

```bash
# DB test suites (disposable PG16 on 55470; unset proxies first)
cd ~/workspace/jobindex-q22/worktrees/track-b-limiter-01
PYTHONPATH=src ~/workspace/jobindex-q22/venv/bin/python -m pytest \
  tests/db/test_ratelimit_db.py tests/db/test_ratelimit_walopt_db.py \
  tests/db/test_enrichment_db.py tests/db/test_staged_db.py \
  tests/db/test_staging_bound_db.py tests/db/test_storage_aware_db.py \
  tests/db/test_dedup_opa_db.py tests/db/test_dedup_adversarial_db.py \
  tests/db/test_dedup_conflict_free_db.py tests/db/test_partitioned_dedup_db.py \
  tests/test_dedup_partition.py -q

# D Step 6 PERF harness (port-adapt in a /tmp copy only; logic untouched)
python3 /tmp/perf_repro.py   # from integration/evidence/step6-2026-12-09/coverage-perf-operator/

# Phase D benchmarks (independent subprocess per segment)
python3 docs/track-b-evidence-2026-12-08/gate3-phased/phased_bench2.py

# WAL optimization bench
python3 docs/track-b-evidence-2026-12-08/gate2b-wal-opt/wal_opt_bench.py

# B36 partitioned bench + liveness grid; B37 bound bench; B43 E-R08 bench
python3 docs/track-b-evidence-2026-12-08/gate3-phased/partitioned_bench_b36.py
python3 docs/track-b-evidence-2026-12-08/gate3-phased/staging_bound_bench.py
python3 docs/track-b-evidence-2026-12-08/gate3-phased/er08_bench.py

# B35 recall corpus
python3 docs/track-b-evidence-2026-12-08/gate3-opa/conflict_recall.py

# Spacing harness
python3 docs/track-b-evidence-2026-12-08/gate2b-spacing/spacing_harness.py

# Gate 1A (self-contained; clusters 55450/55451)
bash ~/workspace/jobindex-q22/integration/evidence/distributed-limiter-2026-12-08/gate1a/run_gate1a.sh

# Blob verification (bulk; immutable SHAs only — never moving HEADs)
python3 ~/workspace/jobindex-q22/github-evidence-cache/verify_tree.py \
  --ref <sha> --manifest <manifest-file>
```

GitHub rules (JI-PROMPT-2026-12-09-01): reads only via
`call-read-tool`; writes one push-files call per consolidated
verified batch; check
`github-evidence-cache/PENDING_APPROVAL_REGISTER.md` +
`permissions.list_pending` before issuing; 100% blob
verification per push; never force-push or modify `main`.

### 9.4 Continuation order

1. B28–B50 preserved and remotely verified (§1.2; latest
   `3bb9c3a7`). Preserve B51/B52 + B56 (Gate 5 contracts + this
   handoff) as the next consolidated batch (one push-files card,
   `verify_tree.py` 100%).
2. Partitioned reserve re-derivation (approved, in flight):
   proposed formula + measured envelope return for approval;
   adoption only on approval + §3.3 prerequisites. Flag OFF.
3. Step 6 integrated verification (§6) via coordinator,
   including the §2.6 matrix (Gate 5 §7), cadence alignment,
   blocked-generation reclamation policy, and the
   untouched-cluster reconciliation plan.
4. Hosted re-measurement (§7) under activation approvals.
5. PERF closures per §4 conditions. Do not restart completed
   investigations; reopen only on new evidence of a specific
   defect.

---

## 10. Verification results (landed) and in-flight work

All Decision-3 workstreams and the 2026-12-09 final-decision
workstreams (B35–B49) have landed; acceptance criteria were not
relaxed. Full evidence: checkpoint §39.30–§39.53; addenda in
`gate3-phased/` and `gate3-opa/`; contracts in
[GATE5_CONTRACTS_V2.md](GATE5_CONTRACTS_V2.md).

- **B28 — memory / timing / convergence (§39.30):** strict
  64 MB target initially **not met** at finalization @10,000
  (74.5 MB incremental, matched baseline 67 MB) → **B33 fix:
  33.2 MB, target met locally** (hosted re-measurement
  outstanding). Full invocation wall max 4.11 s local;
  subsequent operations 1.0–1.5 s vs 3.0 s allowance; SEC-18
  local basis 14.5 s (provisional; hosted rollback
  unmeasured). Convergence: duplicates-10,000 = 580
  invocations / 1,487 s / overhead 0.51.
- **B29 — adversarial dedup (§39.31):** bridge determinism
  **pass** (24/24 permutations identical partition +
  canonical); hard negatives **pass**; skew timing fixed
  (post-fix 0.27–0.90, thin margins on chain/variants); two
  concurrent-union defects reproduced and fixed (lock/re-expand;
  per-company advisory lock `dedup:<company>`). Unknown-attribute
  bridge characterization → C-3 conflict-freedom amendment.
- **B30 — staging physical storage (§39.32):** physical peak
  6.898 MiB @10,000 (2,951 jobs displaced); logical deletion
  ≠ physical reclamation (pre-vacuum 10.125 MiB; 27.21 MiB
  rapid-cycle visible; no universal 2× bound); abandoned-
  generation orphan defect **fixed**; liveness bound corrected
  to **N ≈ 18,298**.

- **B35 — C-3 component conflict-freedom (§39.36):** implemented
  + accepted locally; 120-permutation determinism, split
  reconciliation, concurrent unions conflict-free; recall
  530→53 / 0→35 / 0.735 (synthetic). Contended timing finding
  open (§5.2).
- **B36 — oversized-pool blocking + partitioned prototype
  (§39.37, merged B42):** implementation-exact liveness bounds
  (18,252 touched); structural blocking with backoff + retained
  accounting + closure protection verified; partitioned
  exactness 0 mismatches @25k/40k/degenerate; reserve
  exceedances to 1.47× (adoption gated, flag OFF).
- **B37 — global staging bound (§39.38, merged B44 as 0032):**
  ≤3 boards / ≤30 MiB charges; peak staged physical 28.297 MiB;
  FIFO + crash reclaim PASS.
- **B43 — E-R08 verification (§39.44):** 400 MiB bypass proven
  at E-cap corpus; storage boundary ~39,972 @362.4 MiB.
- **B48/B49 — storage-aware lone admission (§39.49–§39.50):**
  E S-1 contract consumed; 340 MiB usable cap; lock order 1→4;
  41/41 PG16, 33/33 PG17 spot. Cadence alignment = integration
  requirement.
- **B56 — Gate 5 contracts v1 + this handoff update (§39.57):**
  versioned contracts published; §2.6 matrix republished for D.

**Overnight completion (B53–B70, 2026-12-10):**

- **B53 — partitioned reserve (§39.54):** frontier-closure
  admission estimate; fitted `R_part = 1.25×(0.5 + 0.1651S +
  0.002378F + 0.1834T + 0.03387P_est)` (CPU 130/131, in-envelope
  123/123); `node_cap` revalidation blocks oversized components
  before union writes; single-posting 5,001-node closure blocks
  explicitly — universal liveness NOT claimed. **Approved
  2026-12-10 as preserved experimental research only; permanent
  adoption NOT approved; flag OFF for beta** (prerequisites §6
  item 13).
- **B60 — poll-token semantics (§39.62):** poll caps govern
  initiations only (`0034_poll_anchor`); pre-B60 every-request
  deferral defect fixed; pollcap 5/5 PG16, 11/11 PG17 spot.
- **B61 — reconciliation sweep (§39.63):** bounded checkpointed
  sweep (`0035_reconcile_sweep`); WAL 24.4–38.2 KB/cluster;
  kill-resume + concurrency verified; batch sizing per-company
  required at integration; hosted sweep NOT authorized.
- **B63 — migration verification (§39.65):** full chain matrix
  PASS PG16+PG17 (fresh/upgrade/downgrade/re-upgrade/every
  predecessor); privileges PASS both role orders.
- **B64 — storage lifecycle (§39.66):** PERF-2026-12-10-06…09
  fixed (aggregate-growth token, expired-reservation re-reserve,
  resident-excludes-staging parity with E D-E-37).
- **B65 — correctness sweep (§39.67):** PERF-2026-12-10-01…05
  fixed (inflight expiry, DB-authoritative revalidation,
  post-hold cooldown recheck, Greenhouse C-4 parity, aged FIFO).
- **B67/B68 — unified candidate (§39.69):** all merges + 0034/
  0035 renumbering; chain 0024 → E-seed → 0035 PASS both
  engines; targeted suites PG16 33/33.
- **B70 — Gate 5 V3 + acceptance matrix (§39.71):** V3 pin;
  42-row matrix (25 PASS local / 11 PARTIAL / 3 BLOCKED /
  3 NOT MEASURED hosted).

**Remaining (explicit classifications; not results):**

- **B53 disposition:** approved as preserved experimental
  research only; permanent adoption NOT approved; flag OFF for
  beta. Classification: decided (Uzair Decision 1).
- **Full regression:** complete (B73): 1,854 collected; offline
  1,434/1,434; DB 418/420 PG16 + 418/420 PG17. Accepted as
  substantial local verification; suite NOT declared
  unconditionally green; all four timing failures retained for
  controlled-load integration verification (Decision 2).
  Restart-spacing failure resolved as harness basis defect
  (B76, PERF-2026-12-10-14). Classification: locally verified
  with retained timing failures.
- **Retry-After policy:** decided and implemented (B77,
  PERF-2026-12-10-15): fail-closed quarantine beyond 86,400 s;
  cross-worker verified 9/9 PG16+PG17. Classification: locally
  verified; integrated re-verification outstanding.
- **Stale remote migration deletions:** landed (`c981a814`,
  `2fbe7437`); remote tree is a runnable chain. Classification:
  complete.
- **B35 controlled-load timing:** ratios 1.52–1.63 contended;
  uncontended integrated run required (§2C.3). Classification:
  integrated verification.

## 11. Authorization boundaries (unchanged)

No hosted mutation, hosted migration (0022–0024 or B-chain),
extraction activation, publication approval, integration merge,
Vercel change, deployment, frontend implementation, or
modification of `main` is authorized by this handoff. Production
defaults remain NullPool / pre-ping ON / read retries 0;
deny-by-default; 400 MiB budget binding; exact search semantics;
filtering/ordering/pagination in PostgreSQL; incomplete
extraction closes nothing; mass-closure guard and claim fencing
preserved. Mandatory skills @ponytail, @karpathy-guidelines,
@supabase, @supabase_postgres_best_practices were read and
followed throughout Track B.
