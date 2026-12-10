-- =====================================================================
-- DEBUG-LOCAL VA schema delta — HARNESS DEBUGGING ONLY.
--
-- This file is NOT the sibling workstream's VA schema delta
-- (va/schema/va_schema_delta.sql, absent when this harness was built).
-- It is a local copy of the VA delta *semantics* (occurrence
-- skill_ids int[] -> delta-varint bytea, job int[] + GIN untouched)
-- so the measurement harness could be exercised end-to-end before
-- the real delta landed. run_va.sh prefers the real delta whenever
-- it exists and only falls back to this file, labelling every result
-- produced under it. Disposable measurement databases only; never a
-- design proposal and never to be applied anywhere else.
--
-- Encoding (canonical delta-varint, unsigned LEB128):
--   ids strictly increasing positive int32; deltas d0 = id0 - 0,
--   di = idi - id(i-1), each di >= 1, each encoded minimal LEB128.
--   Empty array -> empty bytea ('' ). NULL means "no evidence stored"
--   (pending / purged), distinct from the empty encoding.
-- =====================================================================
\set ON_ERROR_STOP on

-- SQL decode: raises on truncated / overlong / zero-delta / overflow.
CREATE OR REPLACE FUNCTION public.skill_ids_decode(p_enc bytea)
RETURNS integer[] LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  out_ids integer[] := '{}';
  n integer := octet_length(p_enc);
  i integer := 0;
  val bigint;
  shift integer;
  b integer;
  nbytes integer;
  prev bigint := 0;
BEGIN
  IF p_enc IS NULL THEN RETURN NULL; END IF;
  WHILE i < n LOOP
    val := 0; shift := 0; nbytes := 0;
    LOOP
      IF i >= n THEN RAISE EXCEPTION 'skill_ids_enc: truncated varint'; END IF;
      b := get_byte(p_enc, i); i := i + 1; nbytes := nbytes + 1;
      val := val | ((b & 127)::bigint << shift);
      shift := shift + 7;
      IF shift > 35 THEN RAISE EXCEPTION 'skill_ids_enc: varint overflow'; END IF;
      EXIT WHEN (b & 128) = 0;
    END LOOP;
    IF nbytes > 1 AND b = 0 THEN
      RAISE EXCEPTION 'skill_ids_enc: non-canonical (overlong) varint';
    END IF;
    IF val < 1 THEN RAISE EXCEPTION 'skill_ids_enc: zero delta (ids must strictly increase)'; END IF;
    prev := prev + val;
    IF prev > 2147483647 THEN RAISE EXCEPTION 'skill_ids_enc: skill_id overflow'; END IF;
    out_ids := out_ids || prev::integer;
  END LOOP;
  RETURN out_ids;
END $$;

-- SQL encode (measurement convenience; canonical form by construction).
CREATE OR REPLACE FUNCTION public.skill_ids_encode(p_ids integer[])
RETURNS bytea LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  out_b bytea := ''::bytea;
  prev bigint := 0;
  sid integer;
  v bigint;
BEGIN
  IF p_ids IS NULL THEN RETURN NULL; END IF;
  FOREACH sid IN ARRAY p_ids LOOP
    IF sid <= prev THEN RAISE EXCEPTION 'skill_ids_encode: ids must strictly increase'; END IF;
    v := sid - prev; prev := sid;
    LOOP
      IF v < 128 THEN out_b := out_b || set_byte('\x00'::bytea, 0, v::integer); EXIT; END IF;
      out_b := out_b || set_byte('\x00'::bytea, 0, ((v & 127) | 128)::integer);
      v := v >> 7;
    END LOOP;
  END LOOP;
  RETURN out_b;
END $$;

-- Bytea-aware registry validation (mirrors skill_ids_registry_check).
CREATE OR REPLACE FUNCTION public.skill_ids_enc_registry_check() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE bad integer; decoded integer[];
BEGIN
  IF NEW.skill_ids_enc IS NULL THEN RETURN NEW; END IF;
  decoded := public.skill_ids_decode(NEW.skill_ids_enc);  -- raises on malformed
  IF cardinality(decoded) = 0 THEN RETURN NEW; END IF;
  IF NEW.skill_dict_version IS NULL THEN
    RAISE EXCEPTION 'skill_ids_enc present without skill_dict_version';
  END IF;
  SELECT sid INTO bad FROM unnest(decoded) AS sid
   WHERE NOT EXISTS (SELECT 1 FROM public.skill_id_registry r
                      WHERE r.skill_id = sid
                        AND r.introduced_in <= NEW.skill_dict_version
                        AND (r.retired_in IS NULL OR r.retired_in > NEW.skill_dict_version))
   LIMIT 1;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'skill_id % not valid for dict_version %', bad, NEW.skill_dict_version;
  END IF;
  RETURN NEW;
END $$;

-- Replace the occurrence int[] evidence column with the encoding.
DROP TRIGGER trg_job_occurrence_skill_ids_check ON public.job_occurrence;
ALTER TABLE public.job_occurrence
    DROP CONSTRAINT ck_job_occurrence_skill_success_shape,
    DROP CONSTRAINT ck_job_occurrence_skill_purge_shape,
    DROP COLUMN skill_ids,
    ADD COLUMN skill_ids_enc bytea,
    ADD CONSTRAINT ck_job_occurrence_skill_success_shape CHECK (
      (skill_extraction_state <> 'success' OR (skill_ids_enc IS NOT NULL AND octet_length(skill_ids_enc) >= 1 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))
      AND (skill_extraction_state <> 'success_none_recognized' OR (skill_ids_enc IS NOT NULL AND octet_length(skill_ids_enc) = 0 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))),
    ADD CONSTRAINT ck_job_occurrence_skill_purge_shape CHECK (
      (NOT skill_purge_required OR skill_extraction_state = 'permission_blocked')
      AND (skill_extraction_state <> 'permission_blocked' OR skill_purge_required OR (skill_ids_enc IS NULL AND skill_description_hash IS NULL)));

CREATE TRIGGER trg_job_occurrence_skill_ids_enc_check
  BEFORE INSERT OR UPDATE OF skill_ids_enc, skill_dict_version ON public.job_occurrence
  FOR EACH ROW EXECUTE FUNCTION public.skill_ids_enc_registry_check();

COMMENT ON COLUMN public.job_occurrence.skill_ids_enc IS
  'VA: canonical delta-varint (unsigned LEB128) encoding of the sorted occurrence skill_id array; empty bytea = success_none_recognized; NULL = no evidence stored. Job-level skill_ids int[] + GIN unchanged.';
