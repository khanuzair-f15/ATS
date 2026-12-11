# Retry-After policy — fail-closed quarantine (B77, PERF-2026-12-10-15)

Uzair Decision 3 (2026-12-10): a shared quota domain must never
resume before a valid upstream Retry-After expires. For valid
values beyond the former 86,400 s sanity cap, use an
evidence-supported fail-closed cooldown/quarantine rather than
silently truncating the upstream restriction. Malformed-value
handling stays bounded and separate. Cross-worker behaviour is
verified before integrated acceptance.

## Defect (PERF-2026-12-10-15)

`PgRateLimiter.note_rate_limited` persisted
`min(requested, MAX_COOLDOWN_S)` with `MAX_COOLDOWN_S = 86400`
(B14 Decision 3 sanity cap). A valid upstream Retry-After of, for
example, 200,000 s was silently truncated to one day: every worker
sharing the domain could resume ~113,600 s before the upstream
restriction expired. The caller deferral returned the full value,
so the truncation was invisible to the receiving worker.

## Policy as implemented

Parsing is unchanged: `parse_retry_after` accepts delta-seconds
and HTTP-date forms (RFC 7231) and converts both to seconds;
unparseable input yields `None`, negative/past values yield `0.0`.

`classify_retry_after` (ratelimit.py) maps the parsed value:

| Input | Persisted cooldown | Quarantine |
|---|---|---|
| `0 < v ≤ 86,400 s` | `v` (full) | no |
| `v > 86,400 s` | `v` (full, untruncated) | yes — `quarantine_reason = retry_after_exceeds_sanity_cap` |
| `v > 30 days` | `v` (full) | yes + `quarantine_review_required = true` |
| absent / `≤ 0` / non-finite | bounded default 1.0 s | never |

Rationale for the bound: the quarantine duration is the upstream
value itself — the only evidence-supported duration. Any shorter
cap reintroduces early resume; any longer one invents a
restriction the upstream did not impose. Values beyond 30 days
are treated as valid-but-absurd: still fail-closed (the upstream
restriction is honoured), but flagged `quarantine_review_required`
so an operator sees them in `domain_status` and can investigate
the upstream behaviour. No automatic early release exists;
release happens exactly at `cooldown_until` because admission
(`_eligible`) already honours that column on every worker.

Composition rules:

- The quarantine fields follow whichever expiry wins the existing
  `GREATEST` on `cooldown_until` (single candidate instant via
  CTE), so a later shorter cooldown never shortens an active
  quarantine and never clears its reason early.
- After expiry, the next cooldown event replaces the fields
  (ordinary cooldowns clear the reason); `prune()` also clears
  stale quarantine bookkeeping, only where
  `cooldown_until <= clock_timestamp()` — never an early release.
- `domain_status(url)` exposes per-domain `cooldown_until`,
  `cooldown_remaining_s`, effective `quarantined`,
  `quarantine_reason` and `quarantine_review_required`, computed
  against the database clock.
- In-call retry sleeps keep their existing caps
  (`MAX_RETRY_AFTER` in connectors/context.py): those bound how
  long one invocation sleeps, not when the shared domain may
  resume — admission remains governed by the persisted cooldown,
  and long values return to the caller for deferral while
  `note_rate_limited` persists the quarantine.

Schema: migration `0046_retry_after_quarantine` (candidate
integration INT-02/INT-03, JI-PROMPT-2026-12-11-02; renumbered
from Track B provisional `0036_retry_after_quarantine` because
candidate 0036 is B61 reconcile_sweep; down
`0045_c_epoch_suspect_atomicity`) adds `quarantine_reason text` and
`quarantine_review_required boolean NOT NULL DEFAULT false` to
`rate_domain`. No new lock domains: the UPDATE runs under the
existing `lock_domains` order. WAL: two small columns on the
existing cooldown UPDATE; no additional transactions.

## Verification (disposable PG16.16 :55507 + PG17.12 :55508)

`tests/db/test_retry_after_quarantine_db.py` — 9/9 PG16, 9/9 PG17:

- Classification unit cases (threshold, 30-day review, malformed set).
- Parse forms: delta-seconds, garbage → `None`, negative → `0.0`,
  future HTTP-date ≈ 200,000 s, past HTTP-date → `0.0`.
- Quarantine persists the full 200,000 s (remaining > 86,400 s —
  the truncation defect is gone) on host + platform domains;
  reason recorded; review flag false.
- Cross-worker: a second limiter instance sharing the domains is
  rejected with earliest ≈ `cooldown_until` (> 86,400 s out) and
  consumes nothing; four concurrent attempts all blocked.
- Restart persistence: a fresh engine/factory + limiter still sees
  the quarantine; `domain_status` reports it.
- Expiry release: blocked before expiry, admitted at/after;
  `prune()` clears the bookkeeping (`quarantines_cleared ≥ 1`).
- No shortening: a later 60 s cooldown leaves the quarantine
  expiry and reason intact; after expiry a fresh ordinary
  cooldown clears the fields.
- Review flag: 40-day value persists in full with
  `quarantine_review_required = true`.
- Malformed set (`None`, `0.0`, `-30`, `inf`, `nan`): bounded
  1.0 s cooldown, no quarantine, `quarantines_set == 0`.
- HTTP-date form quarantines identically to delta-seconds.

Regressions (PG16): ratelimit + gate5 + pollcap + walopt +
correctness-sweep suites **49/49 passed**. Migration cycle:
0046 downgrade → quarantine columns absent; re-upgrade → columns
present with expected types/defaults (PG16+PG17, INT-02/03). Ruff clean; strict
mypy clean on ratelimit.py.

Hosted NOT measured. Integrated acceptance still requires the
cross-worker check on the integrated candidate (Step 6) and
hosted re-measurement; no hosted migration is authorized by this
milestone.

## Reproduction

```bash
# disposable PG16 on 55507 / PG17 on 55508, DB jobindex_test_disposable
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55507/jobindex_test_disposable \
  PYTHONPATH=src python -m alembic upgrade 0046_retry_after_quarantine
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55507/jobindex_test_disposable \
  PYTHONPATH=src python -m pytest tests/db/test_retry_after_quarantine_db.py -q
```
