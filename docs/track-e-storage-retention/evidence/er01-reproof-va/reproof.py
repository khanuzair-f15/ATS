"""E-R01 reservation-coverage re-proof on the final VA encoding schema.

File 30 section 5 procedure, executed 2026-12-09. Per engine:
fresh disposable DB at E explicit-revision head 0026 + C S11 skill
components + VA delta (skill_id_registry, job.skill_ids+GIN,
job_occurrence.skill_ids_enc bytea). Phases:
A. realized slope re-derivation at 10/100/1000/5000 postings with
   VA skill evidence at W1 density 8.494 and 5.911 (bulk SQL rows
   shaped like production persist; relation-size deltas).
B. concurrent proof: 6 workers x 5 batches x 100 postings through
   reserve_admission + ingest_listing + finalize; coverage =
   sum(plan.est_bytes) / realized relation growth; ledger ==
   budget counter; reconcile drift.
C. lock-timeout wave + E-R02 deferred-cap interplay: timeout
   writes zero new deferred rows (overflow counted); capped
   quota-deferred batch records exactly cap/1451 rows, overflow
   exactly-once across retry.
D. churn wave: 500 title updates; update-charge coverage vs
   realized churn growth.
Writes reproof_pg16.json / reproof_pg17.json next to this script.
Disposable local evidence; hosted not measured.
"""
import asyncio
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

os.environ.setdefault("JOBINDEX_SEARCH_CURSOR_SECRET", "test-secret")

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import FetchRun, Platform, Source
from jobindex.db.retention import (
    AdmissionFencedError,
    AdmissionConfig,
    AdmissionContext,
    DeferredReason,
    estimate_admission_bytes,
    finalize_admission,
    reconcile_storage_budget,
    record_deferred_posting,
    reserve_admission,
    tombstone_estimated_bytes,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

PORT = int(sys.argv[1])
ENGINE = sys.argv[2]  # pg16 | pg17
DB = "jobindex_er01_va_reproof"
URL = f"postgresql+asyncpg://postgres@127.0.0.1:{PORT}/{DB}"
OUT = Path(__file__).with_name(f"reproof_{ENGINE}.json")
MIB = 1024 * 1024
PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)
BIG_QUOTA = AdmissionConfig(source_quota_bytes_override=10**12)
CHARGE = 1451

# Deterministic skill-count patterns averaging the measured densities.
W1_PATTERN = [8, 9, 8, 9, 8, 9, 8, 9, 8, 9, 8, 9, 8, 9, 8, 9, 8, 9, 9, 8]  # 8.5
D5911_PATTERN = [6, 6, 6, 6, 6, 6, 6, 6, 5, 6]  # 5.9


def skill_ids_for(g: int, pattern: list[int]) -> list[int]:
    rng = random.Random(20261209 + g)
    return sorted(rng.sample(range(1, 6310), pattern[g % len(pattern)]))


async def sizes(factory) -> dict:
    async with factory() as s:
        row = (await s.execute(text(
            "SELECT pg_total_relation_size('job') j, "
            "pg_total_relation_size('job_occurrence') o, "
            "pg_total_relation_size('change_event') e, "
            "pg_total_relation_size('job_tombstone') tb, "
            "pg_total_relation_size('skill_id_registry') reg, "
            "pg_database_size(current_database()) db"
        ))).one()
        return {"job": int(row.j), "occurrence": int(row.o),
                "change_event": int(row.e), "tombstone": int(row.tb),
                "registry": int(row.reg), "db": int(row.db)}


def retained(d: dict) -> int:
    return d["job"] + d["occurrence"] + d["change_event"] + d["tombstone"]


async def vacuum(factory) -> None:
    async with factory() as s:
        conn = await s.connection(
            execution_options={"isolation_level": "AUTOCOMMIT"})
        await conn.execute(text("VACUUM ANALYZE job, job_occurrence, change_event"))


