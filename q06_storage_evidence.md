# Q06 Evidence — Storage representation and index justification

**Date:** 2026-12-03 · **Method:** read-only `pg_*` inventory on two independent ~500K databases (raw JSON: `q06_storage_inventory.json`)

## Size inventory (measured)

| Database | Jobs | Occurrences | Total | bytes/job | bytes/occurrence |
|---|---|---|---|---|---|
| jobindex_benchmark_disposable (0018) | 500,242 | 800,290 | **1,831.9 MiB** (1,920.9 MB dec) | 3,840 | 2,400 |
| jobindex_steady_state (0016) | 505,242 | 805,790 | **1,809.9 MiB** | 3,756 | 2,355 |

Table breakdown (benchmark DB): job heap 692.2 + job indexes 481.8 MiB; job_occurrence heap 350.4 + indexes 288.2 MiB; job_cluster 9.3 MiB; all else <1 MiB.

**MiB vs MB stated explicitly above.** Denominators: bytes/job divides the whole database (heap+indexes+toast+metadata) by physical job rows; the aggregate cost is NOT additionally charged per occurrence — bytes/occurrence is the same total divided by occurrence rows for reference only.

## Historical claim reconciliation

- **"941 MiB after VACUUM FULL" — UNVERIFIED against any existing database.** The compacted copy (`jobindex_vacuum_test`) was created from the benchmark DB and dropped by `physical_reclamation.py`; no current database is compacted. Two live ~500K datasets independently measure 1,810–1,832 MiB.
- **"~212K jobs @ 400 MiB" — not reproducible on any existing database.** At the measured ~3,840 B/physical job, 400 MiB sustains **~105–110K jobs** at unchanged representation (linear estimate; no guarantee — one scale point per database, fixed overhead not separable). Fitting 500K in 400 MiB would require ~4.6x representation reduction (major design change, approval required — Q12 menu).
- 500K benchmark scale and 400 MiB operating capacity remain distinct; neither is claimed as "fit".

## Index Justification Register (all job/job_occurrence indexes, measured sizes)

| Index | Table | Size MiB | Justification | Decision |
|---|---|---|---|---|
| job_pkey | job | (pk) | identity | keep |
| job_origin_identity (uniq) | job | 41.9* | dedup identity constraint | keep |
| job_status_sort (status, sort_at DESC, id DESC) | job | 118.7* | newest scan + row-comparison keyset (Q04: enables 0.1 ms deep keyset) | keep — critical |
| job_sort (sort_at DESC, id DESC) WHERE is_canonical | job | 33.1* | newest over canonical; overlaps job_status_sort for canonical-only | candidate for consolidation — needs workload evidence; keep for now |
| job_open_liveness (id) WHERE open AND canonical | job | 6.0* | relevance outer scan (Q04 relevance plan) | keep |
| job_search_open_canonical_gin (tsv) WHERE open AND canonical | job | 6.9 | selective keyword (0.2 ms plans) | keep |
| job_search_tsv_approved_gin (full) | job | 33.9* | broad keyword fallback when partial predicate doesn't apply | keep — evaluate consolidation vs partial in a later batch |
| job_company_trgm / job_keyword_company_trgm | job | ~22 each* | exact/fuzzy company + keyword trigram branch | keep (exactness requires the OR branches) |
| job_location_trgm / job_keyword_location_trgm | job | ~30 each* | location filter + keyword trigram branch | keep |
| job_cluster_members (cluster_id) WHERE non-canonical | job | 12.5* | cluster visibility branch + hydration member map | keep |
| job_one_canonical_per_cluster (uniq partial) | job | 9.8* | canonical invariant | keep |
| job_remote_type, job_salary_floor | job | small | filters | keep |
| job_eligible_open_canonical | job | 5.4 | **experimental 0018 only — unused by accepted code path** | PROPOSAL: drop with 0018 downgrade (approval required on reference DB) |
| occurrence_job_live | job_occurrence | 17.4 | visibility per-row probes (Q04: 21 probes = 0.02 ms) | keep — critical |
| job_occurrence_job | job_occurrence | 17.2 | hydration joins | keep (overlaps occurrence_job_live for live rows only; both needed) |
| occurrence_source_stale / occurrence_next_check | job_occurrence | ~40 each | ingestion/lifecycle scans | keep |
| occurrence_source_live_order | job_occurrence | 33.5 | source directory LATERAL windows | keep |
| occurrence_fetch_run (partial) | job_occurrence | small | run attribution | keep |

(*sizes from q06_storage_inventory.json; indexes list includes exact definitions.)

## Column Justification Register (public-contract vs private, summary)

Retained fields map 1:1 to `docs/schema.md` and the ORM parity tests. Highlights:
- `job.search_tsv_approved` (generated): required by keyword + rank path; indexed. Keep.
- `job.content_hash` (bytea): dedup identity. Keep.
- `job.description_hash` (0016, transient UTF-8 hash): change detection without storing descriptions. Keep.
- `job.description_text`: **removed by migration 0016** (transient processing) — historical, not relitigated.
- `job_occurrence.apply_urls` (text[]): multi-source attribution contract; `apply_urls[1]` gates URL presence. Keep.
- `job_occurrence.raw_payload*`, `fetch_run_id` etc.: private operational columns — restricted from `search_reader` by column grants (verified in Q02 grant replication; skipped `is_eligible` as experimental-only).
- Private columns withheld from the search role: description_text, salary_raw, content_hash, search_tsv, raw_payload, last_verified_at, last_verification_status, fetch_run_id, external_id — verified by the restricted-role test suite passing.

**No column or index removals adopted this batch.** The only drop candidate tied to accepted code is the experimental `job_eligible_open_canonical` index + `is_eligible` column, which belong to the 0018 downgrade path (recovery proposal in q01_evidence.md).

## Capacity statement (measured, no extrapolation guarantee)

- 400 MiB operating budget ⇒ **~105–110K physical jobs** at current representation (fixed overhead included; two independent databases agree within 2%).
- Headroom sensitivity: 20% headroom ⇒ ~87K jobs; 30% ⇒ ~76K jobs.
- Retained history (change_event, fetch_run) was empty on both measured databases; under real refresh traffic these grow and reduce capacity further (Q07).
