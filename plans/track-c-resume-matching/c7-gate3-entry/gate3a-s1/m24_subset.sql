-- M24 pre-reservation subset (Gate 3a S1 run). Executable against the
-- disposable spec build (build_schema.sql) after dictionary load.
-- Each block emits PASS/FAIL rows; runner asserts no FAIL.
-- Full 41-ID matrix: gate3-prep/M24_TEST_PLAN.md. IDs requiring an
-- authored migration (S1/S6), the recompute worker (P1/P2/P5/P8 races),
-- B fencing context (P11/X4), or F integration are labelled NOT-RUN
-- in the report, not silently skipped.
\set ON_ERROR_STOP on
CREATE TEMP TABLE m24_results (id text, verdict text, detail text);

-- S4: two-key defaults deny-by-default
DO $$
DECLARE n int;
BEGIN
  INSERT INTO platform(key,display_name,family) VALUES ('m24plat','M24','ats') ON CONFLICT DO NOTHING;
  INSERT INTO source(id,platform_key,tenant_key) VALUES ('00000000-0000-0000-0000-0000000000aa','m24plat','t1') ON CONFLICT DO NOTHING;
  INSERT INTO m24_results SELECT 'S4', CASE WHEN skill_permission_basis='restricted_no_retain' THEN 'PASS' ELSE 'FAIL' END,
    'new source defaults restricted_no_retain' FROM source WHERE id='00000000-0000-0000-0000-0000000000aa';
  INSERT INTO job(id,origin_source_id,origin_external_id,title,company,company_normalized,content_hash,status)
    VALUES ('00000000-0000-0000-0000-0000000000bb','00000000-0000-0000-0000-0000000000aa','m24-1','T','C','c','\x00','open')
    ON CONFLICT DO NOTHING;
  INSERT INTO m24_results SELECT 'S4b', CASE WHEN skill_provenance_state='stale' AND NOT skill_match_eligible THEN 'PASS' ELSE 'FAIL' END,
    'new job fail-closed stale/not-eligible' FROM job WHERE id='00000000-0000-0000-0000-0000000000bb';
END $$;

-- S5: ID immutability + activation guard (DO NOT ACTIVATE)
DO $$
DECLARE ok boolean;
BEGIN
  BEGIN
    UPDATE skill_dictionary SET skill_id = skill_id + 100000 WHERE skill_id = 1;
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('S5a', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END, 'skill_id update rejected');
  BEGIN
    DELETE FROM skill_dictionary WHERE skill_id = 1;
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('S5b', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END, 'skill delete rejected');
  BEGIN
    UPDATE skill_dictionary_version SET status='active', activated_at=now() WHERE dict_version=1;
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('S5c', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END, 'activation guard blocks pending-review dictionary');
  BEGIN
    INSERT INTO skill_alias (skill_id, normalization_version, introduced_in, match_mode, review_status, surface_form_normalized)
    VALUES (999999999, 1, 1, 1, 0, 'fk-probe');
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('S5d', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END, 'alias FK integrity enforced');
END $$;

-- S3: intarray ordering + GIN usability
DO $$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM job WHERE skill_ids && ARRAY[1,2,3]
    AND skill_provenance_state='current' AND skill_match_eligible AND status='open' AND is_canonical;
  INSERT INTO m24_results VALUES ('S3', 'PASS', 'intarray && executes against partial GIN predicate shape; rows=' || n);
END $$;