async def seed_source(factory, tag: str) -> tuple[UUID, UUID]:
    async with factory() as s:
        if await s.get(Platform, PLATFORM) is None:
            s.add(Platform(key=PLATFORM, display_name="Fake ATS", family="ats",
                           platform_class=PlatformClass.C1, wave="S3",
                           transport=TransportClass.API_JSON, auth_kind="none",
                           coverage_state="outstanding", coverage_reason="reproof",
                           notes="reproof"))
            await s.flush()
        src = Source(platform_key=PLATFORM, tenant_key=f"{tag}-{uuid4().hex[:8]}",
                     display_name="Reproof Co",
                     entry_url="https://jobs.fakeats.example/acme",
                     transport_class=TransportClass.API_JSON, connector=PLATFORM,
                     tenant_status=TenantStatus.VALIDATED, enabled=True)
        s.add(src)
        await s.flush()
        run = FetchRun(id=uuid4(), source_id=src.id, started_at=datetime.now(UTC),
                       worker_id="er01-reproof", listing_complete=True)
        s.add(run)
        await s.commit()
        return src.id, run.id


async def seed_dictionary(factory) -> None:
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
        await s.commit()


async def bulk_batch(factory, sid, run_id, start, n, prefix, pattern):
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO job (id, origin_source_id, origin_external_id, title, company, "
            "company_normalized, city_raw, region_raw, country_code, location_raw, "
            "content_hash, description_hash, status) "
            "SELECT gen_random_uuid(), :sid, :p || g, 'Senior Software Engineer ' || g, "
            "'Company ' || (g % 500), 'company ' || (g % 500), 'Austin', 'TX', 'US', "
            "'Austin, TX, US', decode(md5(g::text) || md5((g+7)::text), 'hex'), "
            "decode(md5((g+13)::text) || md5((g+17)::text), 'hex'), 'open' "
            "FROM generate_series(CAST(:a AS integer), CAST(:b AS integer)) AS g"),
            {"sid": sid, "p": prefix, "a": start, "b": start + n - 1})
        await s.execute(text(
            "INSERT INTO job_occurrence (id, job_id, source_id, external_id, source_url, "
            "apply_urls, title_as_posted, location_as_posted, fetch_run_id, last_seen_at, is_live) "
            "SELECT gen_random_uuid(), j.id, :sid, j.origin_external_id, "
            "'https://jobs.fakeats.example/acme/jobs/' || j.origin_external_id, "
            "ARRAY['https://jobs.fakeats.example/acme/jobs/' || j.origin_external_id || '/apply'], "
            "j.title, 'Austin, TX, US', :run, now(), true FROM job j "
            "WHERE j.origin_source_id = :sid AND j.origin_external_id LIKE :like "
            "AND NOT EXISTS (SELECT 1 FROM job_occurrence o2 WHERE o2.job_id = j.id)"),
            {"sid": sid, "run": run_id, "like": prefix + "%"})
        await s.execute(text(
            "INSERT INTO change_event (job_id, occurrence_id, fetch_run_id, field, old_value, new_value) "
            "SELECT o.job_id, o.id, :run, 'status', NULL, 'open' FROM job_occurrence o "
            "WHERE o.source_id = :sid AND o.external_id LIKE :like "
            "AND NOT EXISTS (SELECT 1 FROM change_event ce WHERE ce.occurrence_id = o.id)"),
            {"sid": sid, "run": run_id, "like": prefix + "%"})
        await s.commit()
    return  # skill evidence populated separately (populate_skills_range)


async def _reset_corpus(factory, sid) -> None:
    async with factory() as s:
        for stmt in (
            "DELETE FROM change_event WHERE job_id IN "
            "(SELECT id FROM job WHERE origin_source_id = :sid)",
            "DELETE FROM job_occurrence WHERE source_id = :sid",
            "DELETE FROM job WHERE origin_source_id = :sid",
        ):
            await s.execute(text(stmt), {"sid": sid})
        await s.commit()
    await vacuum_full(factory)


