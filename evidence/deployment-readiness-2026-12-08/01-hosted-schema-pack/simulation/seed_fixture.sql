-- Simulation fixture shaped like the hosted 0021 state (counts only):
-- 3 sources (all extraction-disabled), 152 jobs (151 open-canonical,
-- 1 closed), 152 occurrences (151 live). Platform rows come from
-- migration 0002 (78 keys; platform MD5 matches the hosted baseline).
-- Deterministic UUIDs from md5 text so the fixture is reproducible.
-- Evidence class: simulated. This fixture proves preservation mechanics;
-- it is not hosted data and its MD5s are simulation baselines, not the
-- hosted MD5s (platform MD5 coincides because the key set is identical).

INSERT INTO source (id, platform_key, tenant_key, display_name, entry_url,
                    tenant_status, transport_class, connector, enabled)
VALUES
  (md5('sim-source-figma')::uuid,      'greenhouse', 'figma',      'Figma (sim)',      'https://example.invalid/figma',      'validated', 'board_api', 'greenhouse', false),
  (md5('sim-source-boulevard')::uuid,  'greenhouse', 'boulevard',  'Boulevard (sim)',  'https://example.invalid/boulevard',  'validated', 'board_api', 'greenhouse', false),
  (md5('sim-source-validation')::uuid, 'greenhouse', 'validation', 'Validation (sim)', 'https://example.invalid/validation', 'candidate', 'board_api', 'greenhouse', false);

INSERT INTO job (id, origin_source_id, origin_external_id, title, company,
                 company_normalized, content_hash, status, is_canonical,
                 city_raw, country_code, location_raw, posted_at,
                 closure_evidence_kind, closure_evidence_at)
SELECT md5('sim-job-' || g)::uuid,
       CASE WHEN g % 2 = 0 THEN md5('sim-source-figma')::uuid
            ELSE md5('sim-source-boulevard')::uuid END,
       'sim-ext-' || g,
       'Simulation Job ' || g,
       'Sim Company ' || (g % 17),
       'sim company ' || (g % 17),
       decode(md5('sim-content-' || g), 'hex'),
       'unverified'::job_status,
       true,
       'Sim City', 'US', 'Sim City, US',
       timestamptz '2026-12-01 00:00:00+00' + (g || ' hours')::interval,
       NULL,
       NULL
FROM generate_series(1, 152) AS g;

INSERT INTO job_occurrence (id, job_id, source_id, external_id, source_url,
                            apply_urls, title_as_posted, location_as_posted, is_live,
                            last_seen_at)
SELECT md5('sim-occ-' || g)::uuid,
       md5('sim-job-' || g)::uuid,
       CASE WHEN g % 2 = 0 THEN md5('sim-source-figma')::uuid
            ELSE md5('sim-source-boulevard')::uuid END,
       'sim-ext-' || g,
       'https://example.invalid/jobs/' || g,
       ARRAY['https://example.invalid/apply/' || g],
       'Simulation Job ' || g,
       'Sim City, US',
       g <> 152,
       timestamptz '2026-12-01 00:00:00+00' + (g || ' hours')::interval
FROM generate_series(1, 152) AS g;

-- Open/close only after occurrences exist (job_status_liveness_guard
-- rejects an open job with zero live occurrences at insert time).
UPDATE job SET status = 'open' WHERE origin_external_id <> 'sim-ext-152';
UPDATE job SET status = 'closed',
               closure_evidence_kind = 'absent_from_full_listing',
               closure_evidence_at = timestamptz '2026-12-05 00:00:00+00'
WHERE origin_external_id = 'sim-ext-152';
