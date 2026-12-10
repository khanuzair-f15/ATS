"""Dataset identity and frozen-input checks for the Stage 0 harness.

Identity binds a run to one exact dataset: eligibility counts plus a
content hash over a canonical dump (jobs ordered by origin external id,
occurrences ordered by external id). Any mismatch aborts measuring
(BENCHMARK_PACK §3, §9). Frozen inputs additionally bind the candidate
commit/tree, the installed-package set and the PostgreSQL version;
re-checking them after the cells detects mid-run mutation.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import subprocess
from pathlib import Path
from typing import Any

from scripts.benchmark.config import BENCHMARK_SOURCE_KEYS
from scripts.benchmark.generate_dataset import (
    BENCHMARK_APPLY_URL_PREFIXES,
    COMPANIES,
    EMPLOYMENT_TYPE_DISTRIBUTION,
    IS_CANONICAL_DISTRIBUTION,
    JOB_TITLES,
    LOCATION_DISTRIBUTION,
    OCCURRENCES_PER_JOB_DISTRIBUTION,
    PLATFORM_WEIGHTS,
    REMOTE_DISTRIBUTION,
    SALARY_DISTRIBUTION,
    STATUS_DISTRIBUTION,
)

STAGE0_SEED = 20261128
STAGE0_TARGET_JOBS = 10_000
MANIFEST_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parents[3]

COUNT_KEYS = (
    "jobs",
    "occurrences",
    "open_canonical",
    "eligible",
    "clusters",
    "sources",
    "approved_sources",
    "platforms",
)


def distributions_hash() -> str:
    """Hash of the WS5 §7 generator distributions reused by the seeder."""
    payload = {
        "companies": COMPANIES,
        "job_titles": JOB_TITLES,
        "location_distribution": LOCATION_DISTRIBUTION,
        "remote_distribution": REMOTE_DISTRIBUTION,
        "employment_type_distribution": EMPLOYMENT_TYPE_DISTRIBUTION,
        "salary_distribution": SALARY_DISTRIBUTION,
        "status_distribution": STATUS_DISTRIBUTION,
        "is_canonical_distribution": IS_CANONICAL_DISTRIBUTION,
        "occurrences_per_job_distribution": OCCURRENCES_PER_JOB_DISTRIBUTION,
        "platform_weights": PLATFORM_WEIGHTS,
    }
    canonical = json.dumps(payload, default=str, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _field(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


def canonical_identity_hash(
    job_rows: list[dict[str, Any]], occurrence_rows: list[dict[str, Any]]
) -> str:
    """SHA-256 over the canonical dataset dump. Pure and order-insensitive
    to input list order (lines are sorted), sensitive to any content change.
    """
    lines: list[str] = []
    for row in job_rows:
        lines.append(
            "job|"
            + "|".join(
                _field(row.get(key))
                for key in (
                    "origin_external_id",
                    "title",
                    "company_normalized",
                    "status",
                    "is_canonical",
                    "posted_at",
                    "origin_source_key",
                    "city_raw",
                    "remote_status",
                    "employment_type",
                    "salary_min",
                    "salary_currency",
                    "salary_period",
                    "salary_is_estimated",
                )
            )
        )
    for row in occurrence_rows:
        lines.append(
            "occ|"
            + "|".join(
                _field(row.get(key))
                for key in (
                    "external_id",
                    "job_origin_external_id",
                    "source_key",
                    "is_live",
                    "apply_url",
                    "source_url",
                )
            )
        )
    lines.sort()
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


async def approved_source_ids(conn: Any) -> list[Any]:
    """Resolve benchmark-approved source ids from the source table."""
    from jobindex.db.search import source_key_for

    rows = await conn.fetch("SELECT id, platform_key, tenant_key FROM source")
    return [
        row["id"]
        for row in rows
        if source_key_for(row["platform_key"], row["tenant_key"]) in BENCHMARK_SOURCE_KEYS
    ]


async def compute_identity(conn: Any) -> dict[str, Any]:
    """Counts + content hash for the dataset currently in the database."""
    from jobindex.db.search import source_key_for

    approved_ids = await approved_source_ids(conn)
    prefixes = [prefix + "%" for prefix in BENCHMARK_APPLY_URL_PREFIXES]
    counts = {
        "jobs": int(await conn.fetchval("SELECT count(*) FROM job")),
        "occurrences": int(await conn.fetchval("SELECT count(*) FROM job_occurrence")),
        "open_canonical": int(
            await conn.fetchval(
                "SELECT count(*) FROM job WHERE status = 'open' AND is_canonical"
            )
        ),
        "eligible": int(
            await conn.fetchval(
                """
                SELECT count(DISTINCT j.id) FROM job j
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
                approved_ids,
                prefixes,
            )
        ),
        "clusters": int(await conn.fetchval("SELECT count(*) FROM job_cluster")),
        "sources": int(await conn.fetchval("SELECT count(*) FROM source")),
        "approved_sources": len(approved_ids),
        "platforms": int(await conn.fetchval("SELECT count(*) FROM platform")),
    }
    job_rows = [
        {
            **dict(row),
            "origin_source_key": source_key_for(row["platform_key"], row["tenant_key"]),
        }
        for row in await conn.fetch(
            """
            SELECT j.origin_external_id, j.title, j.company_normalized,
                   j.status::text AS status, j.is_canonical, j.posted_at,
                   j.city_raw, j.remote_status::text AS remote_status,
                   j.employment_type::text AS employment_type, j.salary_min,
                   j.salary_currency, j.salary_period::text AS salary_period,
                   j.salary_is_estimated, s.platform_key, s.tenant_key
            FROM job j JOIN source s ON s.id = j.origin_source_id
            ORDER BY j.origin_external_id
            """
        )
    ]
    occurrence_rows = [
        {
            **dict(row),
            "source_key": source_key_for(row["platform_key"], row["tenant_key"]),
        }
        for row in await conn.fetch(
            """
            SELECT o.external_id, j.origin_external_id AS job_origin_external_id,
                   o.is_live, o.apply_urls[1] AS apply_url, o.source_url,
                   s.platform_key, s.tenant_key
            FROM job_occurrence o
            JOIN job j ON j.id = o.job_id
            JOIN source s ON s.id = o.source_id
            ORDER BY o.external_id
            """
        )
    ]
    return {
        "counts": counts,
        "identity_hash": canonical_identity_hash(job_rows, occurrence_rows),
    }


