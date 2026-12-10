# VA schema delta

`va_schema_delta.sql` — spec build only (not a migration), applies
after `../../s11/design/s11_schema.sql`. Adds
`job_occurrence.skill_ids_enc bytea`, backfills via strict
`skill_ids_enc_encode`, drops the occ `int[]` column + old registry
trigger + shape CHECKs, adds bytea shape CHECKs (NULL-vs-empty C5
semantics preserved; `permission_blocked` still requires enc NULL),
strict `skill_ids_enc_decode`, bytea-aware registry-window trigger,
and recompute view `job_occurrence_decoded_skill_ids`. The reserved
migration must batch the backfill and verify `decode(encode(x)) = x`
per row before dropping the source column.