async def phase_a(factory) -> dict:
    """Two-corpus FULL-compacted slope re-derivation (C full-vs-base
    basis): base corpus (no skills) vs skill corpora at both VA
    densities; retained slope = VACUUM FULL relation delta / 5000.
    Raw (pre-FULL) slopes reported alongside."""
    out = {}
    est = estimate_admission_bytes(new_jobs=1, new_occurrences=1, deferred=0,
                                   accepted_count=1, config=AdmissionConfig())
    # Base corpus: insert-only shape steps + FULL retained slope.
    sid, run_id = await seed_source(factory, "a-base")
    base0 = await sizes(factory)
    done = 0
    shape = {}
    for target in (10, 100, 1000, 5000):
        await bulk_batch(factory, sid, run_id, done, target - done, "abase-", W1_PATTERN)
        done = target
        now = await sizes(factory)
        shape[str(target)] = round((retained(now) - retained(base0)) / target, 2)
    raw_base = await sizes(factory)
    await vacuum_full(factory)
    full_base = await sizes(factory)
    base_slope_retained = (retained(full_base) - retained(base0)) / 5000
    base_slope_raw = (retained(raw_base) - retained(base0)) / 5000
    out["base_no_skills"] = {
        "insert_shape_slopes": shape,
        "slope_raw_5000": round(base_slope_raw, 2),
        "slope_retained_full_5000": round(base_slope_retained, 2),
    }
    await _reset_corpus(factory, sid)
    for label, pattern, c_s1 in (("w1_8.494", W1_PATTERN, 188.42),
                                 ("d_5.911", D5911_PATTERN, 159.42)):
        sid, run_id = await seed_source(factory, f"a-{label}")
        base = await sizes(factory)
        await bulk_batch(factory, sid, run_id, 0, 5000, f"a{label}-", pattern)
        await populate_skills_range(factory, sid, 0, 5000, f"a{label}-", pattern)
        raw = await sizes(factory)
        await vacuum_full(factory)
        post = await sizes(factory)
        total_retained = (retained(post) - retained(base)) / 5000
        total_raw = (retained(raw) - retained(base)) / 5000
        skill_delta = total_retained - base_slope_retained
        out[label] = {
            "total_slope_raw": round(total_raw, 2),
            "total_slope_retained_full": round(total_retained, 2),
            "skill_delta_retained_b_per_job": round(skill_delta, 2),
            "c_measured_s1": c_s1,
            "skill_delta_vs_c_pct": round(100 * skill_delta / c_s1, 1),
            "estimate_per_posting": est,
            "coverage_retained": round(est / total_retained, 3),
            "coverage_raw": round(est / total_raw, 3),
            "coverage_vs_phase3_bulk_plus_va": round(est / (4927.488 + c_s1), 3),
            "coverage_vs_realpath_plus_va": round(est / (3911.7 + c_s1), 3),
        }
        await _reset_corpus(factory, sid)
    return out


class _Connector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, postings):
        self.postings = postings

    async def list_page(self, tenant, cursor=None):
        return ListingPage(postings=tuple(self.postings), is_last=True)

    async def fetch_detail(self, tenant, posting_):
        return posting_


def _posting(ext: str, title: str | None = None) -> RawPosting:
    return RawPosting(
        external_id=ext, title=title or f"{ext} specialist",
        source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{ext}/apply",),
        description_html="<p>Build things</p>", location_raw="Austin, TX, US",
        salary_raw="$120,000 - $150,000 per year",
        posted_at_raw="2026-12-01T10:00:00+00:00", company_raw="Acme Inc",
        employment_type_raw="Full-time", remote_raw=None, raw={"id": ext})


async def _ingest(factory, source_id, exts, config, worker="er01"):
    context = AdmissionContext(session_factory=factory, config=config,
                               worker_id=worker, approved_source_ids=[])
    async with factory() as session:
        source = await session.get(Source, source_id)
        result = await ingest_listing(
            session, source=source,
            connector=_Connector([_posting(e) for e in exts]),
            admission_context=context)
        await session.commit()
    return context, result


async def populate_skills(factory, sid, exts, g0, pattern):
    params = [{"ids": skill_ids_for(g0 + i, pattern), "ext": ext, "sid": sid}
              for i, ext in enumerate(exts)]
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


async def populate_skills_range(factory, sid, start, n, prefix, pattern):
    exts = [f"{prefix}{g}" for g in range(start, start + n)]
    await populate_skills(factory, sid, exts, start, pattern)


async def vacuum_full(factory) -> None:
    async with factory() as s:
        conn = await s.connection(
            execution_options={"isolation_level": "AUTOCOMMIT"})
        await conn.execute(text(
            "VACUUM FULL job, job_occurrence, change_event, job_tombstone"))


