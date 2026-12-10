# Severity re-rate addendum — by launch scope (F-R10 / M9, JI-PROMPT-2026-12-08-06)

The -04 register severities are scoped to the SSO-gated,
extraction-off deployment. D10/M9: maintain separate
security-readiness verdicts per launch scope; private-beta risk
acceptance never carries silently into public deployment.
Original register severities preserved; this addendum re-rates.

## Scope verdicts (as of 2026-12-08, pre-Phase-2-fixes)

| Scope | Verdict | Basis |
|---|---|---|
| Local development | **partial** | SEC-22 dev-credential default + SEC-03 DSN dependence are local-relevant; disposable isolation holds |
| SSO-protected private beta | **partial** | Register posture as rated; SEC-08 (fail) + SEC-26/27 (blocked) + SEC-01 (fail) open — beta requires SEC-08 fix or explicit acceptance |
| Public beta | **blocked** | Risers below become blockers; SEC-01/02/07 hosted verification outstanding |
| Live extraction | **blocked** | SEC-11 (Track B) + SEC-12/16/17/20 shared requirements (Track D A21–A24) + G-B/G-C/G-D gates |
| Resume matching | **blocked** | SEC-34 not measured; Track C integration + M23 acknowledgements outstanding |

## Re-rated severities at public exposure

| Finding | SSO rating | Public rating | Phase 2 disposition |
|---|---|---|---|
| SEC-05 docs/OpenAPI | medium | high | Fixed by D5 (docs disabled in production) — blocker until verified |
| SEC-02 B4 exhaustion | medium | high | Hosted probe required (approval-gated); stays **not measured** |
| SEC-07 function EXECUTE | medium | high | WS-C revokes + hosted inventory (approval-gated); hosted state **not measured** |
| SEC-30 disable ≠ de-publish | medium | high | WS-A runbook rule + wiring; blocker until wired re-run |
| SEC-28 synthetic publishable | medium | high | WS-A denylist (CHECK + resolution); blocker until proven |
| SEC-09 owner credential (U-15) | medium | high | WS-C/M5 role separation (local); hosted adoption separate approval |
| SEC-08 cron-secret GUC (+ pg_net header exposure, M3) | medium | high | WS-B restricted storage + HMAC signing; mandatory activation blocker; hosted PASS never claimed from local tests |
| SEC-24 expensive-query DoS | low | medium | Benchmark Stage 1/2 evidence (U-06 gated) |
| SEC-33 no no-store | low | medium | WS-A no-store helper |
| SEC-25 body-size limit | low | medium | WS-B bounded bodies |
| SEC-04 non-constant-time compare | low | low–medium | WS-B compare_digest |
| SEC-19 /readyz class name | info | low | WS-B fixed error contract |
| SEC-01 B3 plaintext leg | medium | medium | Unchanged by exposure; promotion-blocking by recommendation; **fail** until U-08 evidence |
| SEC-12/16/17/20 connector-side | low–medium | unchanged | Extraction-gated, not exposure-gated |
| SEC-13/14/15 supply chain | low–medium | unchanged | Build-time risk |

SEC-01, SEC-02, SEC-07 and all hosted-dependent findings remain
explicitly **not measured / blocked** until their authorized
hosted verification. No severity in this addendum is a hosted
measurement.
