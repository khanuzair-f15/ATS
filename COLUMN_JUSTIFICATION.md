# COLUMN_JUSTIFICATION.md — S4 batch (2026-12-03)

Full column map lives in docs/schema.md (parity-tested against the ORM). This register records the retention decisions verified this batch; no column was added or removed.

| Column | Table | Readers | Writers | Why retained | Storage note |
|---|---|---|---|---|---|
| id | job | search, ops | ingest | identity | uuid |
| origin_source_id / origin_external_id | job | search, dedup | ingest | dedup identity (UNIQUE) | FK + text |
| title, company, company_normalized | job | search (public) | ingest | public contract + matching | text; normalization supports exact company mode |
| content_hash | job | dedup | ingest | change detection | bytea(32) |
| description_hash | job | ingest | ingest | transient-description change detection (0016) | nullable bytea |
| city_raw, region_raw, country_code, location_raw | job | search (public) | ingest | location filter + attribution | text; trigram-indexed where searched |
| remote_status, employment_type | job | search (public) | ingest | filters | enums |
| salary_min/max/currency/period/is_estimated | job | search (public) | ingest | salary floor filter (non-estimated only) | numeric + enum + bool |
| posted_at | job | search | ingest | sort/relevance tie-break | timestamptz |
| first_seen_at | job | ops, attribution | ingest (immutable guard) | provenance | timestamptz |
| last_checked_at, last_changed_at | job | lifecycle | ingest | freshness semantics (Q07: required writes) | nullable timestamptz |
| status, stale_since_at, closure_evidence_kind/at | job | search, lifecycle | lifecycle | closure/stale semantics, constraint-enforced | enum + ts |
| cluster_id, is_canonical, merged_into_job_id | job | search, dedup | dedup | cluster identity + canonical invariant (partial UNIQUE) | FK + bool + FK |
| sort_at | job | search | generated | keyset + newest index | stored generated |
| search_tsv_approved | job | search | generated | indexed keyword + rank (0010) | tsvector, GIN |
| live_occurrence_count | job | liveness guard | trigger | write-skew prevention (0011) | int |
| job_id, source_id | job_occurrence | search, ingest | ingest | FK identity | FKs |
| fetch_run_id | job_occurrence | coverage verification | ingest | exact run-link evidence (restricted from search_reader) | FK, partial index |
| external_id | job_occurrence | dedup | ingest | occurrence identity (UNIQUE) | restricted |
| source_url, apply_urls | job_occurrence | search (public, validated) | ingest | original URL preservation + multi-source attribution | text, text[] |
| title_as_posted, location_as_posted | job_occurrence | search (public) | ingest | as-posted attribution | text |
| first_seen_at, last_seen_at, is_live | job_occurrence | search, lifecycle | ingest | liveness + freshness (Q07-required) | ts, ts, bool |
| last_verified_at, last_verification_status | job_occurrence | ops | verification | private (restricted) | nullable |
| source.* platform/tenant/connector/config/enabled | source | ops | ops | tenant identity + scheduling (enabled = scheduling, NOT publication authority) | config_no_secrets CHECK |
| platform.* | platform | ops, directory | seed (78) | registry — preserved exactly | family IN (ats, board) |

## Removal candidates evaluated and retained

- is_eligible (job): **experimental-only column from migration 0018** — unused by accepted code (Q01); drop belongs to the 0018 downgrade (approval pending). Size ~5.4 MiB index + ~0.5 MB column.
- None of the retained columns qualified for removal: each is read by the public contract, lifecycle semantics, or integrity constraints. Removing an ORM field ≠ physical reclamation (noted per pack).

## Q27 addendum (2026-12-04)

Column inventory re-measured at 125K/500K. Largest heap payloads
(125K averages): `search_tsv_approved` 139 B (≈17 MB, required —
the only tsvector column), `apply_urls` 110 B (≈22 MB, required
original application links), `source_url` 48 B, `external_id`
44 B, `origin_external_id` 43 B, `content_hash` 33 B — all
retained on role evidence (extraction identity, deduplication,
closure detection, source attribution, publication security).
TOAST is 0 B on both main tables (values inline <2 KB), so
column compression cannot help. Repeated-text payloads are small
(location 3.6 MB, company+normalized 3.3 MB, title 2.1 MB at
125K); dictionary encoding of repeated text was evaluated and
rejected (synthetic repetition overstates the benefit; measured
payload does not justify the join/lookup cost). Several columns
are all-null only in synthetic data (`description_hash`,
`fetch_run_id`, verification fields); production population adds
an estimated 7–10 MB at 125K — they are not removal candidates.
No column removal adopted in Q27.
