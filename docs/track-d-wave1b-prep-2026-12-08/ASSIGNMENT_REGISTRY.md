# Track D Assignment Registry — JI-PROMPT-2026-12-08-07

Coordinator: Track D chat ee70065d-5742-40e9-a9ba-eabf4b0ca516.
Baseline: Wave 1a implemented + preserved (remote
`ji-2026-12-08-03-remaining67` @ `200bd4c6…`, 178/178 blobs; local HEAD
`5d1ddae` in `repo-ji03-connectors`, tree clean at dispatch).
Coverage: 26 implemented / 52 outstanding of fixed 78.
Mandatory skills invoked by coordinator: @ponytail, @karpathy-guidelines,
@supabase, @supabase_postgres_best_practices (read 2026-12-08; Supabase
changelog fetch required before any implementation — preparation phase
performs no implementation).
Evidence root: `integration/evidence/remaining67-wave1b-prep-2026-12-08/`.

| ID | Objective | Owner agent | Worktree | HEAD | Status | Dependencies | Evidence | Next action |
|---|---|---|---|---|---|---|---|---|
| D1 | Wave 1b execution prompt + approval packet (7 enterprise APIs) | research subagent | evidence d1-wave1b/ (read-only sources) | 5d1ddae | complete, coordinator-verified (289 lines, SHA `0380a724…`; ID -08 free — pass) | Uzair approval of named prompt gates implementation; U-D3 robots decision gates Zoho/UltiPro live labels | d1-wave1b/WAVE1B_APPROVAL_PACKET.md | packet to Uzair for approval (decisions U-D3/U-D8/U-D9 inside) |
| D2 | Remaining documented public APIs prep | research subagent | evidence d2-apis/ | 5d1ddae | complete, coordinator-verified (455 lines, SHA `9e8cf8cd…`; headline: zero pure documented APIs remain — pass) | discovery specs; D1 boundary (1b 7 excluded) | d2-apis/API_FAMILY_PREP.md | coordinator reconciliation with D3/D4/D5 seams; wave placement |
| D3 | XML/RSS/JSON feeds prep (Wave 2, 9) | research subagent | evidence d3-feeds/ | 5d1ddae | complete, coordinator-verified (525 lines, SHA `b431b1d1…`; template design pass, LV ceilings estimated) | shared feed template design; D5 seam (Niceboard/SmartJobBoard feed routes) | d3-feeds/FEED_FAMILY_PREP.md | Wave 2 prompt after 1b gate |
| D4 | HTML/JSON-LD ATS prep (Wave 3 subset, 15) | research subagent | evidence d4-html/ | 5d1ddae | complete, coordinator-verified (302 lines, SHA `f0ab082c…`; engine design partial; 6 FULL-conditional / 7 PARTIAL / 2 NOT) | shared sitemap+JSON-LD engine design; A22 bounds (D7) | d4-html/HTML_FAMILY_PREP.md | Wave 3 prompt after Wave 2 gate |
| D5 | Multi-instance job-board systems prep (9) | research subagent | evidence d5-boards/ | 5d1ddae | complete, coordinator-verified (682 lines, SHA `57017c7d…`; 6 FULL-conditional, Exenzo PARTIAL, Artha detail blocked, JobBoardHQ NOT closure-eligible) | D3 seam (stated: D3 feed routes, D5 sitemap FULL proof); DEP-D-2026-12-08-01 blocks ingestion for all 9 until template fix lands (D7) | d5-boards/BOARD_FAMILY_PREP.md | wave placement with D4 engine; decisions: Artha fetch arrangement, JobBoardHQ probe |
| D6 | Complex enterprise ATS deep prep + restricted/unverified fail-closed entries | research subagent | evidence d6-enterprise-restricted/ | 5d1ddae | complete, coordinator-verified (468 lines, SHA `d0a53906…`; facet designs pass as designs, execution not measured) | feeds D1; Gate 1B limiter domains; O2 probe gated on Uzair | d6-enterprise-restricted/ENTERPRISE_RESTRICTED_PREP.md | sequencing reconciled with D1 (Slice 1 CSOD+Workday); BLOCKED registry entries at wave gates |
| D7 | Shared security + integration verification prep | verification subagent | repo-ji03-connectors (read-only) + evidence d7-security-integration/ | 5d1ddae | complete, coordinator-verified (716 lines, SHA `95c39616…`; A21–A24 pass/A22 partial localized; DEP-D-01 root cause verified + fix designed) | B Gate 2B evidence (pending); B Gate 5 versioned contract; F review of A22 | d7-security-integration/SECURITY_INTEGRATION_PREP.md | findings to B (G1/G2, context-merge matrix = Step 6 hard gate), F (A22 pack), C (DEP-C-16 refresh); Step 6 checklist at integration gate |
| D8 | DOCUMENTED-route unblock probe packets (HiBob/Gem/JOIN/eJobSite), preparation only | research subagent | evidence d8-probes/ | 5d1ddae | complete, coordinator-verified (590 lines, SHA `c8d2620e…`; zero live requests) | live-probe authorization (pending Uzair decision) gates execution; WS-F POST-path review (D owns, B reviews limiter) | d8-probes/PROBE_PACKETS.md | packets to Uzair for decision; no execution without authorization |

