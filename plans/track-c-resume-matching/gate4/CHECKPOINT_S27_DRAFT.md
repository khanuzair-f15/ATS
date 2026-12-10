# Checkpoint §28 (draft §27) — Gate 4 matching API

> Folded into `PRESERVATION_CHECKPOINT_2026-12-08.md` §28 at the overnight merge (§32); retained as the authoring record.

> Draft for folding into `PRESERVATION_CHECKPOINT_2026-12-08.md`.
> Branch `track-c/overnight-gate4` (base `69585f4`), local commits
> only, no push. Evidence: `plans/track-c-resume-matching/gate4/`.

## §28. Gate 4 matching API — implemented, activation DISABLED

- **Delivered:** `POST /api/match` + `GET /api/skills/search`
  (backend only; no frontend, no resume parsing). Core:
  `matching/service.py` (single-transaction snapshot, W4 cursor
  validation, quota-class admission ≤2/≤1, 2 s statement timeout,
  A_ARR / A-pruned-with-proof+labelled-fallback / B2g forms,
  5,000 cap + `bounded`, NULL-aware keyset, QF-13a page-1 503,
  generic skill rejection, allowlisted logging),
  `matching/picker.py` (artefact-resident, no trigram),
  `api/match_routes.py`, `MatchSettings` (all activation off).
  C3 `quota.py`/B2g and C6 `boundary.py`/cursor-hardening imported
  verbatim from `track-c/c3-matching-perf` / `track-c/c6-security`;
  cursor `job_id` extended to UUID text (RM-C-G4-01, coordinator
  to reconcile with Gate 3b in-flight cursor work).
- **Verified (disposable PG16 :55541 / PG17 :55542, contended
  cell load 12–22, hosted NOT measured):** DB suite 15/15 both
  engines (Shape A exact prefix all classes incl. mixed20/pair;
  B2g meets all frozen floors through API path; A-pruned exact or
  labelled fallback; cursor tamper/epoch/dict restarts; QF-13a
  503; admission 2+1 saturation; timeout cleanliness; logging
  allowlist); offline 154 passed (135 contract/unit + 19 shapes);
  Ruff + Mypy strict clean. Exactness walks used a test-only 30 s
  timeout under contention (2 s bound verified separately).
- **Latency (contended, labelled):** rare meets targets both
  engines; mixed10 p95 meets on PG16 only; common/single/max200
  do not meet median ≤500/p95 ≤1,000 ms on this cell; max200
  (quota) 11/11 timeouts both engines. Rows/buffers criteria
  PASS (common A_ARR 2,312 buffers ≤4,000). **Activation stays
  disabled; quota numerics `not_frozen`; V6 hosted benchmark is
  the production gate.** Criteria not relaxed.
- **Picker:** real dictionary_v1 (6,309 visible skills): p95
  7.41 ms (PG16 run) / 60.75 ms (PG17 run), no trigram (+98 MB
  avoided); re-measure at dictionary activation.
- **Register:** RM-C-G4-01…07 in GATE4_REPORT.md §8 (02 closed;
  03 latency/activation open by design; 04 superseded-artefact
  loading fail-closed; 05 match rate-quota hosted wiring; 06
  publication predicate F-coordinated; 07 A-pruned proof-likelihood
  routing refinement).
- **Frozen Shape B failures unchanged** (mixed10/max200/mixed20/
  pair) — recorded, not re-litigated.
- **Next gates:** Gate 5 (integrated re-proof, search-interference
  budgets, multi-artefact runtime, publication predicate QF-14(a)),
  V6 hosted benchmark for quota numerics + activation decision.
