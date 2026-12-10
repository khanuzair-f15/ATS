"""Measure per-job transient (dead-tuple) bytes of VA skill
population and stale transitions on the final VA schema.

Usage: measure_transient.py <port>. Fresh setup DB expected
(setup.py). Uses reproof.py's exact seed/bulk/populate shapes:
bulk-insert 2000 jobs+occurrences+events, measure; populate VA
skill evidence via UPDATEs (production extraction shape), measure
raw + post-VACUUM-FULL; stale all 2000 (eligibility cleared
first, hook shape), measure raw.
"""
import asyncio
import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
from jobindex.db.models import FetchRun, Platform, Source

PORT = int(sys.argv[1])
DB = "jobindex_er01_va_reproof"
PLATFORM = "fakeats"
W1_PATTERN = [8, 9] * 50
N = 2000


def skill_ids_for(g: int, pattern) -> list[int]:
    k = pattern[g % len(pattern)]
    return sorted(random.Random(20261209 + g).sample(range(1, 6310), k))


async def sizes(factory) -> dict:
    async with factory() as s:
        rows = (await s.execute(text(
            "SELECT relname, pg_total_relation_size(oid) AS b FROM pg_class "
            "WHERE relname IN ('job','job_occurrence','change_event','job_tombstone') "
            "AND relkind='r'"))).all()
        return {r.relname: int(r.b) for r in rows}


def retained(d: dict) -> int:
    return sum(d.values())


async def vacuum(factory, full=False) -> None:
    async with factory() as s:
        conn = await s.connection(
            execution_options={"isolation_level": "AUTOCOMMIT"})
        await conn.execute(text(
            ("VACUUM FULL " if full else "VACUUM ")
            + "job, job_occurrence, change_event, job_tombstone"))