## Standing boundaries

- Preparation/research only until wave/probe approvals land. No code, no
  live requests, no pushes in this phase.
- Exactly 78 platforms; statuses documented / live-verified / implemented /
  tested / hosted-verified remain distinct; no invented endpoints; no
  auth/anti-bot bypass; frozen 10-field extraction contract v1.
- Coordinator owns shared registry, URL policy, coverage docs, integration
  changes. Step 6 integration remains gated on central integration
  approval (A→B→E queue, operator patch, S1 dispatch).
- Verified preparation milestones preserved incrementally after coordinator
  review.

## Coordinator reconciliation (2026-12-08 ~16:15 IST)

All 8 assignments complete and coordinator-verified (hashes in rows).
Reconciled seams and rulings:

- **1b sequencing:** D1 (CSOD > Workday ranking, two-template slices) and D6
  (Workday → Oracle → Phenom → CSOD → Taleo) reconciled as D1's slices:
  Slice 1 CSOD + Workday (parallel templates), Slice 2 Oracle + Phenom,
  Slice 3 Taleo; Zoho/UltiPro DOCUMENTED until U-D3. Honest ceiling both
  agree: 5 live-verified + 2 DOCUMENTED (estimated).
- **Family seams:** D2 (API-adjacent tiers) is the cross-family index; D3
  owns feed routes + lag honesty, D5 owns board sitemap FULL proofs; D4's
  `html_engine.py` and D5's sitemap walker converge into one shared engine
  at Wave 3 (coordinator-owned). Wave 3 honest ceiling (D2): 21 LV + 2
  DOCUMENTED + 1 pending (estimated), not 24 LV.
- **DEP-D-2026-12-08-01** blocks ingestion persistence for board platforms
  (D5: all 9 fail closed `no_url_policy`) and qualifies "26 implemented"
  (D7 §4/§5): implemented + live-verified, persistable only after the
  tenant-host policy fix lands at integration. Fix designed (D7 §5);
  adjacent Trakstar `.recruiterbox.com` policy-suffix defect found —
  coordinator-owned one-line correction at integration.
- **Limiter integration:** B Gate 2 gaps G1 (self-hosted platform domain)
  and G2 (`shared_domain_key` never provisioned — ApplicantPro/iSolvedHire
  shared domain silently absent) + the merged-context conformance matrix
  (D7 §2.6) are Step 6 hard gates. Notified to Track B.
- **Contract v1:** Wave 1a declarations field-complete (15/15 × 10) but
  semantically partial (D7 §3): M19 state-mapping addenda for 13/15,
  `coverage_claim_basis` refresh 15/15, `rate_domain` re-base to Gate 1B
  domains, 11 pre-freeze connectors need v1 declarations at Step 6.
  Notified to Track C.
- **A22:** partial localized (HTML bounds post-parse only); 5-part F-review
  evidence pack outlined (D7 §1). Notified to Track F.
- **Guard:** collection 277 re-measured collect-only (PYTHONPATH pinned —
  unpinned venv resolves a stale tree: recorded miscount risk). S1
  workflow hardcodes 0024 in four places; one cumulative operator patch at
  integration supersedes D's standalone 247→277 patch.
- **Decisions now with Uzair:** approve JI-PROMPT-2026-12-08-08 (Wave 1b);
  U-D3 robots (gates Zoho/UltiPro + Paycom probe); U-D8 1b start timing;
  U-D9 Phenom system-of-record; D8 probe authorization (4 packets,
  independently authorizable); O2 probe (TalentReef/eJobBoard); Artha
  fetch arrangement; JobBoardHQ employer-enumeration probe.
