# Cursor-secret operations interface — C-side spec for Track F (DEP-C-21, QF-12)

**Owners:** Track F owns secret provisioning, rotation operations and
the runbook. Track C owns this interface: what the matching code
requires from provisioning, and the test vectors F verifies against.
No secret material appears in this document, the repo, or evidence;
the vectors use a published test secret that must never be deployed.

## 1. What C requires from provisioning

| Item | Requirement | Enforced by |
|---|---|---|
| Bundle secret | ≥32 bytes CSPRNG output recommended; code rejects <16 bytes | `KeyBundle` validation |
| `kid` | Non-empty, unique per bundle, never reused after retirement; suggested form `kid-YYYY-MM-<seq>` | `KeyRing` (previous ≠ current); uniqueness is an F runbook invariant |
| Delivery | Secret reaches the app process via F's secret channel (env/secret store); never in repo, logs, or cursor payloads | F runbook; C code holds it only in `KeyBundle` memory |
| Environment separation | Distinct bundles per environment (hosted/preview/local); a cursor minted in one environment must not verify in another | kid + secret separation (DEP-C-21) |
| Session salt | Per-session, ≥16 bytes CSPRNG, generated server-side at session creation, stored server-side with the session, never sent to the client, never stored alongside raw skill arrays | C API contract: salt is a mandatory argument; F/session layer owns generation+storage |

## 2. Key derivation (frozen, C-owned)

```
cursor_key      = HMAC-SHA256(secret, "jobindex.match.cursor.v1")
fingerprint_key = HMAC-SHA256(secret, "jobindex.match.fingerprint.v1")
MAC             = HMAC-SHA256(cursor_key, "jobindex.match.cursor.v1" ‖ 0x00 ‖ payload_bytes)
fingerprint     = HMAC-SHA256(fingerprint_key,
                    len‖label ‖ len‖salt ‖ len‖ids ‖ len‖dv)[0:16]  (hex, 32 chars)
```

Payload: canonical JSON (sorted keys, compact separators) of exactly
`{v,kid,fp,dv,we,fv,fh,score,sort_at,job_id}`; cursor form
`m1:<base64url(payload)>:<base64url(MAC)>`, ≤2048 chars.

## 3. Rotation contract

1. F provisions the new bundle (new `kid`, new secret) and signals C
   config; C enables signing with the new kid only after provisioning
   is confirmed (never sign with an unprovisioned kid).
2. Dual-verify window: the previous bundle stays verifiable for
   **≤24 h** after rotation (`previous_valid_until` = rotation time
   + 24 h). C code refuses a previous bundle without an explicit
   deadline.
3. After the window, previous-kid cursors reject as
   `MATCH_CURSOR_INVALID` (pagination restart); F retires the secret.
4. **Compromise:** F drops the bundle immediately (zero window). All
   its cursors restart; weight epochs and dictionary versions are
   unaffected. No cursor ever needs re-issuance by hand — clients
   restart from page 1.
5. Salt rotation is independent: a new session salt invalidates that
   session's cursors via `MATCH_CURSOR_SKILL_SET_CHANGED` (restart
   class), by design.

## 4. Test vectors (F verification contract)

Test secret: `bytes(range(32))` (hex
`000102…1f`), kid `kid-test-vector-1`, salt `bytes(range(16,32))`.
These values are public test material, **never deployable**.

| Quantity | Expected |
|---|---|
| cursor_key | `705618cccbbf8b873506f6e1362a0cdf12299d267c9c1cc7ab47d61864eb4fd9` |
| fingerprint_key | `ffaac0a97e884f3fac794e18ba452ae7fbd7c39938e764edf174bd66b79a4a64` |
| fingerprint (skills {1,2,3}, dv=8) | `3d3d4d4811e75cfc44d54ad04e37f6ec` |
| filter hash ({location:delhi, remote:true}, sort match_score) | `dc212a6c65b8a6e28d2092b84e7e33b7741bb86706e0b8ddbd46b7f5997ed512` |
| cursor (score 8123, sort_at 2026-11-27T09:30Z, job 4242, dv 8, we 4) | `m1:eyJkdiI6OCwiZmgiOiJkYzIxMmE2YzY1YjhhNmUyOGQyMDkyYjg0ZTdlMzNiNzc0MWJiODY3MDZlMGI4ZGRiZDQ2YjdmNTk5N2VkNTEyIiwiZnAiOiIzZDNkNGQ0ODExZTc1Y2ZjNDRkNTRhZDA0ZTM3ZjZlYyIsImZ2IjoiaWRmMTAwMF9sbl92MSIsImpvYl9pZCI6NDI0Miwia2lkIjoia2lkLXRlc3QtdmVjdG9yLTEiLCJzY29yZSI6ODEyMywic29ydF9hdCI6IjIwMjYtMTEtMjdUMDk6MzA6MDArMDA6MDAiLCJ2IjoxLCJ3ZSI6NH0:ROgnqwpRC4qT3jeur_bbx9AAd-rsGx4fg8-wFeewjBg` |
| cursor (score 5000, sort_at null, job 99) | `m1:eyJkdiI6OCwiZmgiOiJkYzIxMmE2YzY1YjhhNmUyOGQyMDkyYjg0ZTdlMzNiNzc0MWJiODY3MDZlMGI4ZGRiZDQ2YjdmNTk5N2VkNTEyIiwiZnAiOiIzZDNkNGQ0ODExZTc1Y2ZjNDRkNTRhZDA0ZTM3ZjZlYyIsImZ2IjoiaWRmMTAwMF9sbl92MSIsImpvYl9pZCI6OTksImtpZCI6ImtpZC10ZXN0LXZlY3Rvci0xIiwic2NvcmUiOjUwMDAsInNvcnRfYXQiOm51bGwsInYiOjEsIndlIjo0fQ:sc552hmoEW5Dbt2IYH5CzHLQ_gmG5jhy1T_gbWCodnE` |

Pinned in `tests/skills/matching/test_cursor_hardening.py`
(`test_vector_*`); F re-runs those tests against provisioned config
shape at Gate 4/5 (QF-11(b) re-proof split).

## 5. Wiring requirements on the C route (Gate 4)

- `epoch_state` and `retained_dict_versions` are read **inside the
  match transaction snapshot** (W4 §7.3 steps 6–7); a revocation
  committed before the snapshot must be visible to validation.
- Validation failure ⇒ no candidate query runs; response is the W4
  restart body `400 {"error":{"code":<CODE>,"restart":true}}`,
  byte-identical per code, no counts/epoch numbers.
- Page-1 during suspect recomputation: 503 `MATCH_EPOCH_RECOMPUTING`
  + Retry-After (QF-13(a)); admission-full 503 stays distinguishable
  (`MATCH_ADMISSION_FULL`, proposed).
- Logs carry `log_safe_cursor_summary` fields + restart code only —
  never the cursor string, fingerprint, MAC, salt, or error reason
  (see `PUBLICATION_PRIVACY_LOGGING_SPEC.md`).

## 6. Open points for F

1. Secret channel + per-environment bundle inventory (F runbook).
2. Session-salt storage location and lifetime vs session lifetime
   (C requires: salt dies with the session; no salt reuse across
   sessions).
3. Rotation signalling path (config reload vs restart) — C accepts
   either; dual-verify window covers both.