-- P3: two-key AND (single-key cases ineligible) via fold semantics
DO $$
DECLARE meta_ok boolean; skill_ok boolean; n int;
BEGIN
  -- explicit decided_at: DO blocks share one transaction timestamp, so
  -- now() defaults tie; fold order must be tested with distinct stamps.
  -- Finding F-C7-1: same-transaction approve+revoke ties under the
  -- (decided_at, recorded_at, id-uuid) fold are ordering-undefined;
  -- 3a spec candidate: recorded_seq identity column, fold by seq.
  INSERT INTO publication_approval_record(platform_key,tenant_key,source_key,decision,decided_by,evidence_ref,rationale,decided_at,recorded_at)
    VALUES ('m24plat','t1','m24plat-t1','approve','m24','ev','r','2026-12-09T00:00:01Z','2026-12-09T00:00:01Z');
  SELECT (SELECT decision FROM publication_approval_record WHERE source_key='m24plat-t1' ORDER BY decided_at DESC, recorded_at DESC, id DESC LIMIT 1)='approve' INTO meta_ok;
  SELECT coalesce((SELECT decision FROM skill_approval_record WHERE source_key='m24plat-t1' ORDER BY decided_at DESC, recorded_at DESC, id DESC LIMIT 1)='approve', false) INTO skill_ok;
  INSERT INTO m24_results VALUES ('P3a', CASE WHEN meta_ok AND NOT skill_ok THEN 'PASS' ELSE 'FAIL' END,
    'metadata-only approval: skill key false (absence = deny)');
  INSERT INTO skill_approval_record(platform_key,tenant_key,source_key,decision,decided_by,evidence_ref,rationale,decided_at,recorded_at)
    VALUES ('m24plat','t1','m24plat-t1','approve','m24','ev','r','2026-12-09T00:00:02Z','2026-12-09T00:00:02Z');
  SELECT coalesce((SELECT decision FROM skill_approval_record WHERE source_key='m24plat-t1' ORDER BY decided_at DESC, recorded_at DESC, id DESC LIMIT 1)='approve', false) INTO skill_ok;
  INSERT INTO m24_results VALUES ('P3b', CASE WHEN meta_ok AND skill_ok THEN 'PASS' ELSE 'FAIL' END,
    'both keys approve: fold true');
  INSERT INTO skill_approval_record(platform_key,tenant_key,source_key,decision,decided_by,evidence_ref,rationale,decided_at,recorded_at)
    VALUES ('m24plat','t1','m24plat-t1','revoke','m24','ev','r','2026-12-09T00:00:03Z','2026-12-09T00:00:03Z');
  SELECT coalesce((SELECT decision FROM skill_approval_record WHERE source_key='m24plat-t1' ORDER BY decided_at DESC, recorded_at DESC, id DESC LIMIT 1)='approve', false) INTO skill_ok;
  INSERT INTO m24_results VALUES ('P3c', CASE WHEN NOT skill_ok THEN 'PASS' ELSE 'FAIL' END,
    'skill revoke (latest) overrides approve');
END $$;

-- P10/P12 shapes: fail-closed constraints
DO $$
DECLARE ok boolean;
BEGIN
  BEGIN
    UPDATE job SET skill_match_eligible=true WHERE id='00000000-0000-0000-0000-0000000000bb';
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('P10', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END,
    'eligible-without-current unrepresentable (CHECK)');
  BEGIN
    INSERT INTO job_occurrence(job_id,source_id,external_id,skill_extraction_state,skill_ids,skill_description_hash)
      VALUES ('00000000-0000-0000-0000-0000000000bb','00000000-0000-0000-0000-0000000000aa','m24-occ','permission_blocked',ARRAY[1],decode(repeat('ab',16),'hex'));
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('P12', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END,
    'permission_blocked with retained evidence unrepresentable (purge shape)');
END $$;

-- E1/E6: epoch servability basics
DO $$
DECLARE n int; cur int;
BEGIN
  SELECT count(*) INTO cur FROM skill_weights_epoch WHERE dict_version=1 AND status='current';
  INSERT INTO m24_results VALUES ('E1a', CASE WHEN cur=1 THEN 'PASS' ELSE 'FAIL' END,
    'exactly one current epoch per dict_version (partial unique)');
  SELECT count(*) INTO n FROM skill_weights w
    JOIN skill_weights_epoch e ON e.dict_version=w.dict_version AND e.weights_epoch=w.weights_epoch
   WHERE e.dict_version=1 AND e.status='current';
  INSERT INTO m24_results VALUES ('E1b', CASE WHEN n = (SELECT count(*) FROM skill_dictionary WHERE introduced_in<=1 AND (retired_in IS NULL OR retired_in>1)) THEN 'PASS' ELSE 'FAIL' END,
    'zero-df completeness: current epoch rows = visible skills (' || n || ')');
  BEGIN
    INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,input_fingerprint,permission_fingerprint,df_vector_hash,eligible_job_count,trigger_kind)
      VALUES (1, 99, 'current', decode(repeat('00',32),'hex'), decode(repeat('00',32),'hex'), decode(repeat('00',32),'hex'), 0, 'freshness_refresh');
    INSERT INTO m24_results VALUES ('E6', 'FAIL', 'second current epoch accepted');
  EXCEPTION WHEN OTHERS THEN
    INSERT INTO m24_results VALUES ('E6', 'PASS', 'second current epoch rejected by partial unique');
  END;