def build_manifest(
    identity: dict[str, Any],
    *,
    seed: int,
    target_jobs: int,
    leak_probe: dict[str, Any],
    controls: dict[str, Any],
) -> dict[str, Any]:
    """Frozen dataset manifest written by the seeder and checked by the runner."""
    return {
        "manifest_version": MANIFEST_VERSION,
        "seed": seed,
        "target_jobs": target_jobs,
        "generator_identity": {
            "seed": seed,
            "distributions_hash": distributions_hash(),
            "seeder": "scripts.benchmark.stage0.seeder",
            "base_generator": "scripts.benchmark.generate_dataset (WS5 §7 shape)",
            "scale_note": "Stage 0 rehearsal scale; same distributions as the "
            "125K/500K shapes, smaller job count",
        },
        "counts": identity["counts"],
        "identity_hash": identity["identity_hash"],
        "approved_source_keys": sorted(BENCHMARK_SOURCE_KEYS),
        "leak_probe": leak_probe,
        "controls": controls,
    }


def check_identity(identity: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """Compare a live identity against the frozen manifest. Fail-closed."""
    diffs: list[str] = []
    if identity.get("identity_hash") != manifest.get("identity_hash"):
        diffs.append(
            "identity_hash mismatch: "
            f"live={identity.get('identity_hash')} manifest={manifest.get('identity_hash')}"
        )
    live_counts = identity.get("counts") or {}
    manifest_counts = manifest.get("counts") or {}
    for key in COUNT_KEYS:
        if live_counts.get(key) != manifest_counts.get(key):
            diffs.append(
                f"count {key} mismatch: live={live_counts.get(key)} "
                f"manifest={manifest_counts.get(key)}"
            )
    return {"status": "pass" if not diffs else "fail", "diffs": diffs}


def candidate_identity() -> dict[str, Any]:
    """Candidate commit/tree from the worktree (committed tree only)."""

    def _git(*args: str) -> str:
        result = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    return {
        "commit_sha": _git("rev-parse", "HEAD"),
        "tree_sha": _git("rev-parse", "HEAD^{tree}"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
    }


def pip_freeze_hash() -> str:
    """Hash of the installed distribution set (pip-freeze equivalent)."""
    lines = sorted(
        f"{dist.metadata['Name']}=={dist.version}"
        for dist in importlib.metadata.distributions()
        if dist.metadata["Name"]
    )
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def freeze_inputs(
    *,
    manifest: dict[str, Any],
    pg_version: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Frozen-input record binding candidate, dataset, packages and config."""
    config_canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return {
        "candidate": candidate_identity(),
        "dataset_identity_hash": manifest["identity_hash"],
        "dataset_counts": manifest["counts"],
        "seed": manifest["seed"],
        "target_jobs": manifest["target_jobs"],
        "distributions_hash": manifest["generator_identity"]["distributions_hash"],
        "pip_freeze_hash": pip_freeze_hash(),
        "pg_version": pg_version,
        "config": config,
        "config_hash": hashlib.sha256(config_canonical.encode()).hexdigest(),
    }


def check_frozen_inputs(
    frozen: dict[str, Any],
    *,
    identity: dict[str, Any],
    pg_version: str,
) -> dict[str, Any]:
    """Re-check frozen inputs against live state. Any drift fails."""
    diffs: list[str] = []
    candidate_now = candidate_identity()
    if candidate_now["commit_sha"] != frozen["candidate"]["commit_sha"]:
        diffs.append(
            f"candidate commit drift: frozen={frozen['candidate']['commit_sha']} "
            f"live={candidate_now['commit_sha']}"
        )
    if candidate_now["tree_sha"] != frozen["candidate"]["tree_sha"]:
        diffs.append(
            f"candidate tree drift: frozen={frozen['candidate']['tree_sha']} "
            f"live={candidate_now['tree_sha']}"
        )
    if identity.get("identity_hash") != frozen["dataset_identity_hash"]:
        diffs.append(
            "dataset identity drift: "
            f"frozen={frozen['dataset_identity_hash']} live={identity.get('identity_hash')}"
        )
    if identity.get("counts") != frozen["dataset_counts"]:
        diffs.append(
            f"dataset counts drift: frozen={frozen['dataset_counts']} "
            f"live={identity.get('counts')}"
        )
    if pg_version != frozen["pg_version"]:
        diffs.append(f"pg version drift: frozen={frozen['pg_version']} live={pg_version}")
    if pip_freeze_hash() != frozen["pip_freeze_hash"]:
        diffs.append("installed-package set drift (pip freeze hash mismatch)")
    return {"status": "pass" if not diffs else "fail", "diffs": diffs}
