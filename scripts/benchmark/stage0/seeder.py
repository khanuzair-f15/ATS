"""Deterministic Stage 0 seeder (10K rehearsal scale, WS5 §7 shape).

Reuses the S4-D generator's distributions, controls and safety posture
at a smaller job count, with deterministic UUIDv5 identities so two
seeds of the same manifest produce the same dataset identity hash.
Adds one unpublished leak-probe job (open, canonical, live occurrence
on a restricted source, near-newest) that validators must prove absent
from every public response.

Fail-closed: runs only with JOBINDEX_BENCHMARK_DATABASE=disposable,
a loopback host, a stage0_* database name and a Stage 0 port
(55441/55442). Never targets staging, production or sibling clusters.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import asyncpg

from scripts.benchmark.config import (
    APPROVED_BENCHMARK_SOURCES,
    GREENHOUSE_BENCHMARK_SOURCES,
    PRIMARY_SOURCE_KEY,
    SECONDARY_PLATFORM_SOURCE_KEY,
    BenchmarkSource,
    native_postgres_dsn,
)
from scripts.benchmark.generate_dataset import (
    BENCHMARK_APPLY_URL_PREFIXES,
    COMPANIES,
    EMPLOYMENT_TYPE_DISTRIBUTION,
    IS_CANONICAL_DISTRIBUTION,
    JOB_TITLES,
    LOCATION_DISTRIBUTION,
    LOCATIONS,
    OCCURRENCES_PER_JOB_DISTRIBUTION,
    PLATFORM_WEIGHTS,
    POSTING_WINDOW_DAYS,
    REMOTE_DISTRIBUTION,
    SALARY_DISTRIBUTION,
    STATUS_DISTRIBUTION,
    ensure_source,
    gen_apply_url,
    gen_content_hash,
    gen_external_id,
    gen_location_raw,
    gen_source_url,
    provision_search_reader,
    random_weighted_from,
)
from scripts.benchmark.stage0.identity import (
    STAGE0_SEED,
    STAGE0_TARGET_JOBS,
    build_manifest,
    compute_identity,
)

# Assigned Stage 0 ports 55441/55442 were occupied by sibling WS-A
# clusters at rehearsal time; 55445/55448 are the recorded alternates.
STAGE0_PORTS = frozenset({55441, 55442, 55445, 55448})
_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "jobindex-stage0-benchmark")
BATCH = 10_000
LEAK_PROBE_TITLE = "Leakprobe Unpublished Role"
LEAK_PROBE_COMPANY = "Leakprobe Corp"


def deterministic_uuid(kind: str, key: object, seed: int = STAGE0_SEED) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, f"stage0:{seed}:{kind}:{key}")


def _guard(admin_url: str) -> None:
    if os.environ.get("JOBINDEX_BENCHMARK_DATABASE", "") != "disposable":
        print("ABORT: JOBINDEX_BENCHMARK_DATABASE must be 'disposable'.", file=sys.stderr)
        sys.exit(2)
    parsed = urlparse(admin_url)
    host = (parsed.hostname or "").lower()
    database = parsed.path.lstrip("/").rstrip("/")
    if host not in ("localhost", "127.0.0.1", "::1"):
        print(f"ABORT: host {host!r} is not loopback.", file=sys.stderr)
        sys.exit(2)
    if not database.startswith("stage0_"):
        print(f"ABORT: database {database!r} must start with 'stage0_'.", file=sys.stderr)
        sys.exit(2)
    if parsed.port not in STAGE0_PORTS:
        print(f"ABORT: port {parsed.port} is not a Stage 0 port {sorted(STAGE0_PORTS)}.",
              file=sys.stderr)
        sys.exit(2)
    if "supabase" in host:
        print("ABORT: Supabase hosts are not permitted.", file=sys.stderr)
        sys.exit(2)


async def seed(*, target_jobs: int, seed_value: int) -> dict[str, Any]:
    """Seed a fresh disposable database; returns the frozen manifest."""
    admin_url = os.environ.get("JOBINDEX_DATABASE_URL", "")
    if not admin_url:
        print("ABORT: JOBINDEX_DATABASE_URL is required.", file=sys.stderr)
        sys.exit(2)
    _guard(admin_url)
    rng = random.Random(seed_value)  # noqa: S311
    conn = await asyncpg.connect(native_postgres_dsn(admin_url))
    transaction = conn.transaction()
    await transaction.start()
    committed = False
    try:
        existing = await conn.fetchval("SELECT count(*) FROM job")
        if existing:
            print(f"ABORT: database already has {existing} jobs; fresh DB required.",
                  file=sys.stderr)
            sys.exit(3)
        await provision_search_reader(conn)
        platform_count = await conn.fetchval("SELECT count(*) FROM platform")
        if platform_count not in (78, 79):
            print(f"ABORT: platform count {platform_count}, expected 78 or 79.",
                  file=sys.stderr)
            sys.exit(3)
        platform_rows = await conn.fetch("SELECT key FROM platform ORDER BY key")
        platform_keys = [r["key"] for r in platform_rows]
        bench_platforms = [k for k in PLATFORM_WEIGHTS if k in platform_keys] or platform_keys[:6]
        missing = sorted({s.platform_key for s in APPROVED_BENCHMARK_SOURCES} - set(platform_keys))
        if missing:
            print(f"ABORT: approved platforms missing: {missing}", file=sys.stderr)
            sys.exit(3)

        def source_row(spec: BenchmarkSource) -> dict[str, Any]:
            return {
                "id": deterministic_uuid("source", spec.source_key, seed_value),
                "platform_key": spec.platform_key,
                "tenant_key": spec.tenant_key,
                "display_name": spec.display_name,
                "entry_url": spec.entry_url,
                "source_key": spec.source_key,
                "apply_host": spec.apply_host,
                "apply_path_prefix": spec.apply_path_prefix,
                "source_url": spec.source_url(True, "board") + "/",
                "approved": True,
            }

        sources: list[dict[str, Any]] = []
        approved_sources: list[dict[str, Any]] = []
        for spec in APPROVED_BENCHMARK_SOURCES:
            row = source_row(spec)
            sources.append(row)
            approved_sources.append(row)
            await ensure_source(
                conn, source_id=row["id"], platform_key=row["platform_key"],
                tenant_key=row["tenant_key"], display_name=row["display_name"],
                entry_url=row["entry_url"],
            )
        source_index = 0
        for platform_key in bench_platforms:
            for _ in range(25):
                source_index += 1
                tenant_key = f"tenant-{platform_key}-{source_index:04d}"
                entry_url = f"https://boards.{platform_key}.example/{tenant_key}"
                row = {
                    "id": deterministic_uuid("source", f"{platform_key}-{tenant_key}", seed_value),
                    "platform_key": platform_key,
                    "tenant_key": tenant_key,
                    "display_name": f"{platform_key.title()} Tenant {source_index}",
                    "entry_url": entry_url,
                    "source_key": f"{platform_key}-{tenant_key}",
                    "apply_host": f"boards.{platform_key}.example",
                    "apply_path_prefix": f"/{tenant_key}/jobs/",
                    "source_url": entry_url + "/",
                    "approved": False,
                }
                sources.append(row)
                await ensure_source(
                    conn, source_id=row["id"], platform_key=platform_key,
                    tenant_key=tenant_key, display_name=row["display_name"],
                    entry_url=entry_url,
                )
        approved_source = approved_sources[0]
        restricted_sources = [s for s in sources if not s["approved"]] or sources[:1]
        sources_by_key = {s["source_key"]: s for s in sources}
        primary = sources_by_key[PRIMARY_SOURCE_KEY]
        lever = sources_by_key[SECONDARY_PLATFORM_SOURCE_KEY]
        leak_source = restricted_sources[0]

        now = datetime(2026, 11, 28, 0, 0, 0, tzinfo=UTC)
        posted_start = now - timedelta(days=POSTING_WINDOW_DAYS)

        def control_job(
            *, source: dict[str, Any], title: str, company: str, minutes_ago: int,
            occurrences: list[tuple[dict[str, Any], bool, bool]],
        ) -> dict[str, Any]:
            return {
                "source": source, "title": title, "company": company,
                "company_normalized": company.lower(), "loc": LOCATIONS[0],
                "remote_status": "hybrid", "employment_type": "full_time",
                "salary_min": Decimal("85000.00"),
                "posted_at": now - timedelta(minutes=minutes_ago),
                "occurrences": occurrences,
            }

        controls = [
            control_job(source=primary, title="Invalid URL Control",
                        company="Invalid URL Corp", minutes_ago=0,
                        occurrences=[(primary, False, True)]),
            control_job(source=leak_source, title=LEAK_PROBE_TITLE,
                        company=LEAK_PROBE_COMPANY, minutes_ago=5,
                        occurrences=[(leak_source, True, True)]),
            control_job(source=primary, title="Benchmark Multi Source Control",
                        company="Benchmark Control Corp", minutes_ago=60,
                        occurrences=[(primary, True, True), (lever, True, True)]),
            control_job(source=primary, title="Engineer Combined Control",
                        company="Acme Corp", minutes_ago=120,
                        occurrences=[(primary, True, True)]),
            control_job(source=primary, title="Niche Role 001",
                        company="Acme Corp", minutes_ago=180,
                        occurrences=[(primary, True, True)]),
            control_job(source=lever, title="Software Engineer",
                        company="Acme Corp", minutes_ago=240,
                        occurrences=[(lever, True, True), (primary, True, True)]),
        ]
        controls.extend(
            control_job(source=sources_by_key[s.source_key], title="Software Engineer",
                        company="Acme Corp", minutes_ago=300 + 60 * index,
                        occurrences=[(sources_by_key[s.source_key], True, True)])
            for index, s in enumerate(GREENHOUSE_BENCHMARK_SOURCES[1:])
        )

        job_rows: list[tuple] = []
        occurrence_rows: list[tuple] = []
        cluster_rows: list[tuple] = []
        cluster_assignments: list[tuple[uuid.UUID, uuid.UUID | None, uuid.UUID | None]] = []
        canonical_by_cluster: dict[uuid.UUID, uuid.UUID] = {}
        publicly_eligible_count = 0
        distributions: dict[str, Counter[str]] = {
            name: Counter() for name in (
                "titles", "companies", "status", "canonical", "occurrences_per_job",
                "source_attribution", "application_urls",
            )
        }

        async def flush_jobs() -> None:
            nonlocal job_rows
            if not job_rows:
                return
            await conn.copy_records_to_table(
                "job", records=job_rows,
                columns=(
                    "id", "origin_source_id", "origin_external_id", "title", "company",
                    "company_normalized", "content_hash", "description_hash",
                    "city_raw", "region_raw", "country_code", "location_raw",
                    "remote_status", "employment_type", "salary_min", "salary_max",
                    "salary_currency", "salary_period", "salary_is_estimated",
                    "posted_at", "first_seen_at", "status", "stale_since_at",
                    "cluster_id", "is_canonical", "merged_into_job_id",
                    "closure_evidence_kind", "closure_evidence_at",
                ),
            )
            job_rows = []

        async def flush_occurrences() -> None:
            nonlocal occurrence_rows
            if not occurrence_rows:
                return
            await conn.copy_records_to_table(
                "job_occurrence", records=occurrence_rows,
                columns=(
                    "id", "job_id", "source_id", "external_id", "source_url",
                    "apply_urls", "title_as_posted", "location_as_posted",
                    "first_seen_at", "last_seen_at", "is_live",
                ),
            )
            occurrence_rows = []

        async def flush_clusters() -> None:
            nonlocal cluster_rows
            if not cluster_rows:
                return
            await conn.copy_records_to_table(
                "job_cluster", records=cluster_rows,
                columns=("id", "canonical_job_id", "dedup_version"),
            )
            cluster_rows = []

        control_ids: dict[str, str] = {}
        for job_index in range(target_jobs):
            jid = deterministic_uuid("job", job_index, seed_value)
            control = controls[job_index] if job_index < len(controls) else None
            if control is not None:
                source = control["source"]
                if job_index == 0:
                    control_ids["invalid_url_job_id"] = str(jid)
                if job_index == 1:
                    control_ids["leak_probe_job_id"] = str(jid)
                if job_index == 2:
                    control_ids["multi_source_job_id"] = str(jid)
            elif rng.random() < 0.75:
                source = approved_source
            else:
                source = rng.choice(restricted_sources)
            source_id = source["id"]
            source_key = source["source_key"]
            source_approved = source["approved"]

            if control is not None:
                company = control["company"]
                company_normalized = control["company_normalized"]
                title = control["title"]
                loc = control["loc"]
                remote_status = control["remote_status"]
                employment_type = control["employment_type"]
                salary_min: Decimal | None = control["salary_min"]
                salary_currency: str | None = "USD"
                salary_period = "year"
                salary_is_estimated = False
                status = "open"
                is_canonical = True
                posted_at = control["posted_at"]
            else:
                company = random_weighted_from(COMPANIES, rng)
                company_normalized = company.lower()
                title = random_weighted_from(JOB_TITLES, rng)
                loc = random_weighted_from(LOCATION_DISTRIBUTION, rng)
                remote_status = random_weighted_from(REMOTE_DISTRIBUTION, rng)
                employment_type = random_weighted_from(EMPLOYMENT_TYPE_DISTRIBUTION, rng)
                (salary_is_estimated, _has_min, salary_min_val, salary_currency,
                 salary_period) = random_weighted_from(SALARY_DISTRIBUTION, rng)
                salary_min = (
                    Decimal(str(salary_min_val)).quantize(Decimal("0.01"))
                    if salary_min_val is not None else None
                )
                status = random_weighted_from(STATUS_DISTRIBUTION, rng)
                is_canonical = random_weighted_from(IS_CANONICAL_DISTRIBUTION, rng)
                days_back = min(int(rng.expovariate(1.0 / 30.0)), POSTING_WINDOW_DAYS - 1)
                posted_at = posted_start + timedelta(
                    days=days_back, hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
                )
            city_raw, region_raw, country_code, _country_name = loc
            location_raw = gen_location_raw(loc)

            stale_since_at = None
            closure_evidence_kind = None
            closure_evidence_at = None
            if status == "stale":
                stale_since_at = posted_at - timedelta(days=rng.randint(1, 10))
            if status == "closed":
                closure_evidence_kind = "manual"
                closure_evidence_at = posted_at

            cluster_id: uuid.UUID | None = None
            merged_into_job_id: uuid.UUID | None = None
            if is_canonical and rng.random() < 0.15:
                cluster_id = deterministic_uuid("cluster", job_index, seed_value)
                canonical_by_cluster[cluster_id] = jid
                cluster_rows.append((cluster_id, jid, "v1"))
                cluster_assignments.append((jid, cluster_id, None))
            elif not is_canonical and canonical_by_cluster and rng.random() < 0.5:
                cluster_id = rng.choice(tuple(canonical_by_cluster))
                merged_into_job_id = canonical_by_cluster[cluster_id]
                cluster_assignments.append((jid, cluster_id, merged_into_job_id))

            origin_external_id = gen_external_id(rng, source_key, job_index)
            content_hash = gen_content_hash(jid, source_id, origin_external_id)
            job_rows.append((
                jid, source_id, origin_external_id, title, company, company_normalized,
                content_hash, None, city_raw, region_raw, country_code, location_raw,
                remote_status, employment_type, salary_min, None, salary_currency,
                salary_period, salary_is_estimated, posted_at,
                posted_at + timedelta(hours=1), status, stale_since_at,
                None, is_canonical, None, closure_evidence_kind, closure_evidence_at,
            ))
            if len(job_rows) >= BATCH:
                await flush_jobs()

            distributions["titles"][title] += 1
            distributions["companies"][company] += 1
            distributions["status"][status] += 1
            distributions["canonical"]["canonical" if is_canonical else "non_canonical"] += 1
            distributions["source_attribution"][
                "approved_origin" if source_approved else "restricted_origin"
            ] += 1

            if control is not None:
                occurrence_specs: list[tuple[dict[str, Any], bool | None, bool | None]] = list(
                    control["occurrences"]
                )
            else:
                occ_count = random_weighted_from(OCCURRENCES_PER_JOB_DISTRIBUTION, rng)
                occurrence_specs = []
                for occ_i in range(occ_count):
                    if occ_i > 0 and rng.random() < 0.30 and approved_sources:
                        occ_source = rng.choice(
                            [s for s in approved_sources if s["id"] != source_id]
                            or approved_sources
                        )
                    else:
                        occ_source = source
                    occurrence_specs.append((occ_source, None, None))
            distributions["occurrences_per_job"][str(len(occurrence_specs))] += 1

            job_publicly_eligible = False
            for occ_i, (occ_source, forced_url_valid, forced_live) in enumerate(occurrence_specs):
                oid = deterministic_uuid("occurrence", f"{job_index}:{occ_i}", seed_value)
                occ_source_id = occ_source["id"]
                occ_source_key = occ_source["source_key"]
                if forced_live is not None:
                    is_live = forced_live
                elif status == "open":
                    is_live = (occ_i == 0) or (rng.random() < 0.90)
                else:
                    is_live = False
                if forced_url_valid is not None:
                    apply_url_valid = forced_url_valid
                else:
                    apply_url_valid = occ_source["approved"] and rng.random() < 0.85
                external_id = gen_external_id(rng, occ_source_key, job_index * 100 + occ_i)
                apply_url = gen_apply_url(apply_url_valid, rng, external_id, occ_source)
                apply_urls = [apply_url] if apply_url else []
                source_url = gen_source_url(occ_source["approved"], occ_source)
                distributions["application_urls"][
                    "policy_valid" if apply_url_valid and occ_source["approved"] else "rejected"
                ] += 1
                first_seen = posted_at + timedelta(hours=rng.randint(0, 72))
                last_seen = first_seen + timedelta(days=rng.randint(0, 14))
                occurrence_rows.append((
                    oid, jid, occ_source_id, external_id, source_url, apply_urls,
                    title, location_raw, first_seen, last_seen, is_live,
                ))
                if len(occurrence_rows) >= BATCH:
                    await flush_jobs()
                    await flush_occurrences()
                if (
                    status == "open" and is_canonical and source_approved
                    and is_live and apply_url_valid and occ_source["approved"]
                ):
                    job_publicly_eligible = True
            if job_publicly_eligible:
                publicly_eligible_count += 1

        await flush_jobs()
        await flush_occurrences()
        await flush_clusters()
        for offset in range(0, len(cluster_assignments), BATCH):
            await conn.executemany(
                "UPDATE job SET cluster_id = $2, merged_into_job_id = $3 WHERE id = $1",
                cluster_assignments[offset:offset + BATCH],
            )

        approved_source_ids = [s["id"] for s in approved_sources]
        eligible_prefixes = [p + "%" for p in BENCHMARK_APPLY_URL_PREFIXES]
        await conn.execute("ANALYZE job, job_occurrence, source")
        db_eligible_jobs = int(await conn.fetchval(
            """
            SELECT COUNT(DISTINCT j.id) FROM job j
            WHERE j.status = 'open' AND j.is_canonical = true
              AND j.origin_source_id = ANY($1::uuid[])
              AND j.live_occurrence_count > 0
              AND EXISTS (
                  SELECT 1 FROM job_occurrence o
                  WHERE o.job_id = j.id AND o.source_id = ANY($1::uuid[])
                    AND o.is_live = true AND o.apply_urls[1] IS NOT NULL
                    AND o.apply_urls[1] LIKE ANY($2::text[])
              )
            """,
            approved_source_ids, eligible_prefixes,
        ))
        if db_eligible_jobs != publicly_eligible_count:
            raise RuntimeError(
                "public eligibility mismatch: "
                f"generated={publicly_eligible_count} database={db_eligible_jobs}"
            )
        await transaction.commit()
        committed = True
        await conn.execute("ANALYZE job, job_occurrence, job_cluster, source")

        identity = await compute_identity(conn)
        leak_probe = {
            "job_id": control_ids["leak_probe_job_id"],
            "title": LEAK_PROBE_TITLE,
            "company_normalized": LEAK_PROBE_COMPANY.lower(),
            "source_key": leak_source["source_key"],
            "expectation": "open canonical job on a restricted (unapproved) source; "
            "must never appear in any public response",
        }
        controls_record = {
            **control_ids,
            "publicly_eligible_jobs": publicly_eligible_count,
            "distributions": {
                name: dict(sorted(counter.items()))
                for name, counter in sorted(distributions.items())
            },
        }
        manifest = build_manifest(
            identity, seed=seed_value, target_jobs=target_jobs,
            leak_probe=leak_probe, controls=controls_record,
        )
        print(json.dumps({
            "seeded_jobs": target_jobs,
            "identity_hash": identity["identity_hash"],
            "counts": identity["counts"],
        }, indent=2))
        return manifest
    except BaseException:
        if not committed:
            try:
                await transaction.rollback()
            except Exception:  # noqa: S110
                pass
        raise
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 0 deterministic seeder")
    parser.add_argument("--jobs", type=int, default=STAGE0_TARGET_JOBS)
    parser.add_argument("--seed", type=int, default=STAGE0_SEED)
    parser.add_argument("--manifest-out", required=True)
    args = parser.parse_args()
    manifest = asyncio.run(seed(target_jobs=args.jobs, seed_value=args.seed))
    out = Path(args.manifest_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"manifest written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