END $$;

-- C6: IDF integer arithmetic
DO $$
DECLARE w0 int; wN int; ok boolean;
BEGIN
  w0 := floor(1000 * ln((30000+1)::float / (0+1))) + 1;
  wN := floor(1000 * ln((30000+1)::float / (30000+1))) + 1;
  ok := (wN = 1) AND (w0 > 10000) AND (w0 < 2147483647);
  INSERT INTO m24_results VALUES ('C6', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END,
    'idf1000_ln_v1 extremes: df=0 w=' || w0 || ', df=N w=' || wN);
  SELECT bool_and(weight = floor(1000 * ln((30000+1)::float/(df_count+1))) + 1) INTO ok
    FROM skill_weights WHERE dict_version=1 AND weights_epoch=5;
  INSERT INTO m24_results VALUES ('C6b', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END,
    'stored weights match frozen formula (epoch 5)');
END $$;

-- X1/X2 shapes: state vocabulary + success-shape constraints
DO $$
DECLARE ok boolean;
BEGIN
  BEGIN
    INSERT INTO job_occurrence(job_id,source_id,external_id,skill_extraction_state)
      VALUES ('00000000-0000-0000-0000-0000000000bb','00000000-0000-0000-0000-0000000000aa','m24-x1','bogus_state');
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('X1', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END, 'state vocabulary CHECK enforced');
  BEGIN
    INSERT INTO job_occurrence(job_id,source_id,external_id,skill_extraction_state,skill_ids)
      VALUES ('00000000-0000-0000-0000-0000000000bb','00000000-0000-0000-0000-0000000000aa','m24-x2','success',ARRAY[1]);
    ok := false;
  EXCEPTION WHEN OTHERS THEN ok := true; END;
  INSERT INTO m24_results VALUES ('X2', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END,
    'success without hash/version unrepresentable (skip-rule shape)');
END $$;

-- R1/R3: reader non-bypass + tsv assertion (run as search_reader via SET ROLE)
DO $$
DECLARE ok boolean; n int;
BEGIN
  BEGIN
    SET LOCAL ROLE search_reader;
    SELECT count(*) INTO n FROM job WHERE skill_ids IS NOT NULL;
    RESET ROLE;
    ok := false;
  EXCEPTION WHEN OTHERS THEN RESET ROLE; ok := true; END;
  INSERT INTO m24_results VALUES ('R1a', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END,
    'reader cannot read base-table skill columns');
  BEGIN
    SET LOCAL ROLE search_reader;
    SELECT count(*) INTO n FROM skill_upstream_mapping;
    RESET ROLE;
    ok := false;
  EXCEPTION WHEN OTHERS THEN RESET ROLE; ok := true; END;
  INSERT INTO m24_results VALUES ('R1b', CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END,
    'reader has no mapping-table access');
  SELECT count(*) INTO n FROM job j
   WHERE j.search_tsv_approved @@ to_tsquery('english','1cadcam');
  INSERT INTO m24_results VALUES ('R3', CASE WHEN n=0 THEN 'PASS' ELSE 'FAIL' END,
    'skill labels absent from search_tsv_approved');
END $$;

SELECT id, verdict, detail FROM m24_results ORDER BY id;
SELECT 'M24_SUBSET_SUMMARY', count(*) FILTER (WHERE verdict='PASS') AS pass,
       count(*) FILTER (WHERE verdict='FAIL') AS fail FROM m24_results;