async def set_budget(factory, measured_bytes, measured_at=None):
    async with factory() as s:
        await s.execute(text(
            "UPDATE storage_budget_state SET measured_db_bytes = :m, "
            "measured_at = :at, reserved_bytes = 0, relation_bytes = '{}'::jsonb, "
            "drift_bytes = 0, drift_at = NULL, updated_at = now() WHERE id = 1"),
            {"m": measured_bytes, "at": measured_at or datetime.now(UTC)})
        await s.commit()


async def phase_b(factory) -> dict:
    # One source per worker: the E-R01 contention mechanism is the
    # global budget serializer (preserved); one-source complete
    # listings would stale other workers' eligible jobs mid-flight,
    # which production resolves via C's in-transaction provenance
    # hook (integration seam, recorded in file 34). Per-worker
    # sources + sequential eligibility clearing simulate that hook
    # without serializing the reservation proof.
    sids = []
    for w in range(6):
        sid, _ = await seed_source(factory, f"b{w}")
        sids.append(sid)
    await set_budget(factory, 10 * MIB)
    # Baseline reconcile: accounted baseline = actual DB size, so
    # post-phase drift measures accounting error, not seed error.
    for _attempt in range(12):
        try:
            await reconcile_storage_budget(factory, config=BIG_QUOTA)
            break
        except Exception:
            if _attempt == 11:
                raise
            await asyncio.sleep(2 * (_attempt + 1))
    base = await sizes(factory)
    est_total = 0

    timeouts = 0
    retries = 0
    finalize_timeouts = 0
    fenced_retries = 0

    async def worker(w: int):
        nonlocal est_total, timeouts, retries, finalize_timeouts, fenced_retries
        sid = sids[w]
        for b in range(5):
            exts = [f"b-w{w}-{b}-{i}" for i in range(100)]
            async with factory() as s:
                await s.execute(text(
                    "UPDATE job SET skill_match_eligible = false, "
                    "skill_provenance_state = 'stale' "
                    "WHERE origin_source_id = :sid AND skill_match_eligible"),
                    {"sid": sid})
                await s.commit()
            # Lock-timeout fail-closed batches write no reservation;
            # production retries on the next dispatch (eventual
            # admission). Retry bounded; count timeouts as evidence.
            for attempt in range(10):
                try:
                    context, result = await _ingest(factory, sid, exts, BIG_QUOTA,
                                                    worker=f"er01-{w}")
                except AdmissionFencedError:
                    # Reservation TTL (300 s) expired under load;
                    # production retries on next dispatch with a
                    # fresh reservation (fenced true-up wrote
                    # nothing). Count and retry.
                    fenced_retries += 1
                    retries += 1
                    await asyncio.sleep(1 + attempt)
                    continue
                plan = result.admission_plan
                if plan is not None and plan.reservation_id is not None:
                    break
                timeouts += 1
                retries += 1
                await asyncio.sleep(1 + attempt)
            else:
                raise RuntimeError(f"worker {w} batch {b}: no reservation after retries")
            # Fenced true-up is idempotent; lock-timeout under
            # contention retries (production: TTL/reconcile sweep
            # is the backstop, recorded as finalize_timeouts).
            for f_attempt in range(10):
                try:
                    await finalize_admission(context, plan, committed=True)
                    break
                except Exception:
                    finalize_timeouts += 1
                    if f_attempt == 9:
                        raise
                    await asyncio.sleep(1 + f_attempt)
            est_total += plan.est_bytes
            await populate_skills(factory, sid, exts, w * 1000 + b * 100, W1_PATTERN)

    await asyncio.gather(*(worker(w) for w in range(6)))
    now = await sizes(factory)
    growth = retained(now) - retained(base)
    async with factory() as s:
        reserved = int((await s.execute(text(
            "SELECT reserved_bytes FROM storage_budget_state WHERE id = 1"))).scalar_one())
        active = int((await s.execute(text(
            "SELECT count(*) FROM storage_admission_reservation "
            "WHERE state = 'active'"))).scalar_one())
        jobs = int((await s.execute(text(
            "SELECT count(*) FROM job WHERE origin_source_id = ANY(:sids)"),
            {"sids": sids})).scalar_one())
    rec = None
    rec_attempts = 0
    lock_diag = []
    for attempt in range(12):
        rec_attempts += 1
        try:
            rec = await reconcile_storage_budget(factory, config=BIG_QUOTA)
            break
        except Exception as exc:
            async with factory() as s:
                rows = (await s.execute(text(
                    "SELECT pid, wait_event_type, wait_event, state, "
                    "left(query, 120) AS q FROM pg_stat_activity "
                    "WHERE datname = current_database() AND pid <> pg_backend_pid() "
                    "AND state <> 'idle'"))).all()
                lock_diag.append({
                    "attempt": attempt, "error": type(exc).__name__,
                    "active": [dict(r._mapping) for r in rows]})
            if attempt == 11:
                raise
            await asyncio.sleep(2 * (attempt + 1))
    # Retained (FULL-compacted) growth after reconcile, so the
    # drift measurement above is not contaminated by compaction.
    await vacuum_full(factory)
    post = await sizes(factory)
    growth_retained = retained(post) - retained(base)
    return {
        "workers": 6, "batches_per_worker": 5, "batch_size": 100,
        "jobs_admitted": jobs,
        "sum_est_bytes": est_total,
        "realized_retained_growth": growth,
        "coverage_raw": round(est_total / growth, 3) if growth else None,
        "realized_retained_growth_full": growth_retained,
        "coverage_retained": round(est_total / growth_retained, 3) if growth_retained else None,
        "lock_timeout_batches": timeouts,
        "finalize_timeouts": finalize_timeouts,
        "fenced_retries": fenced_retries,
        "retries": retries,
        "reserved_counter_after_finalize": reserved,
        "active_reservations_after_finalize": active,
        "reconcile_attempts": rec_attempts,
        "reconcile_lock_diag": lock_diag,
        "reconcile_drift_bytes": rec.drift_bytes,
        "counter_disagreement_bytes": rec.counter_disagreement_bytes,
        "reserved_after_bytes": rec.reserved_after_bytes,
        "accounted_before_bytes": rec.accounted_before_bytes,
        "measured_db_bytes": rec.measured_db_bytes,
        "drift_within_1mib": abs(rec.drift_bytes) <= MIB if hasattr(rec, "drift_bytes") else None,
    }


