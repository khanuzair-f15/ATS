-- VA occurrence delta-varint encoding: schema delta. SPEC BUILD ONLY --
-- not a migration; no Alembic revision is authored here (central
-- reservation pending). Disposable clusters only. Apply AFTER
-- s11/design/s11_schema.sql.
--
-- VA (approved; priced in s11/measure/MARGINAL_REDUCTION_PACKAGE.md,
-- VA section: measured -44.7 B/job at W1 density) replaces ONLY
-- job_occurrence.skill_ids (integer[]) with skill_ids_enc (bytea):
-- sorted IDs, LEB128 deltas, first delta from 0. job.skill_ids stays
-- integer[] with its GIN index, so matching/ranking are untouched;
-- extraction writes encode, recompute reads decode. The Python twin is
-- src/jobindex/skills/occurrence_codec.py; both enforce the same
-- strict canonical form (minimal-length varints, positive strictly
-- increasing int32 IDs).
--
-- NULL vs empty semantics preserved from C5: NULL skill_ids_enc =
-- not extracted (or purged under M23); empty bytea '\x' = the empty
-- list (success_none_recognized). A non-empty list always encodes to
-- at least 1 byte.
\set ON_ERROR_STOP on

-- ===== codec functions (strict; mirror occurrence_codec.py) =====
CREATE OR REPLACE FUNCTION public.skill_ids_enc_decode(p_enc bytea)
RETURNS integer[] LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  result integer[] := '{}';
  current bigint := 0;
  idx integer := 0;
  n integer;
  byte_val integer;
  delta bigint;
  shift integer;
  varint_bytes integer;
BEGIN
  IF p_enc IS NULL THEN RETURN NULL; END IF;
  n := octet_length(p_enc);
  WHILE idx < n LOOP
    delta := 0;
    shift := 0;
    varint_bytes := 0;
    LOOP
      IF idx >= n THEN
        RAISE EXCEPTION 'skill_ids_enc malformed: truncated varint at end of input';
      END IF;
      byte_val := get_byte(p_enc, idx);
      idx := idx + 1;
      varint_bytes := varint_bytes + 1;
      IF varint_bytes > 5 THEN
        RAISE EXCEPTION 'skill_ids_enc malformed: varint longer than 5 bytes overflows int32';
      END IF;
      delta := delta | ((byte_val & 127)::bigint << shift);
      shift := shift + 7;
      EXIT WHEN (byte_val & 128) = 0;
    END LOOP;
    IF varint_bytes > 1 AND delta < (1::bigint << (7 * (varint_bytes - 1))) THEN
      RAISE EXCEPTION 'skill_ids_enc malformed: non-canonical overlong varint for delta %', delta;
    END IF;
    IF delta = 0 THEN
      RAISE EXCEPTION 'skill_ids_enc malformed: zero delta (IDs must be positive and strictly increasing)';
    END IF;
    current := current + delta;
    IF current > 2147483647 THEN
      RAISE EXCEPTION 'skill_ids_enc malformed: cumulative skill_id % exceeds the int32 bound', current;
    END IF;
    result := result || current::integer;
  END LOOP;
  RETURN result;
END $$;

CREATE OR REPLACE FUNCTION public.skill_ids_enc_encode(p_ids integer[])
RETURNS bytea LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
  out bytea := '\x'::bytea;
  previous integer := 0;
  sid integer;
  delta integer;
BEGIN
  IF p_ids IS NULL THEN RETURN NULL; END IF;
  FOREACH sid IN ARRAY p_ids LOOP
    IF sid <= 0 THEN
      RAISE EXCEPTION 'skill_ids_enc_encode: skill_id must be positive, got %', sid;
    END IF;
    IF sid <= previous THEN
      RAISE EXCEPTION 'skill_ids_enc_encode: skill_ids must be strictly increasing, got % after %', sid, previous;
    END IF;
    delta := sid - previous;
    previous := sid;
    LOOP
      IF delta >= 128 THEN
        out := out || set_byte('\x00'::bytea, 0, (delta & 127) | 128);
        delta := delta >> 7;
      ELSE
        out := out || set_byte('\x00'::bytea, 0, delta);
        EXIT;
      END IF;
    END LOOP;
  END LOOP;
  RETURN out;
