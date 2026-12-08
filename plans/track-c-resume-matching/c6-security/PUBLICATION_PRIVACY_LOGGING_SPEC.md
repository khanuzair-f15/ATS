# Publication eligibility, resume privacy & logging restrictions (C6)

**Posture:** deny-by-default everywhere; M23 fail-closed; restricted
skills never influence scores, rankings, result presence, or
observable metadata (M17). This spec binds Gate 4 route wiring and
Gate 5 re-proofs; F owns publication wiring (SEC-26/27) and the
activation kill-switch re-proof (QF-11(b)).

## 1. Publication eligibility (match results)

A job may appear in match results only if **all** hold at query time:

| # | Condition | Owner |
|---|---|---|
| 1 | Job is published under the publication policy (approved source, publication approval present) | F wiring; C consumes the predicate |
| 2 | Every skill contributing to its score is provenance-current: source metadata approval AND skill approval present (D-1 two-key), epoch servable | C (M17/M22) |
| 3 | No contributing skill derives from a source whose M23 class forbids collect/derive/retain for this use (0 classes permitted at freeze; per-class re-acknowledgement gates enablement) | F matrix; C enforces |
| 4 | Dictionary version pinned by the session is retained and activated | C |
| 5 | Epoch state is current or superseded-safe (suspect/unsafe ⇒ page-1 503, no partial results) | C (QF-13(a)) |

Failure of any condition excludes the job silently from candidates —
exclusion must be indistinguishable from non-matching (no
"restricted" markers, no count deltas attributable to restriction).
Skill metadata exposure (names/aliases in responses) is limited to
skills visible in the pinned dictionary version; restricted-skill
names never render (SEC-34 evidence supplied by C at Gate 5).

## 2. Resume privacy (request-scoped skill data)

- Skill IDs are **request-scoped only**: accepted in the POST body,
  canonicalized in memory, fingerprinted into cursors, and discarded
  at response end. No table, cache, queue, or log persists a user's
  skill array, resume, or resume text — anywhere, including
  analytics and error tracking.
- Cursors carry only the salted 128-bit fingerprint; the per-session
  salt never leaves the server and dies with the session, so cursors
  are not cross-session correlators.
- Explanations ("matched on X") may name only the requesting user's
  own submitted skills that are dictionary-visible; explanations are
  computed per request and not stored.
- Browser-side resume parsing (future phase) is client-only by
  design — see `BROWSER_RESUME_PARSING_RESEARCH.md`; Phase 0 is
  manual skill selection, backend only.
- Support/debugging: no endpoint may accept or return a stored skill
  set "for debugging"; reproduction uses synthetic fixtures only.

## 3. Logging & metrics restrictions

**Allowlist (may log):** restart/error codes, `log_safe_cursor_summary`
fields (kid, dict_version, weight_epoch, formula_version, cursor
version), admission outcomes (admitted/rejected + slot count),
latency histograms, candidate/result counts in aggregate, dictionary
and epoch identifiers.

**Denylist (never log, at any level, including debug):**

- cursor strings, MACs, fingerprints, session salts, key material;
- submitted skill IDs or skill arrays (including hashed forms other
  than the cursor fingerprint itself, which is also denylisted);
- `MatchCursorError.reason` strings (internal diagnostics; the
  client-visible `code` is the loggable field);
- resume text, parsed resume content, free-text filter values that
  can carry personal data (log filter *keys* + hash presence, not
  values);
- per-user result sets or per-skill match explanations.

Metrics labels follow the same allowlist (no skill-ID labels — label
cardinality and privacy both forbid it). Error trackers must scrub
request bodies for `/api/match` before capture; the route sets
body-redaction at the framework boundary (Gate 4 wiring requirement,
verified by a Gate 5 log-scrub test: submit a canary skill set,
assert no canary value appears in emitted logs).

## 4. Deny-by-default matrix (summary)

| Surface | Default | Enablement gate |
|---|---|---|
| Skill visibility in matching | invisible until two-key approved (D-1) | provenance current + epoch servable |
| Source evidence retention | `restricted_no_retain` | F per-class M23 re-acknowledgement |
| Dictionary activation | not activated | alias double-review + activation gate |
| Match route | epoch-0 sentinel (200 empty) | Gates 3–5 + V1/V6 launch gates |
| Cursor verification | reject | MAC + fingerprint + servability all pass |
| Logging | allowlist only | spec change + Gate 5 scrub test |

## 5. Gate 5 re-proof hooks (for F, QF-11(b)/QF-14(a))

C supplies: M22 leakage differential tests (incl. historical
epochs), log-scrub canary test, boundary non-probing tests
(`test_boundary_validation.py`), privilege assertions for
skill/epoch tables (reader roles cannot bypass provenance
predicates; no provenance state in reader-readable GUCs). F
re-proves the integrated kill-switch at activation.