async def phase_c(factory) -> dict:
    sid, _ = await seed_source(factory, "c")
    out = {}
    # Seed one active deferred row via stale accounting.
    stale = datetime.now(UTC) - timedelta(seconds=1000)
    await set_budget(factory, 10 * MIB, stale)
    _sctx, seeded = await _ingest(factory, sid, ["known"], BIG_QUOTA)
    await finalize_admission(_sctx, seeded.admission_plan, committed=True)
    out["seeded_deferred"] = seeded.admission_deferred
    # Timeout wave: hold budget-row lock; reserve must fail closed.
    await set_budget(factory, 10 * MIB)
    context = AdmissionContext(session_factory=factory, config=BIG_QUOTA,
                               worker_id="er01", approved_source_ids=[])
    async with factory() as holder:
        await holder.execute(text(
            "SELECT id FROM storage_budget_state WHERE id = 1 FOR UPDATE"))
        plan = await reserve_admission(
            context, source_id=sid, fetch_run_id=None,
            external_ids=["known", "brand1", "brand2"])
        await holder.rollback()
    out["timeout_reservation_id"] = plan.reservation_id
    out["timeout_brand_overflow"] = [plan.decisions[e].overflow for e in ("brand1", "brand2")]
    unknown = plan.decision_for("unknown-x", is_existing=False)
    out["timeout_unknown_overflow"] = unknown.overflow
    now = datetime.now(UTC)
    async with factory() as s:
        for ext in ("brand1", "unknown-x", "known"):
            await record_deferred_posting(
                s, plan=plan, external_id=ext,
                content_hash=hashlib.sha256(ext.encode()).digest(),
                description_hash=None, fetch_run_id=None, now=now)
        await s.commit()
    async with factory() as s:
        rows = (await s.execute(text(
            "SELECT origin_external_id FROM job_tombstone "
            "WHERE origin_source_id = :sid AND kind = 'quota_deferred'"),
            {"sid": sid})).all()
    out["deferred_rows_after_timeout"] = sorted(r.origin_external_id for r in rows)
    # E-R02 cap interplay: cap = 3 charges; quota-defer 10 fresh ids.
    capped = AdmissionConfig(source_quota_bytes_override=1,
                             deferred_record_cap_bytes=CHARGE * 3)
    await set_budget(factory, 10 * MIB)
    sid2, _ = await seed_source(factory, "c2")
    _c1, res1 = await _ingest(factory, sid2, [f"cap-{i}" for i in range(10)], capped)
    await finalize_admission(_c1, res1.admission_plan, committed=True)
    async with factory() as s:
        n1 = int((await s.execute(text(
            "SELECT count(*) FROM job_tombstone WHERE origin_source_id = :sid "
            "AND kind = 'quota_deferred'"), {"sid": sid2})).scalar_one())
        est1 = int((await s.execute(text(
            "SELECT COALESCE(sum(estimated_bytes),0) FROM job_tombstone "
            "WHERE origin_source_id = :sid AND kind = 'quota_deferred'"),
            {"sid": sid2})).scalar_one()) if False else None
    out["cap_rows_recorded"] = n1
    out["cap_plan_overflow"] = res1.admission_plan.deferred_overflow if res1.admission_plan else None
    out["cap_deferred_admission_count"] = res1.admission_deferred
    # Retry same batch: overflow must not double-count rows.
    _c2, res2 = await _ingest(factory, sid2, [f"cap-{i}" for i in range(10)], capped)
    await finalize_admission(_c2, res2.admission_plan, committed=True)
    async with factory() as s:
        n2 = int((await s.execute(text(
            "SELECT count(*) FROM job_tombstone WHERE origin_source_id = :sid "
            "AND kind = 'quota_deferred'"), {"sid": sid2})).scalar_one())
    out["cap_rows_after_retry"] = n2
    out["cap_retry_overflow"] = res2.admission_plan.deferred_overflow if res2.admission_plan else None
    return out