END $$;

-- ===== column swap: job_occurrence.skill_ids -> skill_ids_enc =====
ALTER TABLE public.job_occurrence ADD COLUMN skill_ids_enc bytea;

-- Backfill from the int[] evidence (spec-build form; the reserved
-- migration must batch this and verify decode(encode(x)) = x per row
-- before dropping the source column).
UPDATE public.job_occurrence
   SET skill_ids_enc = public.skill_ids_enc_encode(skill_ids)
 WHERE skill_ids IS NOT NULL;

DROP TRIGGER trg_job_occurrence_skill_ids_check ON public.job_occurrence;
ALTER TABLE public.job_occurrence
    DROP CONSTRAINT ck_job_occurrence_skill_success_shape,
    DROP CONSTRAINT ck_job_occurrence_skill_purge_shape,
    DROP COLUMN skill_ids;

-- Shape CHECKs, bytea form. success requires >= 1 encoded byte (a
-- non-empty list never encodes to zero bytes); success_none_recognized
-- requires the empty bytea, NOT NULL. Purge shape is the exact C5
-- analog: permission_blocked with no purge pending requires enc NULL
-- (M23 purge semantics unchanged).
ALTER TABLE public.job_occurrence
    ADD CONSTRAINT ck_job_occurrence_skill_success_shape CHECK (
      (skill_extraction_state <> 'success' OR (skill_ids_enc IS NOT NULL AND octet_length(skill_ids_enc) >= 1 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))
      AND (skill_extraction_state <> 'success_none_recognized' OR (skill_ids_enc IS NOT NULL AND octet_length(skill_ids_enc) = 0 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))),
    ADD CONSTRAINT ck_job_occurrence_skill_purge_shape CHECK (
      (NOT skill_purge_required OR skill_extraction_state = 'permission_blocked')
      AND (skill_extraction_state <> 'permission_blocked' OR skill_purge_required OR (skill_ids_enc IS NULL AND skill_description_hash IS NULL)));

-- ===== bytea-aware registry trigger (occurrence side only) =====
-- Decodes strictly (malformed enc raises and aborts the write), then
-- applies the same registry-window check as skill_ids_registry_check.
-- The job-side trigger trg_job_skill_ids_check and the shared
-- skill_ids_registry_check() function are unchanged: job.skill_ids
-- remains integer[].
CREATE OR REPLACE FUNCTION public.job_occurrence_skill_ids_enc_registry_check()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  decoded integer[];
  bad integer;
BEGIN
  IF NEW.skill_ids_enc IS NULL THEN RETURN NEW; END IF;
  decoded := public.skill_ids_enc_decode(NEW.skill_ids_enc);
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
CREATE TRIGGER trg_job_occurrence_skill_ids_enc_check
  BEFORE INSERT OR UPDATE OF skill_ids_enc, skill_dict_version ON public.job_occurrence
  FOR EACH ROW EXECUTE FUNCTION public.job_occurrence_skill_ids_enc_registry_check();

-- ===== recompute surface =====
-- Recompute consumers read decoded occurrence arrays through this view
-- (or call skill_ids_enc_decode(skill_ids_enc) directly). NULL enc
-- decodes to NULL (not extracted / purged), preserving C5 semantics.
CREATE VIEW public.job_occurrence_decoded_skill_ids AS
SELECT id, job_id, source_id, external_id, skill_extraction_state, skill_dict_version,
       public.skill_ids_enc_decode(skill_ids_enc) AS skill_ids
FROM public.job_occurrence;
