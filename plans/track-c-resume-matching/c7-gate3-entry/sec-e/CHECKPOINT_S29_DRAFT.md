> Folded into `PRESERVATION_CHECKPOINT_2026-12-08.md` §30 at the overnight merge (§32); retained as the authoring record. SEC-11..14 disposition updated there.

## §30 (draft §29) — Workstream E security/adversarial verification (2026-12-10 overnight)

Adversarial battery executed against the C6/M22/M23/F/S11 security surface on the
migrated schema (0033+0034): offline 79 passed / 14 xfailed (Gate 3b cursor
findings); PG16 19/19 (16.16) / PG17 19/19 (17.12) (`sec-e/run_sec_pg.py`,
disposable :55561/:55562).
Full detail: `sec-e/SECURITY_VERIFICATION_REPORT.md`.

**Verified:** restricted-vs-absent differential oracle indistinguishable (presence,
scores, counts, candidate sets, rarity weights under eligible-base df) offline and
on both engines; revocation presence atomicity + CAS both orders; cursor tamper /
kid-confusion / cross-session / fingerprint-forgery rejection with no epoch oracle;
Python≡SQL epoch classification; reader/worker privilege matrix; admission bound
under races/cancellation/connection loss; artefact fail-closed matrix; logging
capture clean; F/C6 vectors re-run on the migrated schema.

**Fixed in-workstream (src/jobindex/skills/ only):** RM-C-SEC-02 bundle path
traversal, -03 unbounded bundle reads, -04 duplicate-key/nesting JSON escapes,
-05 pointer-less dictionary load, -06 malformed-type escapes, -07 weights
verification error leakage + lax parsing, -08 retired-skill picker leakage,
-09 codec decode caps. Each with regression tests; existing suites green
(matching/fold/codec/weights 129 passed; artefacts 86 passed; S11 loader 8 passed).

**Remediation (same night, provisional migration 0035_c_epoch_suspect_atomicity,
down 0034; central number allocation at landing):** RM-C-SEC-01 (HIGH) FIXED —
definer suspect-marking triggers make current/superseded epochs unservable in the
revoking transaction (skill/publication revoke, basis withdrawal, occurrence
purge/delete/reassignment); extended differential oracle proves post-revoke
weights unservable same-tx and next-tx, fresh-epoch scores equal the absent
world. RM-C-SEC-17 FIXED (`source_id` in stale-mark trigger). RM-C-SEC-18 FIXED
strong form — definer rejects duplicated/unsorted/over-cap unions and any union
differing from its SQL re-derivation under both approval folds + M23 basis;
residual boundary: worker owns extraction of permitted sources' own text.
RM-C-SEC-16 FIXED definer-side — job-row lock + CAS + re-derivation closes the
mixed-snapshot window (Gate 4 single-snapshot contract now defence-in-depth).
RM-C-SEC-15 FIXED (future `superseded_at` fails closed, Python ≡ SQL).
RM-C-SEC-23 FIXED (`Dictionary.lookup` filters non-visible skills). Battery
post-0035: PG16 20/20, PG17 20/20; 0035 upgrade/downgrade/re-upgrade lifecycle
PASS both engines; offline 96 passed / 14 xfailed; matching/fold/codec/
artefacts/S11 regressions 211 passed / 4 skipped.

**Open for coordinator:** RM-C-SEC-11..14 cursor findings to Gate 3b (xfail-pinned,
cursor.py untouched): b64 malleability, payload ranges, indefinite previous kid,
bare-error escapes. RM-C-SEC-09 SQL half (codec decode cap/quadratic) still
proposed. -19 admission fairness (Gate 4); -20 pagination budgets (Gate 4);
-22 staging-manifest trust (Gate 4 duty). RM-C-SEC-21 owner-trust boundary
documented, not counted as pass. 0035 landing needs central number allocation
+ renumber re-run; Gate 4 still owns page-1 503 mapping for suspect epochs.

**BLOCKED_APPROVAL (activation phase):** kill-switch re-proof under live traffic
(marking now atomic; 503 mapping + latency unproven live); C6/F vector re-runs
with production secrets + env-separation verification (DEP-C-21); salt rotation
drill; epoch-manager §4.2 resolution automation proof; Gate 4 worker proof;
definer-hardening re-verification in the integrated tree after 0035 lands.

Integration accepted: no. Production ready: no. Hosted untouched; extraction off.