async def phase_d(factory) -> dict:
    sid, _ = await seed_source(factory, "d")
    await set_budget(factory, 10 * MIB)
    exts = [f"d-{i}" for i in range(500)]
    _tctx, _tres = await _ingest(factory, sid, exts, BIG_QUOTA)
    await finalize_admission(_tctx, _tres.admission_plan, committed=True)
    await populate_skills(factory, sid, exts, 5000, W1_PATTERN)
    await vacuum(factory)
    base = await sizes(factory)
    # Churn: title changes on all 500 (2 events/update modelled).
    context = AdmissionContext(session_factory=factory, config=BIG_QUOTA,
                               worker_id="er01", approved_source_ids=[])
    async with factory() as session:
        source = await session.get(Source, sid)
        result = await ingest_listing(
            session, source=source,
            connector=_Connector([_posting(e, title=f"{e} senior specialist v2")
                                  for e in exts]),
            admission_context=context)
        await session.commit()
    if result.admission_plan is not None:
        await finalize_admission(context, result.admission_plan, committed=True)
    raw = await sizes(factory)
    await vacuum(factory)
    post = await sizes(factory)
    update_charge = estimate_admission_bytes(
        new_jobs=0, new_occurrences=0, deferred=0, accepted_count=1,
        config=AdmissionConfig())
    growth_raw = retained(raw) - retained(base)
    growth_post = retained(post) - retained(base)
    return {
        "updates": 500,
        "update_charge_per_job": update_charge,
        "growth_raw": growth_raw,
        "growth_post_vacuum": growth_post,
        "coverage_raw": round(update_charge * 500 / growth_raw, 3) if growth_raw > 0 else None,
        "coverage_post_vacuum": round(update_charge * 500 / growth_post, 3) if growth_post > 0 else None,
    }


async def main() -> None:
    engine = create_async_engine(URL, pool_pre_ping=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        ver = (await s.execute(text("SELECT version()"))).scalar_one()
        rev = (await s.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
        load = os.getloadavg()
    await seed_dictionary(factory)
    reg = await sizes(factory)
    result = {
        "engine": ENGINE, "server_version": ver, "alembic_revision": rev,
        "loadavg_at_start": load,
        "registry_relation_bytes_6309_rows": reg["registry"],
    }

    def flush() -> None:
        OUT.write_text(json.dumps(result, indent=2, default=str))

    for key, fn in (("phase_a_slopes", phase_a),
                    ("phase_b_concurrent", phase_b),
                    ("phase_c_timeout_cap", phase_c),
                    ("phase_d_churn", phase_d)):
        result[key] = await fn(factory)
        flush()
        print(f"{key} done", flush=True)
    print(json.dumps(result, indent=2, default=str))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
