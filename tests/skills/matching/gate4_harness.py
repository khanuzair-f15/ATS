"""Gate 4 disposable-PG harness: schema mirror + frozen corpus load.

The harness schema mirrors the columns the match service reads from
the Gate 3a schema (migrations 0033/0034): ``job`` skill columns,
``skill_dictionary_version``, ``skill_weights_epoch``. One labelled
deviation: ``job.sort_at`` is nullable here (production generates it
NOT NULL via coalesce) so the NULLS LAST keyset branch is exercised
through the API path; the production column shape is covered by the
keyset equivalence tests.

Corpus: frozen 125K synthetic (seed 20261208) from
``matching.shapes``; integer job ids map to deterministic UUIDs.
Disposable loopback clusters only (Gate 4: PG16 :55541, PG17 :55542).
"""

from __future__ import annotations

import os
from urllib.parse import urlparse
from uuid import NAMESPACE_URL, uuid5

import pytest

from jobindex.skills.dictionary.loader import Alias, Dictionary, Skill
from jobindex.skills.dictionary.normalize import normalize_surface
from jobindex.skills.matching import shapes
from jobindex.skills.matching.cursor import KeyBundle, KeyRing
from jobindex.skills.matching.service import EpochWeights, MatchRuntime

PROTECTED = {"jobindex", "postgres", "template0", "template1", "q26_deployment_125k"}

DDL = """
CREATE EXTENSION IF NOT EXISTS intarray;
DROP TABLE IF EXISTS job, skill_weights_epoch, skill_dictionary_version CASCADE;
CREATE TABLE skill_dictionary_version (
  dict_version int PRIMARY KEY, status text NOT NULL
);
CREATE TABLE skill_weights_epoch (
  dict_version int NOT NULL, weights_epoch int NOT NULL, status text NOT NULL,
  dropped_at timestamptz, retired_at timestamptz,
  PRIMARY KEY (dict_version, weights_epoch)
);
CREATE TABLE job (
  id uuid PRIMARY KEY,
  skill_ids int[],
  skill_dict_version int,
  skill_provenance_state text NOT NULL DEFAULT 'stale',
  skill_match_eligible boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'open',
  is_canonical boolean NOT NULL DEFAULT true,
  cluster_id uuid,
  merged_into_job_id uuid,
  remote_status text, employment_type text,
  sort_at timestamptz,
  job_skill_count int GENERATED ALWAYS AS (coalesce(cardinality(skill_ids), 0)) STORED
);
CREATE INDEX job_skill_ids_gin ON job USING gin (skill_ids gin__int_ops)
  WHERE skill_provenance_state = 'current' AND skill_match_eligible
    AND status = 'open'
    AND (is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL));
-- Mirror of migration 0049's match_candidate_job (self-canonical
-- predicate + cluster columns the service eligibility fragment
-- references; final-assembly reconciliation, 2026-12-11).
CREATE VIEW match_candidate_job WITH (security_barrier = true) AS
  SELECT id, sort_at, remote_status, employment_type, status, is_canonical,
         cluster_id, merged_into_job_id,
         skill_ids, skill_dict_version, skill_provenance_state,
         skill_match_eligible, job_skill_count
    FROM job
   WHERE skill_provenance_state = 'current' AND skill_match_eligible
     AND status = 'open'
     AND (is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL));
"""


def dsn() -> str:
    url = os.getenv("JOBINDEX_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("JOBINDEX_DATABASE_URL not set")
    parsed = urlparse(url)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        pytest.fail(f"refusing non-loopback database host {parsed.hostname!r}")
    dbname = parsed.path.lstrip("/")
    if dbname in PROTECTED or dbname.startswith("trackd2"):
        pytest.fail(f"refusing protected database {dbname!r}")
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def job_uuid(job_id: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"gate4-job-{job_id}"))


def build_dictionary(
    corpus: shapes.Corpus, *, retired: frozenset[int] = frozenset({13999})
) -> Dictionary:
    skills = {
        sid: Skill(
            skill_id=sid,
            label=f"skill-{sid}",
            domain="synthetic",
            source_class="synthetic",
            wave_introduced=1,
            introduced_in=1,
            retired_in=1 if sid in retired else None,
        )
        for sid in range(1, corpus.universe + 1)
    }
    aliases = tuple(
        Alias(
            skill_id=sid,
            surface_form=f"alias-{sid}",
            surface_form_normalized=normalize_surface(f"alias-{sid}"),
            alias_type="synthetic",
            match_mode="exact",
            context_rule_ref=None,
            review_status="approved",
        )
        for sid in (1, 2, 3)
    )
    return Dictionary(
        dict_version=1,
        normalization_version=1,
        skills=skills,
        aliases=aliases,
        aliases_by_normalized={a.surface_form_normalized: (a,) for a in aliases},
        manifest_sha256="0" * 64,
    )


def build_runtime(
    corpus: shapes.Corpus, *, enabled: bool = True, quota_enabled: bool = True
) -> MatchRuntime:
    return MatchRuntime(
        dictionary=build_dictionary(corpus),
        weights={
            (1, 1): EpochWeights(
                weights=dict(corpus.weights),
                df_counts=dict(corpus.df),
                eligible_job_count=corpus.n_eligible,
            )
        },
        keyring=KeyRing(
            current=KeyBundle(kid="gate4-test", secret=b"g4-test-secret-0123456789abcdef")
        ),
        enabled=enabled,
        quota_enabled=quota_enabled,
    )


async def load_corpus(conn: object, corpus: shapes.Corpus) -> None:
    await conn.execute(DDL)  # type: ignore[attr-defined]
    await conn.execute(  # type: ignore[attr-defined]
        "INSERT INTO skill_dictionary_version VALUES (1, 'active')"
    )
    await conn.execute(  # type: ignore[attr-defined]
        "INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status) "
        "VALUES (1, 1, 'current')"
    )
    rows = [
        (
            job_uuid(j.job_id),
            list(j.skill_ids),
            1,
            "current" if j.eligible else "stale",
            j.eligible,
            "open",
            True,
            j.sort_at,
        )
        for j in corpus.jobs
    ]
    await conn.executemany(  # type: ignore[attr-defined]
        "INSERT INTO job (id, skill_ids, skill_dict_version, skill_provenance_state,"
        " skill_match_eligible, status, is_canonical, sort_at)"
        " VALUES ($1::uuid, $2, $3, $4, $5, $6, $7, $8)",
        rows,
    )
    await conn.execute("ANALYZE job")  # type: ignore[attr-defined]
