# VA — occurrence delta-varint encoding (approved 2026-12-09 19:20 IST)

Replaces `job_occurrence.skill_ids integer[]` with a delta-varint
`bytea` (sorted IDs, LEB128 deltas). Job `int[]` + GIN untouched;
matching path unchanged. Contents: `schema/` (spec delta SQL applied
after `../s11/design/s11_schema.sql`), `measure/` (PG16/PG17
measurement harness, results, `VA_MEASUREMENT_REPORT.md`,
`E_HANDOFF_FINAL.md`). Python codec:
`src/jobindex/skills/occurrence_codec.py`. Disposable-only; no
migration authored (central reservation pending); dictionary DO NOT
ACTIVATE; v2 candidate unapproved. VA rides the next consolidated
preservation batch (the C7+S11 manifest `965bef70…` is unchanged).