async def main() -> None:
    engine = create_async_engine(
        f"postgresql+asyncpg://postgres@127.0.0.1:{PORT}/{DB}", poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO skill_dictionary_version (dict_version, status, "
            "normalization_version, build_manifest_sha256, artifact_sha256, "
            "id_registry_sha256, artifact_format_version, skill_count, alias_count, "
            "mapping_count, pending_alias_count, gate_q1_count, gate_q6_count) "
            "VALUES (1, 'building', 1, repeat('a',64), repeat('b',64), "
            "repeat('c',64), 1, 6309, 32576, 6309, 0, 0, 0)"))
        await s.execute(text(
            "INSERT INTO skill_id_registry (skill_id, introduced_in) "
            "SELECT g, 1 FROM generate_series(1, 6309) g"))
        if await s.get(Platform, PLATFORM) is None:
            s.add(Platform(key=PLATFORM, display_name="Fake ATS", family="ats",
                           platform_class=PlatformClass.C1, wave="S3",
                           transport=TransportClass.API_JSON, auth_kind="none",
                           coverage_state="outstanding", coverage_reason="reproof",
                           notes="reproof"))
            await s.flush()
        src = Source(platform_key=PLATFORM, tenant_key=f"transient-{uuid4().hex[:8]}",
                     display_name="Reproof Co",
                     entry_url="https://jobs.fakeats.example/acme",
                     transport_class=TransportClass.API_JSON, connector=PLATFORM,
                     tenant_status=TenantStatus.VALIDATED, enabled=True)
        s.add(src)
        await s.flush()
        run = FetchRun(id=uuid4(), source_id=src.id, started_at=datetime.now(UTC),
                       worker_id="er01-transient", listing_complete=True)
        s.add(run)
        await s.commit()
        sid, run_id = src.id, run.id
    base = await sizes(factory)
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO job (id, origin_source_id, origin_external_id, title, company, "
            "company_normalized, city_raw, region_raw, country_code, location_raw, "
            "content_hash, description_hash, status) "
            "SELECT gen_random_uuid(), :sid, 't-' || g, 'Senior Software Engineer ' || g, "
            "'Company ' || (g % 500), 'company ' || (g % 500), 'Austin', 'TX', 'US', "
            "'Austin, TX, US', decode(md5(g::text) || md5((g+7)::text), 'hex'), "
            "decode(md5((g+13)::text) || md5((g+17)::text), 'hex'), 'open' "
            "FROM generate_series(0, :n - 1) AS g"), {"sid": sid, "n": N})
        await s.execute(text(
            "INSERT INTO job_occurrence (id, job_id, source_id, external_id, source_url, "
            "apply_urls, title_as_posted, location_as_posted, fetch_run_id, last_seen_at, is_live) "
            "SELECT gen_random_uuid(), j.id, :sid, j.origin_external_id, "
            "'https://jobs.fakeats.example/acme/jobs/' || j.origin_external_id, "
            "ARRAY['https://jobs.fakeats.example/acme/jobs/' || j.origin_external_id || '/apply'], "
            "j.title, 'Austin, TX, US', :run, now(), true FROM job j "
            "WHERE j.origin_source_id = :sid"), {"sid": sid, "run": run_id})
        await s.execute(text(
            "INSERT INTO change_event (job_id, occurrence_id, fetch_run_id, field, old_value, new_value) "
            "SELECT o.job_id, o.id, :run, 'status', NULL, 'open' FROM job_occurrence o "
            "WHERE o.source_id = :sid"), {"sid": sid, "run": run_id})
        await s.commit()
    after_insert = await sizes(factory)
    params = [{"ids": skill_ids_for(g, W1_PATTERN), "ext": f"t-{g}", "sid": sid}
              for g in range(N)]
    async with factory() as s:
        await s.execute(text(
            "UPDATE job_occurrence SET skill_ids_enc = skill_ids_enc_encode(:ids), "
            "skill_extraction_state = 'success', skill_dict_version = 1, "
            "skill_description_hash = decode(md5(:ext), 'hex') "
            "WHERE source_id = :sid AND external_id = :ext"), params)
        await s.execute(text(
            "UPDATE job SET skill_ids = :ids, skill_dict_version = 1, "
            "skill_provenance_state = 'current', skill_provenance_epoch = 1, "
            "skill_input_fingerprint = decode(md5(:ext), 'hex'), "
            "skill_match_eligible = true "
            "WHERE origin_source_id = :sid AND origin_external_id = :ext"), params)
        await s.commit()
    after_skill_raw = await sizes(factory)
    await vacuum(factory, full=True)
    after_skill_full = await sizes(factory)
    async with factory() as s:
        await s.execute(text(
            "UPDATE job SET skill_match_eligible = false, "
            "skill_provenance_state = 'stale' WHERE origin_source_id = :sid"),
            {"sid": sid})
        await s.execute(text(
            "UPDATE job SET status = 'stale', stale_since_at = now() "
            "WHERE origin_source_id = :sid"), {"sid": sid})
        await s.commit()
    after_stale_raw = await sizes(factory)
    insert_raw = (retained(after_insert) - retained(base)) / N
    skill_raw = (retained(after_skill_raw) - retained(after_insert)) / N
    skill_retained = ((retained(after_skill_full) - retained(base))
                      - (retained(after_insert) - retained(base))) / N
    out = {
        "n": N,
        "insert_raw_b_per_job": round(insert_raw, 2),
        "skill_population_raw_b_per_job": round(skill_raw, 2),
        "skill_population_retained_full_b_per_job": round(skill_retained, 2),
        "skill_transient_dead_b_per_job": round(skill_raw - skill_retained, 2),
        "stale_transition_raw_b_per_job": round(
            (retained(after_stale_raw) - retained(after_skill_full)) / N, 2),
        "sizes": {"base": base, "insert": after_insert,
                  "skill_raw": after_skill_raw, "skill_full": after_skill_full,
                  "stale_raw": after_stale_raw},
    }
    Path(__file__).with_name(f"transient_pg{PORT}.json").write_text(
        json.dumps(out, indent=2))
    print(json.dumps({k: v for k, v in out.items() if k != "sizes"}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
