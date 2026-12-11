# Migration allocation register — authoritative (INT-02/INT-09)

Head: 0049_c_epoch_manager. Explicit revisions only; bare
`alembic upgrade head` forbidden (retired 0018 remains in raw graph,
excluded via 0020_retire_0018). Historical migrations unmodified
except INT-06 SEC-2026-12-11-01 corrections inside candidate-only
0039/0042-0045 (never hosted-applied; hosted stays 0021).

| Revision | Owner | Content |
|---|---|---|
| 0025_storage_retention | E | storage tables, fetch_run counters |
| 0026_fetch_run_deferred_overflow | E | deferred overflow accounting |
| 0027_limiter | B | distributed limiter |
| 0028_enrichment | B | deferred enrichment |
| 0029_cluster_canonical_fix | B | dedup canonical fix |
| 0030_limiter_wal_opt | B | WAL optimization |
| 0031_staged_ingestion | B | staged persistence |
| 0032_partitioned_dedup_proto | B | B53 prototype (OFF for beta) |
| 0033_staging_bound | B | staging bound |
| 0034_lone_reservation_token | B/E | lone-board reservation |
| 0035_poll_anchor | B | poll tokens |
| 0036_reconcile_sweep | B | B61 sweep checkpoint (NOT B77) |
| 0037_change_event_index_diet | E | lossless change-event index |
| 0038_wave1a_coverage | D | coverage data |
| 0039_f06_mf2_privilege_hardening | F | roles/RLS (+SEC-01 fix) |
| 0040_f06_mf4_operational_roles | F | operational roles |
| 0041_scheduler_secret | F | scheduler secret/nonce |
| 0042_f06_mf1_publication_policy | F | publication policy view |
| 0043_c_skill_dictionary | C | dictionary schema |
| 0044_c_skill_evidence | C | evidence schema |
| 0045_c_epoch_suspect_atomicity | C | epoch suspect atomicity |
| 0046_retry_after_quarantine | B77 | quarantine columns (INT-02) |
| 0047_worker_grant_completion | F | SEC-02 grants + RLS decision |
| 0048_c_singleton_self_canonical | C | singleton self-canonical |
| 0049_c_epoch_manager | C | epoch manager + closing sweeps |

Chain verified INT-07: fresh→0049, downgrade→0045, re-upgrade→0049
pass PG16.16 + PG17.5 disposable (2026-12-11). Applied set =
0001-0049 minus retired 0018 path (48 steps to head from 0024 base
per INT-04 merge evidence).
