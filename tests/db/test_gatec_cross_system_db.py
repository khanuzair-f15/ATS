"""Gate C cross-system deadlock + claim-fencing matrix (Phase 4 G2/G3).

Implements file 19 (19-e6-deadlock-test-design.md): X1-X8 deadlock
matrix + C1-C10 claim-ownership matrix against the integrated schema
(E 0025+0026 + B 0026_limiter/0027_enrichment/0028_limiter_wal_opt) with
the Track B C1 advisory-lock candidate loaded from the wal-opt
worktree (read-only; candidate HEAD recorded per run below).

Integrated-schema fixture / renumbering record (test-only; B
worktrees untouched):
- E migrations 0001..0026 verbatim from this worktree
  (0026_fetch_run_deferred_overflow, Decision-4 Task 5).
- B 0026_limiter copied from track-b-wal-opt; down_revision patched
  in the copy only: "0024_s7_coverage" ->
  "0026_fetch_run_deferred_overflow" (file 15 required change 1,
  updated for E's 0026 slot after 0025 — file 24 §8).
- B 0027_enrichment + 0028_limiter_wal_opt copied verbatim (0028 is
  C1's index trim chained on 0027; index-shape only).
- Roles anon/authenticated/search_reader/search_limiter pre-created
  (0027 REVOKE is unconditional).
- Explicit-revision upgrades only; downgrade/re-upgrade cycle and
  RLS/revoke parity verified by the schema build (see evidence).
Run: JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55436/e_gatec_pg16
(or :55437/e_gatec_pg17), NO_PROXY sanitized, serial (budget singleton).

B harness hooks H1-H9 are implemented test-side here: H1 post-admit
barrier + H2 wait-park (HookedLimiter._admit hold), H3 steal_claim
(committed UPDATE), H4 revalidation-window probe (session proxy
intercepting the claim SELECT), H5 persist hold (lock_rejoin_clusters
wrapper, after job locks), H6 rate_reservation SQL reader, H7
DomainConfig factory, H8 TTL compression via AdmissionConfig, H9
bucket-violations spacing oracle (B test pattern).

Rows to re-run if the C1 candidate changes: X1, X2, X5, X7, C1, C2,
C4, C8.
"""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import os
import pathlib
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db import Source
from jobindex.db import ingestion as ingestion_module
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.ingestion import ingest_listing
from jobindex.db.retention import (
    MERGED_LOCK_ORDER,
    AdmissionConfig,
    AdmissionContext,
    AdmissionFencedError,
    AdmissionPlan,
    advisory_storage_band,
    estimate_admission_bytes,
    evict_closed_jobs,
    finalize_admission,
    reconcile_storage_budget,
    reserve_admission,
    shed_tombstone_fields,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy
from jobindex.settings import get_settings

register_platform_policy(
    "fakeats",
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)

pytestmark = pytest.mark.db

MIB = 1024 * 1024
MARGINAL = estimate_admission_bytes(
    new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=AdmissionConfig()
)
URL = "https://api.example.com/jobs"

# --- B C1 candidate loading (read-only worktree, file-path import) -----------

_B_PATH = pathlib.Path(
    os.environ.get(
        "GATEC_B_RATELIMIT",
        str(pathlib.Path.home()
            / "workspace/jobindex-q22/worktrees/track-b-wal-opt/src/jobindex/cloud/ratelimit.py"),
    )
)


def _b_candidate_sha() -> str:
    try:
        wt = _B_PATH.parents[3]
        out = subprocess.run(  # noqa: S603 - fixed argv, read-only git
            ["git", "-C", str(wt), "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True, text=True, timeout=10,
        )
        return out.stdout.strip()[:12] or "unknown"
    except Exception:
        return "unknown"


B_CANDIDATE_SHA = _b_candidate_sha()


def _load_b_ratelimit():
    if not _B_PATH.exists():
        pytest.skip(f"B C1 candidate not found at {_B_PATH}")
    spec = importlib.util.spec_from_file_location("gatec_b_ratelimit", _B_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["gatec_b_ratelimit"] = module
    spec.loader.exec_module(module)
    return module


B = _load_b_ratelimit()
DomainConfig = B.DomainConfig
PgRateLimiter = B.PgRateLimiter
StaleWorker = B.StaleWorker


class _H4Session:
    """H4: pause _revalidate between its claim SELECT and reservation UPDATE."""

    def __init__(self, real: AsyncSession, seen: asyncio.Event, release: asyncio.Event):
        self._real = real
        self._seen = seen
        self._release = release

    async def __aenter__(self):
        await self._real.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self._real.__aexit__(*exc)

    def begin(self):
        return self._real.begin()

    async def execute(self, stmt, params=None, **kw):
        result = await self._real.execute(stmt, params, **kw)
        sql = str(stmt)
        if "FROM serverless_task_queue" in sql and "SELECT state, claim_token" in sql:
            self._seen.set()
            await self._release.wait()
        return result

    def __getattr__(self, name):
        return getattr(self._real, name)


class HookedLimiter(PgRateLimiter):
    """PgRateLimiter (C1 candidate) with deterministic test hooks H1/H2/H7."""

    def __init__(self, factory, configs, *, h1_seen=None, h1_release=None,
                 h4_seen=None, h4_release=None, **kwargs):
        kwargs.setdefault("source_id", str(uuid4()))
        kwargs.setdefault("platform_key", "testplat")
        if h4_seen is not None:
            real_factory = factory

            def factory():
                return _H4Session(real_factory(), h4_seen, h4_release)

        super().__init__(factory, **kwargs)
        self._test_configs = configs
        self.h1_seen = h1_seen
        self.h1_release = h1_release

    def _configs_for(self, url: str):
        return self._test_configs

    async def _admit(self, keys, deadline):
        permit = await super()._admit(keys, deadline)
        if self.h1_seen is not None:
            # H1/H2: permit granted, dispatch not yet attempted; the
            # admit transaction has committed (connection-free park).
            self.h1_seen.set()
            await self.h1_release.wait()
        return permit


def _bucket_violations(slot_epochs: list[float], rate: float, burst: int) -> list[str]:
    """H9 spacing oracle (B test pattern): token-bucket feasibility."""
    if not slot_epochs:
        return []
    ts = sorted(slot_epochs)
    tokens = float(burst)
    last = ts[0]
    out = []
    for t in ts:
        tokens = min(float(burst), tokens + rate * max(0.0, t - last))
        last = max(last, t)
        if tokens < 1.0 - 1e-6:
            out.append(f"slot {t:.3f} tokens={tokens:.3f}")
        tokens -= 1.0
    return out


# --- fixtures and drivers ------------------------------------------------------


def _make_factory(app_name: str = "gatec") -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        get_settings().database_url,
        pool_pre_ping=False,
        pool_size=20,
        max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30,
                      "server_settings": {"application_name": app_name}},
    )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _deadlocks(factory) -> int:
    async with factory() as session:
        return int((await session.execute(text(
            "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()"
        ))).scalar_one())


async def _budget(factory) -> dict:
    async with factory() as session:
        row = (await session.execute(text(
            "SELECT epoch, measured_db_bytes, measured_at, relation_bytes, "
            "reserved_bytes, drift_bytes, drift_at FROM storage_budget_state WHERE id = 1"
        ))).one()
        return dict(row._mapping)


async def _set_budget(factory, *, measured_bytes: int, measured_at: datetime,
                      reserved_bytes: int = 0, epoch: int = 1) -> None:
    async with factory() as session:
        await session.execute(text(
            "UPDATE storage_budget_state SET epoch = :epoch, "
            "measured_db_bytes = :measured, measured_at = :at, "
            "reserved_bytes = :reserved, relation_bytes = '{}'::jsonb, "
            "drift_bytes = 0, drift_at = NULL, updated_at = now() WHERE id = 1"
        ), {"epoch": epoch, "measured": measured_bytes, "at": measured_at,
            "reserved": reserved_bytes})
        await session.commit()


async def _restore_budget(factory, snap: dict) -> None:
    async with factory() as session:
        await session.execute(text(
            "UPDATE storage_budget_state SET epoch = :epoch, "
            "measured_db_bytes = :measured, measured_at = :at, "
            "reserved_bytes = :reserved, drift_bytes = :drift, drift_at = :drift_at, "
            "updated_at = now() WHERE id = 1"
        ), {"epoch": snap["epoch"], "measured": snap["measured_db_bytes"],
            "at": snap["measured_at"], "reserved": snap["reserved_bytes"],
            "drift": snap["drift_bytes"], "drift_at": snap["drift_at"]})
        await session.commit()


async def _seed_source_task(factory, *, tier: str = "warm") -> dict:
    """Source + running queue task with a live claim (committed)."""
    platform_key = "fakeats"  # has a URL policy (validate_posting)
    source_id = uuid4()
    token = str(uuid4())
    async with factory() as session:
        await session.execute(text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'GateC Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ), {"key": platform_key})
        session.add(Source(
            id=source_id, platform_key=platform_key,
            tenant_key=f"gatec-{uuid4().hex[:8]}",
            display_name="GateC Test Tenant",
            entry_url="https://jobs.fakeats.example/gatec",
            transport_class=TransportClass.API_JSON, connector=platform_key,
            tenant_status=TenantStatus.VALIDATED, refresh_tier=tier,
        ))
        await session.flush()
        task_id = int((await session.execute(text(
            "INSERT INTO serverless_task_queue "
            "(source_id, run_id, claim_token, task_kind, state, claimed_by, "
            " claimed_at, heartbeat_at) "
            "VALUES (:sid, :run, CAST(:tok AS uuid), 'refresh', 'running', 'gatec-w1', "
            " now(), now()) RETURNING id"
        ), {"sid": source_id, "run": uuid4(), "tok": token})).scalar_one())
        await session.execute(text(
            "UPDATE source SET claimed_task_token = CAST(:tok AS uuid) WHERE id = :sid"
        ), {"tok": token, "sid": source_id})
        await session.commit()
    return {"source_id": source_id, "platform_key": platform_key,
            "task_id": task_id, "claim_token": token}


async def _steal_claim(factory, seed: dict) -> str:
    """H3: committed claim steal (queue + source token, as reclaim+claim)."""
    new_token = str(uuid4())
    async with factory() as session:
        await session.execute(text(
            "UPDATE serverless_task_queue SET claim_token = CAST(:tok AS uuid), "
            "claimed_by = 'gatec-thief', claimed_at = now(), heartbeat_at = now() "
            "WHERE id = :tid"
        ), {"tok": new_token, "tid": seed["task_id"]})
        await session.execute(text(
            "UPDATE source SET claimed_task_token = CAST(:tok AS uuid) WHERE id = :sid"
        ), {"tok": new_token, "sid": seed["source_id"]})
        await session.commit()
    return new_token


def _posting(ext: str, *, title: str = "Senior Software Engineer") -> RawPosting:
    return RawPosting(
        external_id=ext, title=title,
        source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{ext}/apply",),
        description_html="<p>Build things</p>", location_raw="Austin, TX, US",
        salary_raw="$120,000 - $150,000 per year",
        posted_at_raw="2026-12-01T10:00:00+00:00", company_raw="Acme Inc",
        employment_type_raw="Full-time", raw={"id": ext},
    )


class FakeConnector:
    platform_key = "gatec_fake"
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL
    context = None

    def __init__(self, postings: list[RawPosting]):
        self._page = ListingPage(postings=tuple(postings), is_last=True,
                                 total_expected=len(postings), http_status=200)

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return self._page

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> RawPosting:
        return posting


def _ctx(factory, seed: dict, *, token: str | None = None,
         config: AdmissionConfig | None = None, worker: str = "gatec-w1") -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory, worker_id=worker,
        claim_token=token if token is not None else seed["claim_token"],
        task_id=seed["task_id"], config=config or AdmissionConfig(),
    )


async def _run_ingest(factory, seed: dict, postings: list[RawPosting], ctx: AdmissionContext):
    """Production persist path: ingest_listing -> commit -> finalize.

    On AdmissionFencedError: rollback + finalize(committed=False),
    then re-raise (worker LostFence equivalent).
    """
    async with factory() as session:
        source = await session.get(Source, seed["source_id"])
        assert source is not None
        try:
            result = await ingest_listing(
                session, source=source, connector=FakeConnector(postings),
                admission_context=ctx,
            )
        except AdmissionFencedError as exc:
            await session.rollback()
            await finalize_admission(ctx, exc.plan, committed=False)
            raise
        await session.commit()
    if result.admission_plan is not None:
        await finalize_admission(ctx, result.admission_plan, committed=True)
    return result


async def _run_ingest_with_retry(factory, seed, postings, ctx):
    """Duplicate-delivery persist: unique-identity race -> release + retry.

    Mirrors production: the losing persist hits job_origin_identity,
    rolls back, its reservation is released (here promptly via
    finalize; production expiry-sweeps the plan-less raise), and the
    retried run takes the update path.
    """
    from sqlalchemy.exc import DBAPIError, IntegrityError

    def _retryable(exc: BaseException) -> bool:
        if isinstance(exc, IntegrityError):
            return True
        # Duplicate-delivery races also surface as the deferred
        # cluster-canonical assertion at COMMIT and (rarely) 40P01;
        # production retries the task for all of these.
        msg = str(exc)
        return isinstance(exc, DBAPIError) and (
            "canonical" in msg or "deadlock" in msg or "40P01" in msg)

    try:
        return await _run_ingest(factory, seed, postings, ctx)
    except (IntegrityError, DBAPIError) as exc:
        if not _retryable(exc):
            raise
        async with factory() as session:
            rows = (await session.execute(text(
                "SELECT id FROM storage_admission_reservation "
                "WHERE source_id = :sid AND worker_id = :w AND state = 'active'"
            ), {"sid": seed["source_id"], "w": ctx.worker_id})).all()
        for r in rows:
            plan = AdmissionPlan(
                source_id=seed["source_id"], fetch_run_id=None,
                worker_id=ctx.worker_id, claim_token=ctx.claim_token,
                config=ctx.config, reservation_id=int(r.id), task_id=ctx.task_id)
            await finalize_admission(ctx, plan, committed=False)
        return await _run_ingest(factory, seed, postings, ctx)


async def _jobs(factory, source_id: UUID) -> list[dict]:
    async with factory() as session:
        rows = (await session.execute(text(
            "SELECT id, origin_external_id, status FROM job "
            "WHERE origin_source_id = :sid ORDER BY origin_external_id"
        ), {"sid": source_id})).all()
        return [dict(r._mapping) for r in rows]


async def _reservations(factory, source_id: UUID) -> list[dict]:
    async with factory() as session:
        rows = (await session.execute(text(
            "SELECT id, state, est_bytes, actual_bytes, actual_new_jobs, worker_id, "
            "claim_token FROM storage_admission_reservation "
            "WHERE source_id = :sid ORDER BY id"
        ), {"sid": source_id})).all()
        return [dict(r._mapping) for r in rows]


async def _rate_reservations(factory) -> list[dict]:
    """H6: rate reservation rows by state (B snapshot() is aggregate-only)."""
    async with factory() as session:
        rows = (await session.execute(text(
            "SELECT id, state, dispatch_at, dispatched_at FROM rate_reservation ORDER BY id"
        ))).all()
        return [dict(r._mapping) for r in rows]


async def _tombstones(factory, source_id: UUID) -> list[dict]:
    async with factory() as session:
        rows = (await session.execute(text(
            "SELECT origin_external_id, kind, state, deferred_reason, admitted_at, "
            "cluster_id FROM job_tombstone WHERE origin_source_id = :sid "
            "ORDER BY origin_external_id, kind"
        ), {"sid": source_id})).all()
        return [dict(r._mapping) for r in rows]


async def _invariant_sweep(factory, source_ids: list[UUID]) -> None:
    """Complete-set invariants: ledger=counter, no orphans, identity unique."""
    budget = await _budget(factory)
    async with factory() as session:
        ledger = int((await session.execute(text(
            "SELECT coalesce(sum(CASE WHEN state = 'active' THEN est_bytes "
            "WHEN delta_applied_at IS NOT NULL THEN actual_bytes ELSE est_bytes END), 0) "
            "FROM storage_admission_reservation "
            "WHERE epoch = :epoch AND state IN ('active', 'committed')"
        ), {"epoch": budget["epoch"]})).scalar_one())
        assert int(budget["reserved_bytes"]) == ledger, (
            f"reserved counter {budget['reserved_bytes']} != ledger {ledger}")
        dup = int((await session.execute(text(
            "SELECT count(*) FROM (SELECT origin_source_id, origin_external_id "
            "FROM job GROUP BY 1, 2 HAVING count(*) > 1) d"
        ))).scalar_one())
        assert dup == 0, "duplicate job identities"
        orphan_occ = int((await session.execute(text(
            "SELECT count(*) FROM job_occurrence o LEFT JOIN job j ON j.id = o.job_id "
            "WHERE j.id IS NULL"
        ))).scalar_one())
        assert orphan_occ == 0, "orphan occurrences"


class _LockSampler:
    """X2/X3 lock-wait graph sampler (I2 evidence)."""

    def __init__(self, factory):
        self.factory = factory
        self.samples: list[dict] = []
        self._task: asyncio.Task | None = None

    async def _run(self) -> None:
        while True:
            async with self.factory() as session:
                rows = (await session.execute(text(
                    "SELECT a.pid, a.application_name, a.wait_event, "
                    "pg_blocking_pids(a.pid) AS blockers, "
                    "(SELECT string_agg(DISTINCT l.relation::regclass::text, ',') "
                    " FROM pg_locks l WHERE l.pid = a.pid AND l.granted "
                    " AND l.relation IS NOT NULL) AS held, "
                    "(SELECT string_agg(DISTINCT l.relation::regclass::text, ',') "
                    " FROM pg_locks l WHERE l.pid = a.pid AND NOT l.granted "
                    " AND l.relation IS NOT NULL) AS wanted "
                    "FROM pg_stat_activity a WHERE a.wait_event_type = 'Lock' "
                    "AND a.datname = current_database() AND a.pid <> pg_backend_pid()"
                ))).all()
                for r in rows:
                    self.samples.append(dict(r._mapping))
            await asyncio.sleep(0.01)

    async def __aenter__(self):
        self._task = asyncio.create_task(self._run())
        return self

    async def __aexit__(self, *exc):
        assert self._task is not None
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass

    def i2_violations(self) -> list[dict]:
        """Backend waiting on storage_budget_state while holding job locks."""
        out = []
        for s in self.samples:
            held = s.get("held") or ""
            wanted = s.get("wanted") or ""
            if ("job" in held.split(",") or "job_tombstone" in held.split(",")) \
                    and "storage_budget_state" in wanted.split(","):
                out.append(s)
        return out


@pytest.fixture
async def gatec_env(db_engine):
    engine, factory = _make_factory()
    snap = await _budget(factory)
    seeds: list[dict] = []
    async with factory() as session:
        await session.execute(text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE"))
        await session.commit()
    await _set_budget(factory, measured_bytes=10 * MIB, measured_at=datetime.now(UTC))
    env = {"factory": factory, "engine": engine, "seeds": seeds, "snap": snap}
    try:
        yield env
    finally:
        async with factory() as session:
            for seed in seeds:
                sid = seed["source_id"]
                await session.execute(text(
                    "DELETE FROM change_event WHERE job_id IN "
                    "(SELECT id FROM job WHERE origin_source_id = :sid)"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM job_occurrence WHERE source_id = :sid"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM storage_admission_reservation WHERE source_id = :sid"),
                    {"sid": sid})
                await session.execute(text(
                    "DELETE FROM fetch_run WHERE source_id = :sid"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM job_tombstone WHERE origin_source_id = :sid"), {"sid": sid})
                # Circular job<->job_cluster FKs, cross-source clusters
                # included: merged members (any source) first, then
                # clusters, then canonical jobs.
                await session.execute(text(
                    "DELETE FROM change_event WHERE job_id IN (SELECT j.id FROM job j "
                    "JOIN job_cluster c ON c.id = j.cluster_id WHERE c.canonical_job_id IN "
                    "(SELECT id FROM job WHERE origin_source_id = :sid))"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM job_occurrence WHERE job_id IN (SELECT j.id FROM job j "
                    "JOIN job_cluster c ON c.id = j.cluster_id WHERE c.canonical_job_id IN "
                    "(SELECT id FROM job WHERE origin_source_id = :sid))"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM job WHERE cluster_id IN (SELECT id FROM job_cluster "
                    "WHERE canonical_job_id IN (SELECT id FROM job "
                    "WHERE origin_source_id = :sid)) "
                    "AND id NOT IN (SELECT canonical_job_id FROM job_cluster)"),
                    {"sid": sid})
                await session.execute(text(
                    "DELETE FROM job_cluster WHERE canonical_job_id IN "
                    "(SELECT id FROM job WHERE origin_source_id = :sid)"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM job WHERE origin_source_id = :sid"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM serverless_task_queue WHERE source_id = :sid"), {"sid": sid})
                await session.execute(text(
                    "DELETE FROM source WHERE id = :sid"), {"sid": sid})
                # fakeats platform is shared across seeds; leave the row.
            await session.execute(text(
                "TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE"))
            await session.commit()
        try:
            # Restore retention_state seed shape (eviction/shed runs
            # write horizons/leases; seed-parity tests expect NULLs).
            async with factory() as session:
                await session.execute(text(
                    "UPDATE retention_state SET run_id = NULL, claim_token = NULL, "
                    "claimed_at = NULL, lease_until = NULL, cursor_at = NULL, "
                    "cursor_id = NULL, ewma_ms_per_row = NULL, consecutive_clean = 0, "
                    "batch_seq = 0, horizon_approved_days = NULL, "
                    "horizon_unapproved_days = NULL, run_started_at = NULL"))
                await session.commit()
            await _restore_budget(factory, snap)
        finally:
            await engine.dispose()


async def _seed(env) -> dict:
    seed = await _seed_source_task(env["factory"])
    env["seeds"].append(seed)
    return seed


# --- X matrix: cross-system deadlocks ------------------------------------------


@pytest.mark.asyncio
async def test_x1_full_runs_barrier_released(gatec_env) -> None:
    """X1: 8 full runs (rate admit -> reserve -> persist), H1 release together."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    quota = AdmissionConfig(source_quota_bytes_override=3 * MARGINAL)
    h1_seen, h1_release = asyncio.Event(), asyncio.Event()
    seen_count = 0

    async def worker(i: int):
        nonlocal seen_count
        limiter = HookedLimiter(
            factory,
            [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=8)],
            h1_seen=h1_seen, h1_release=h1_release,
            task_id=seed["task_id"], claim_token=seed["claim_token"],
        )
        async with limiter.acquire(URL):
            pass
        postings = [_posting(f"x1-{i}-{j}") for j in range(2)]
        return await _run_ingest(factory, seed, postings,
                                 _ctx(factory, seed, config=quota, worker=f"w{i}"))

    tasks = [asyncio.create_task(worker(i)) for i in range(8)]
    # Release H1 once all 8 are parked post-admit (poll: events are shared).
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        rows = await _rate_reservations(factory)
        if len([r for r in rows if r["state"] == "reserved"]) >= 8:
            break
        await asyncio.sleep(0.02)
    h1_release.set()
    results = await asyncio.gather(*tasks)
    assert await _deadlocks(factory) - before == 0, f"C1 candidate {B_CANDIDATE_SHA}"
    jobs = await _jobs(factory, seed["source_id"])
    assert 1 <= len(jobs) <= 4, f"admitted {len(jobs)} exceeds quota headroom"
    tombs = await _tombstones(factory, seed["source_id"])
    deferred = [t for t in tombs if t["kind"] == "quota_deferred" and t["state"] == "active"]
    assert deferred, "remainder must defer with tombstones, never drop"
    assert all(t["deferred_reason"] for t in deferred)
    assert sum(r.jobs_new for r in results) == len(jobs)
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_x2_persist_holds_job_locks_vs_revalidation(gatec_env, monkeypatch) -> None:
    """X2: persist paused after job locks (H5) x rate revalidation (I1/I2)."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    await _run_ingest(factory, seed, [_posting("x2-a")], _ctx(factory, seed))
    before = await _deadlocks(factory)
    h5_seen, h5_release = asyncio.Event(), asyncio.Event()
    real_lock = ingestion_module.lock_rejoin_clusters

    async def held_lock(session, hits):
        h5_seen.set()
        await h5_release.wait()
        return await real_lock(session, hits)

    monkeypatch.setattr(ingestion_module, "lock_rejoin_clusters", held_lock)
    persist = asyncio.create_task(
        _run_ingest(factory, seed, [_posting("x2-a"), _posting("x2-b")], _ctx(factory, seed))
    )
    await asyncio.wait_for(h5_seen.wait(), 10)
    async with _LockSampler(factory) as sampler:
        limiter = HookedLimiter(
            factory,
            [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=4)],
            task_id=seed["task_id"], claim_token=seed["claim_token"],
        )
        async with limiter.acquire(URL):
            pass  # revalidation completed while persist held job locks
        await asyncio.sleep(0.05)
    h5_release.set()
    await persist
    assert await _deadlocks(factory) - before == 0
    assert sampler.i2_violations() == [], sampler.i2_violations()
    assert len(await _jobs(factory, seed["source_id"])) == 2
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_x3_eviction_persist_reconcile(gatec_env) -> None:
    """X3: eviction batch x persist x reconciliation, barrier starts."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    await _run_ingest(factory, seed, [_posting("x3-old"), _posting("x3-live")],
                      _ctx(factory, seed))
    async with factory() as session:
        await session.execute(text(
            "UPDATE job SET status = 'closed', closure_evidence_kind = 'absent_from_full_listing', "
            "closure_evidence_at = now() - interval '40 days', "
            "last_changed_at = now() - interval '40 days' "
            "WHERE origin_source_id = :sid AND origin_external_id = 'x3-old'"
        ), {"sid": seed["source_id"]})
        await session.execute(text(
            "UPDATE job_occurrence SET is_live = false "
            "WHERE source_id = :sid AND external_id = 'x3-old'"
        ), {"sid": seed["source_id"]})
        await session.commit()
    before = await _deadlocks(factory)
    epoch_before = int((await _budget(factory))["epoch"])
    barrier = asyncio.Event()

    async def evict():
        await barrier.wait()
        return await evict_closed_jobs(factory, budget_s=20.0)

    async def persist():
        await barrier.wait()
        return await _run_ingest(factory, seed, [_posting("x3-live"), _posting("x3-new")],
                                 _ctx(factory, seed))

    async def reconcile():
        await barrier.wait()
        return await reconcile_storage_budget(factory)

    tasks = [asyncio.create_task(evict()), asyncio.create_task(persist()),
             asyncio.create_task(reconcile())]
    barrier.set()
    _evict_report, _result, rec = await asyncio.gather(*tasks)
    assert await _deadlocks(factory) - before == 0
    assert rec.epoch_after == epoch_before + 1, "epoch advances exactly once"
    jobs = {j["origin_external_id"] for j in await _jobs(factory, seed["source_id"])}
    assert "x3-live" in jobs and "x3-new" in jobs
    tombs = await _tombstones(factory, seed["source_id"])
    evicted = [t for t in tombs if t["kind"] == "closed_evicted"]
    assert ("x3-old" not in jobs) == bool(evicted), "eviction either completes or fences out"
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_x4_same_cluster_opposite_order(gatec_env) -> None:
    """X4: two persists rejoining one cluster (duplicate delivery)."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    await _run_ingest(factory, seed, [_posting("x4-a")], _ctx(factory, seed))
    async with factory() as session:
        job = (await session.execute(text(
            "SELECT id, cluster_id FROM job WHERE origin_source_id = :sid"
        ), {"sid": seed["source_id"]})).one()
        await session.execute(text(
            "INSERT INTO job_tombstone (origin_source_id, origin_external_id, kind, state, "
            "content_hash, cluster_id, was_canonical, closure_evidence_kind, "
            "closure_evidence_at, first_seen_at, expires_at) VALUES "
            "(:sid, 'x4-b', 'closed_evicted', 'active', '\\x01'::bytea, :cid, true, "
            "'absent_from_full_listing', now(), now(), now() + interval '30 days')"
        ), {"sid": seed["source_id"], "cid": job.cluster_id})
        await session.commit()
    before = await _deadlocks(factory)
    postings = [_posting("x4-b"), _posting("x4-a")]
    results = await asyncio.gather(
        _run_ingest_with_retry(factory, seed, postings, _ctx(factory, seed, worker="w1")),
        _run_ingest_with_retry(factory, seed, list(reversed(postings)),
                               _ctx(factory, seed, worker="w2")),
    )
    assert await _deadlocks(factory) - before == 0
    jobs = await _jobs(factory, seed["source_id"])
    assert sorted(j["origin_external_id"] for j in jobs) == ["x4-a", "x4-b"]
    assert sum(r.jobs_new for r in results) == 1, "exactly one new canonical (x4-b)"
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_x5_admission_storm_vs_reserve_storm(gatec_env) -> None:
    """X5: multi-domain admission storm (reversed sets) x reserve storm."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    slots: list[float] = []

    async def admit(i: int):
        configs = [
            DomainConfig("host:api.example.com", "host", rate_rps=10.0, burst=2),
            DomainConfig("platform:testplat", "platform", rate_rps=5.0, burst=2),
            DomainConfig("source:s1", "source", rate_rps=20.0, burst=3),
        ]
        if i % 2:
            configs = list(reversed(configs))
        limiter = HookedLimiter(factory, configs)
        async with limiter.acquire(URL) as permit:
            slots.append(permit.dispatch_at.timestamp())

    async def reserve(i: int):
        return await reserve_admission(
            _ctx(factory, seed, worker=f"r{i}"), source_id=seed["source_id"],
            fetch_run_id=None, external_ids=[f"x5-{i}"],
        )

    await asyncio.gather(*[admit(i) for i in range(6)], *[reserve(i) for i in range(6)])
    assert await _deadlocks(factory) - before == 0
    assert _bucket_violations(slots, 10.0, 2) == []
    assert _bucket_violations(slots, 5.0, 2) == []
    assert _bucket_violations(slots, 20.0, 3) == []
    # Release the storm reservations; ledger must return to counter.
    ctx = _ctx(factory, seed)
    async with factory() as session:
        rows = (await session.execute(text(
            "SELECT id FROM storage_admission_reservation WHERE source_id = :sid"
        ), {"sid": seed["source_id"]})).all()
    for r in rows:
        plan = AdmissionPlan(source_id=seed["source_id"], fetch_run_id=None,
                     worker_id="gatec-w1", claim_token=seed["claim_token"],
                     config=AdmissionConfig(), reservation_id=int(r.id),
                     task_id=seed["task_id"])
        await finalize_admission(ctx, plan, committed=False)
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_x6_shed_vs_repost(gatec_env) -> None:
    """X6: shed batch x repost persist rejoining the same cluster."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    await _run_ingest(factory, seed, [_posting("x6-a")], _ctx(factory, seed))
    async with factory() as session:
        job = (await session.execute(text(
            "SELECT id, cluster_id FROM job WHERE origin_source_id = :sid"
        ), {"sid": seed["source_id"]})).one()
        # closed_evicted tombstone pointing at the (soon dead) cluster,
        # old enough for stage-1 shed at pressure ages.
        await session.execute(text(
            "INSERT INTO job_tombstone (origin_source_id, origin_external_id, kind, state, "
            "content_hash, description_hash, cluster_id, was_canonical, "
            "closure_evidence_kind, closure_evidence_at, first_seen_at, created_at, "
            "expires_at) VALUES "
            "(:sid, 'x6-b', 'closed_evicted', 'active', '\\x01'::bytea, '\\x02'::bytea, :cid, "
            " true, 'absent_from_full_listing', now() - interval '400 days', "
            " now() - interval '400 days', now() - interval '400 days', "
            " now() + interval '30 days')"
        ), {"sid": seed["source_id"], "cid": job.cluster_id})
        await session.commit()
    before = await _deadlocks(factory)
    barrier = asyncio.Event()

    async def shed():
        await barrier.wait()
        return await shed_tombstone_fields(factory, budget_s=20.0)

    async def repost():
        await barrier.wait()
        return await _run_ingest(factory, seed, [_posting("x6-a"), _posting("x6-b")],
                                 _ctx(factory, seed))

    tasks = [asyncio.create_task(shed()), asyncio.create_task(repost())]
    barrier.set()
    await asyncio.gather(*tasks)
    assert await _deadlocks(factory) - before == 0
    jobs = await _jobs(factory, seed["source_id"])
    assert sorted(j["origin_external_id"] for j in jobs) == ["x6-a", "x6-b"], \
        "repost forms exactly one canonical"
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_x7_rate_wait_connection_free(gatec_env) -> None:
    """X7: parked rate wait holds no connection; reserve+reconcile proceed."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    engine, parked_factory = _make_factory(app_name="gatec-parked")
    try:
        h1_seen, h1_release = asyncio.Event(), asyncio.Event()
        limiter = HookedLimiter(
            parked_factory,
            [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=2)],
            h1_seen=h1_seen, h1_release=h1_release,
        )

        async def parked():
            async with limiter.acquire(URL):
                pass

        task = asyncio.create_task(parked())
        await asyncio.wait_for(h1_seen.wait(), 10)
        await asyncio.sleep(0.05)
        async with factory() as session:
            idle_txn = int((await session.execute(text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE application_name = 'gatec-parked' AND state = 'idle in transaction'"
            ))).scalar_one())
        assert idle_txn == 0, "parked worker holds an idle-in-transaction connection"
        # Reserve + reconcile are not blocked by the wait.
        result = await asyncio.wait_for(
            _run_ingest(factory, seed, [_posting("x7-a")], _ctx(factory, seed)), 10)
        assert result.jobs_new == 1
        rec = await asyncio.wait_for(reconcile_storage_budget(factory), 10)
        assert rec.epoch_after >= 2
        h1_release.set()
        await task
    finally:
        await engine.dispose()
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_x8_advisory_band_read_vs_reserve(gatec_env) -> None:
    """X8: claim-time advisory band read never blocks reserve (G3 helper)."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    reads: list[int] = []
    stop = asyncio.Event()

    async def reader():
        async with factory() as session:
            while not stop.is_set():
                band = await advisory_storage_band(session)
                assert band is not None
                reads.append(band.accounted_bytes)
                await session.rollback()
                await asyncio.sleep(0.001)

    async def reserve(i: int):
        return await reserve_admission(
            _ctx(factory, seed, worker=f"a{i}"), source_id=seed["source_id"],
            fetch_run_id=None, external_ids=[f"x8-{i}-{j}" for j in range(3)],
        )

    reader_task = asyncio.create_task(reader())
    plans = await asyncio.gather(*[reserve(i) for i in range(4)])
    stop.set()
    await reader_task
    assert await _deadlocks(factory) - before == 0
    assert reads, "advisory reader made no reads"
    assert reads == sorted(reads), "accounted bytes monotonic while only reserves add"
    ctx = _ctx(factory, seed)
    for plan in plans:
        await finalize_admission(ctx, plan, committed=False)
    await _invariant_sweep(factory, [seed["source_id"]])


# --- C matrix: claim ownership / stale worker / admission races ----------------


@pytest.mark.asyncio
async def test_c1_claim_stolen_between_dispatch_and_reserve(gatec_env) -> None:
    """C1 (E-R05): steal after rate dispatch, before storage reserve."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    limiter = HookedLimiter(
        factory, [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=2)],
        task_id=seed["task_id"], claim_token=seed["claim_token"],
    )
    async with limiter.acquire(URL):
        pass  # dispatched under the original claim
    reserved_before = int((await _budget(factory))["reserved_bytes"])
    new_token = await _steal_claim(factory, seed)
    with pytest.raises(AdmissionFencedError):
        await _run_ingest(factory, seed, [_posting("c1-a")], _ctx(factory, seed))
    assert await _jobs(factory, seed["source_id"]) == [], "stale worker persisted"
    assert int((await _budget(factory))["reserved_bytes"]) == reserved_before
    stale_res = [r for r in await _reservations(factory, seed["source_id"])
                 if r["claim_token"] == seed["claim_token"]]
    assert stale_res and all(r["state"] == "released" for r in stale_res), stale_res
    # New owner re-fetches and persists exactly once.
    result = await _run_ingest(factory, seed, [_posting("c1-a")],
                               _ctx(factory, seed, token=new_token, worker="gatec-w2"))
    assert result.jobs_new == 1
    assert len(await _jobs(factory, seed["source_id"])) == 1
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c2a_claim_stolen_between_reserve_and_validation(gatec_env, monkeypatch) -> None:
    """C2a (E-R05 hole repro): steal lands after reserve, before persist locks."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    reserved_before = int((await _budget(factory))["reserved_bytes"])
    real_reserve = ingestion_module.reserve_admission

    async def stealing_reserve(*args, **kwargs):
        plan = await real_reserve(*args, **kwargs)
        await _steal_claim(factory, seed)  # committed steal, post-reserve
        return plan

    monkeypatch.setattr(ingestion_module, "reserve_admission", stealing_reserve)
    with pytest.raises(AdmissionFencedError):
        await _run_ingest(factory, seed, [_posting("c2-a")], _ctx(factory, seed))
    monkeypatch.undo()
    assert await _jobs(factory, seed["source_id"]) == []
    assert await _tombstones(factory, seed["source_id"]) == [], "partial tombstones leaked"
    assert int((await _budget(factory))["reserved_bytes"]) == reserved_before
    res = await _reservations(factory, seed["source_id"])
    assert res and all(r["state"] == "released" for r in res), res
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c2b_claim_steal_blocks_on_persist_share_lock(gatec_env, monkeypatch) -> None:
    """C2b: steal attempted mid-persist waits for commit; owner takes update path."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    h5_seen, h5_release = asyncio.Event(), asyncio.Event()
    real_lock = ingestion_module.lock_rejoin_clusters

    async def held_lock(session, hits):
        h5_seen.set()
        await h5_release.wait()
        return await real_lock(session, hits)

    monkeypatch.setattr(ingestion_module, "lock_rejoin_clusters", held_lock)
    persist = asyncio.create_task(
        _run_ingest(factory, seed, [_posting("c2-b")], _ctx(factory, seed)))
    await asyncio.wait_for(h5_seen.wait(), 10)
    steal = asyncio.create_task(_steal_claim(factory, seed))
    await asyncio.sleep(0.3)
    assert not steal.done(), "steal committed while persist held the claim share lock"
    h5_release.set()
    result = await persist
    assert result.jobs_new == 1
    new_token = await asyncio.wait_for(steal, 10)
    # New owner re-runs: update path, identity admitted exactly once.
    result2 = await _run_ingest(factory, seed, [_posting("c2-b")],
                                _ctx(factory, seed, token=new_token, worker="gatec-w2"))
    assert result2.jobs_new == 0
    assert len(await _jobs(factory, seed["source_id"])) == 1
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c3_worker_killed_after_reserve(gatec_env, monkeypatch) -> None:
    """C3: cancellation after reserve; TTL sweep frees the reservation (H8)."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    h5_seen, h5_release = asyncio.Event(), asyncio.Event()
    real_lock = ingestion_module.lock_rejoin_clusters

    async def held_lock(session, hits):
        h5_seen.set()
        await h5_release.wait()
        return await real_lock(session, hits)

    monkeypatch.setattr(ingestion_module, "lock_rejoin_clusters", held_lock)
    cfg = AdmissionConfig(reservation_ttl_s=1)
    persist = asyncio.create_task(
        _run_ingest(factory, seed, [_posting("c3-a")], _ctx(factory, seed, config=cfg)))
    await asyncio.wait_for(h5_seen.wait(), 10)
    persist.cancel()
    with pytest.raises(asyncio.CancelledError):
        await persist
    monkeypatch.undo()
    res = await _reservations(factory, seed["source_id"])
    assert res and res[0]["state"] == "active", "killed worker leaves active reservation"
    await asyncio.sleep(1.2)
    # Next admission lazily sweeps the expired reservation and succeeds.
    result = await _run_ingest(factory, seed, [_posting("c3-a")], _ctx(factory, seed))
    assert result.jobs_new == 1
    res = await _reservations(factory, seed["source_id"])
    assert any(r["state"] == "expired" for r in res), res
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c4_worker_killed_after_rate_admit(gatec_env) -> None:
    """C4: cancellation in the rate wait; slot wasted conservatively."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    configs = [DomainConfig("host:api.example.com", "host", rate_rps=0.5, burst=1)]
    first = HookedLimiter(factory, configs)
    async with first.acquire(URL):
        pass
    h1_seen, h1_release = asyncio.Event(), asyncio.Event()
    second = HookedLimiter(factory, configs, h1_seen=h1_seen, h1_release=h1_release)

    async def parked():
        async with second.acquire(URL):
            pass

    task = asyncio.create_task(parked())
    await asyncio.wait_for(h1_seen.wait(), 10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # B semantics: a permit granted before the kill stays 'reserved'
    # until its grace expiry; prune() then expires it (conservative
    # waste - the slot only slows the aggregate rate, never double-fires).
    await asyncio.sleep(2.5)
    await second.prune()
    rows = await _rate_reservations(factory)
    assert any(r["state"] == "expired" for r in rows), rows
    assert not any(r["state"] == "dispatched" for r in rows), rows
    assert await _reservations(factory, seed["source_id"]) == [], "storage untouched"
    assert await _jobs(factory, seed["source_id"]) == []
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c5_storage_fail_closed_mid_run(gatec_env) -> None:
    """C5: stale accounting defers new postings; updates persist; slot kept."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    await _run_ingest(factory, seed, [_posting("c5-a")], _ctx(factory, seed))
    before = await _deadlocks(factory)
    limiter = HookedLimiter(
        factory, [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=2)],
        task_id=seed["task_id"], claim_token=seed["claim_token"],
    )
    async with limiter.acquire(URL):
        pass
    current = await _budget(factory)
    await _set_budget(factory, measured_bytes=10 * MIB,
                      measured_at=datetime.now(UTC) - timedelta(seconds=1000),
                      reserved_bytes=int(current["reserved_bytes"]),
                      epoch=int(current["epoch"]))
    result = await _run_ingest(
        factory, seed,
        [_posting("c5-a", title="Updated Title"), _posting("c5-b")],
        _ctx(factory, seed))
    assert result.accounting_stale is True
    assert result.jobs_new == 0 and result.admission_deferred == 1
    jobs = await _jobs(factory, seed["source_id"])
    assert [j["origin_external_id"] for j in jobs] == ["c5-a"], "update persisted, new deferred"
    tombs = await _tombstones(factory, seed["source_id"])
    deferred = [t for t in tombs if t["origin_external_id"] == "c5-b"]
    assert deferred and deferred[0]["deferred_reason"] == "accounting_stale", tombs
    rate_rows = await _rate_reservations(factory)
    assert any(r["state"] == "completed" for r in rate_rows), "rate slot not refunded"
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c6_duplicate_delivery_exactly_once(gatec_env) -> None:
    """C6: duplicate claim delivery races reserve; identity admitted once."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    postings = [_posting(f"c6-{i}") for i in range(3)]
    results = await asyncio.gather(
        _run_ingest_with_retry(factory, seed, postings, _ctx(factory, seed, worker="w1")),
        _run_ingest_with_retry(factory, seed, postings, _ctx(factory, seed, worker="w2")),
    )
    assert await _deadlocks(factory) - before == 0
    assert len(await _jobs(factory, seed["source_id"])) == 3
    assert sum(r.jobs_new for r in results) == 3, "storage charged once per identity"
    res = await _reservations(factory, seed["source_id"])
    committed = [r for r in res if r["state"] == "committed"]
    assert sum(int(r["actual_new_jobs"] or 0) for r in committed) == 3
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c7_deferred_represented_during_inflight(gatec_env, monkeypatch) -> None:
    """C7: deferred identity re-presented while the original run is in flight."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    zero_quota = AdmissionConfig(source_quota_bytes_override=0)
    r0 = await _run_ingest(factory, seed, [_posting("c7-a")],
                           _ctx(factory, seed, config=zero_quota))
    assert r0.admission_deferred == 1
    before = await _deadlocks(factory)
    h5_seen, h5_release = asyncio.Event(), asyncio.Event()
    real_lock = ingestion_module.lock_rejoin_clusters
    calls = 0

    async def held_lock(session, hits):
        nonlocal calls
        calls += 1
        if calls == 1:
            h5_seen.set()
            await h5_release.wait()
        return await real_lock(session, hits)

    monkeypatch.setattr(ingestion_module, "lock_rejoin_clusters", held_lock)
    worker_a = asyncio.create_task(
        _run_ingest_with_retry(factory, seed, [_posting("c7-a")],
                               _ctx(factory, seed, worker="wA")))
    await asyncio.wait_for(h5_seen.wait(), 10)
    # S-4 reconsideration scheduled during the in-flight run.
    async with factory() as session:
        await session.execute(text(
            "UPDATE source SET next_due_at = now() WHERE id = :sid"
        ), {"sid": seed["source_id"]})
        await session.commit()
    worker_b = asyncio.create_task(
        _run_ingest_with_retry(factory, seed, [_posting("c7-a")],
                               _ctx(factory, seed, worker="wB")))
    await asyncio.sleep(0.1)
    h5_release.set()
    ra, rb = await asyncio.gather(worker_a, worker_b)
    assert await _deadlocks(factory) - before == 0
    assert len(await _jobs(factory, seed["source_id"])) == 1
    assert ra.deferred_admitted + rb.deferred_admitted == 1, "deferred->admitted exactly once"
    tombs = await _tombstones(factory, seed["source_id"])
    admitted = [t for t in tombs if t["kind"] == "quota_deferred"]
    assert admitted and admitted[0]["admitted_at"] is not None
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c8_m28_window_backstopped_by_persist_fencing(gatec_env) -> None:
    """C8: steal inside B's SELECT->dispatch window (H4); E fencing is backstop."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    window_hits = 0
    window_s: list[float] = []
    for trial in range(3):
        h4_seen, h4_release = asyncio.Event(), asyncio.Event()
        limiter = HookedLimiter(
            factory, [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=4)],
            h4_seen=h4_seen, h4_release=h4_release,
            task_id=seed["task_id"], claim_token=seed["claim_token"],
        )
        dispatched = asyncio.Event()

        async def run_acquire(limiter=limiter, dispatched=dispatched):
            async with limiter.acquire(URL):
                dispatched.set()

        task = asyncio.create_task(run_acquire())
        await asyncio.wait_for(h4_seen.wait(), 10)
        t0 = time.monotonic()
        new_token = await _steal_claim(factory, seed)
        window_s.append(time.monotonic() - t0)
        h4_release.set()
        await task
        if dispatched.is_set():
            window_hits += 1
        # E persist with the stale claim must fence out (backstop).
        with pytest.raises(AdmissionFencedError):
            await _run_ingest(factory, seed, [_posting(f"c8-{trial}")], _ctx(factory, seed))
        seed["claim_token"] = new_token
    print(f"C8 M28 window: hits={window_hits}/3 steal durations={window_s} "
          f"C1 candidate {B_CANDIDATE_SHA}")
    assert window_hits == 3, "H4 must land the steal inside the window deterministically"
    assert await _jobs(factory, seed["source_id"]) == [], "stale worker persisted"
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c9_reconcile_epoch_rollover_mid_reserve(gatec_env, monkeypatch) -> None:
    """C9: reconciliation epoch rollover concurrent with in-flight reserves."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    epoch_before = int((await _budget(factory))["epoch"])
    h5_seen, h5_release = asyncio.Event(), asyncio.Event()
    real_lock = ingestion_module.lock_rejoin_clusters

    async def held_lock(session, hits):
        h5_seen.set()
        await h5_release.wait()
        return await real_lock(session, hits)

    monkeypatch.setattr(ingestion_module, "lock_rejoin_clusters", held_lock)
    workers = [
        asyncio.create_task(_run_ingest(factory, seed, [_posting(f"c9-{i}")],
                                        _ctx(factory, seed, worker=f"w{i}")))
        for i in range(3)
    ]
    await asyncio.wait_for(h5_seen.wait(), 10)
    rec = await reconcile_storage_budget(factory)
    assert rec.epoch_after == epoch_before + 1
    h5_release.set()
    results = await asyncio.gather(*workers)
    assert await _deadlocks(factory) - before == 0
    assert sum(r.jobs_new for r in results) == 3, "true-ups land exactly once across rollover"
    assert len(await _jobs(factory, seed["source_id"])) == 3
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_c10_over_hard_tombstone_band_joint_run(gatec_env) -> None:
    """C10: over-hard tombstone band; dispatch ok, admission defers, eviction paused."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    before = await _deadlocks(factory)
    # E-R02: keep the deferred record cap roomy so C10 proves band
    # behavior (deferred writes succeed); record-cap overflow is
    # covered by test_deferred_boundedness_db.py.
    tiny_caps = AdmissionConfig(
        tombstone_soft_cap_bytes=1,
        tombstone_hard_cap_bytes=2,
        deferred_record_cap_bytes=40 * 1024 * 1024,
    )
    limiter = HookedLimiter(
        factory, [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=2)],
        task_id=seed["task_id"], claim_token=seed["claim_token"],
    )
    async with limiter.acquire(URL):
        pass  # rate dispatch still occurs over the hard band
    result = await _run_ingest(factory, seed, [_posting("c10-a"), _posting("c10-b")],
                               _ctx(factory, seed, config=tiny_caps))
    assert result.jobs_new == 0 and result.admission_deferred == 2
    assert await _jobs(factory, seed["source_id"]) == []
    tombs = await _tombstones(factory, seed["source_id"])
    assert len([t for t in tombs if t["state"] == "active"]) == 2, "deferred writes succeed"
    report = await evict_closed_jobs(factory, budget_s=10.0, storage_config=tiny_caps)
    assert report.blocked and report.blocked_reason == "blocked_tombstone_budget", report
    assert await _deadlocks(factory) - before == 0
    await _invariant_sweep(factory, [seed["source_id"]])


# --- G3 + static audit ------------------------------------------------------------


@pytest.mark.asyncio
async def test_g3_reconciliation_decomposes_rate_tables(gatec_env) -> None:
    """G3: rate tables in reconciliation decomposition; absent-table guard."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    limiter = HookedLimiter(
        factory, [DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=2)])
    async with limiter.acquire(URL):
        pass
    rec = await reconcile_storage_budget(factory)
    for name in ("rate_domain", "rate_reservation", "rate_waiter"):
        assert name in rec.relation_bytes, f"{name} missing from decomposition"
    assert int(rec.relation_bytes["rate_domain"]) > 0
    assert int(rec.relation_bytes["rate_reservation"]) > 0
    # Guarded when absent: rename one rate table away, reconcile zero-fills.
    async with factory() as session:
        await session.execute(text("ALTER TABLE rate_waiter RENAME TO rate_waiter_bak"))
        await session.commit()
    try:
        rec2 = await reconcile_storage_budget(factory)
        assert int(rec2.relation_bytes["rate_waiter"]) == 0
    finally:
        async with factory() as session:
            await session.execute(text("ALTER TABLE rate_waiter_bak RENAME TO rate_waiter"))
            await session.commit()
    await _invariant_sweep(factory, [seed["source_id"]])


@pytest.mark.asyncio
async def test_g3_advisory_band_helper_is_lock_free(gatec_env) -> None:
    """G3: advisory band read takes no lock (completes under budget lock)."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    async with factory() as holder:
        await holder.execute(text(
            "SELECT epoch FROM storage_budget_state WHERE id = 1 FOR UPDATE"))
        async with factory() as reader:
            band = await asyncio.wait_for(advisory_storage_band(reader), 5)
            assert band is not None and band.accounted_bytes > 0
            await reader.rollback()
        await holder.rollback()
    await _invariant_sweep(factory, [seed["source_id"]])


def test_static_lock_order_audit_cross_system() -> None:
    """Static half of I2: every FOR UPDATE/advisory site maps to merged order."""
    order = MERGED_LOCK_ORDER
    assert order.index("rate_reservation") < order.index("serverless_task_queue")
    assert order.index("serverless_task_queue") < order.index("job")
    b_src = _B_PATH.read_text()
    assert "pg_advisory_xact_lock(hashtextextended(:k, 0))" in b_src
    assert "for key in sorted(set(keys))" in b_src, "C1 locks domains in sorted order"
    read_sql = b_src.split("_READ_DOMAINS_SQL")[1].split(")")[0]
    assert "FOR UPDATE" not in read_sql, "C1 domain read is lock-free"
    from jobindex.db import retention as _ret

    assert "FOR SHARE" in str(_ret._CLAIM_FENCE_SQL)
    assert "serverless_task_queue" in str(_ret._CLAIM_FENCE_SQL)
    ingest_src = inspect.getsource(ingest_listing)
    assert ingest_src.index("validate_persist_claim(") < ingest_src.index("load_jobs()"), \
        "claim validation precedes job locks"
    print(f"static audit vs C1 candidate {B_CANDIDATE_SHA}")


@pytest.mark.asyncio
async def test_e_r05_hole_reproduces_without_persist_validation(gatec_env, monkeypatch) -> None:
    """E-R05 hole proof: with persist-time validation disabled (pre-fix
    behaviour: true-up fences only on the reservation-row token), a
    claim stolen after reserve still persists. C2a/C1 pass only
    because validate_persist_claim closes this hole."""
    factory = gatec_env["factory"]
    seed = await _seed(gatec_env)
    real_reserve = ingestion_module.reserve_admission

    async def stealing_reserve(*args, **kwargs):
        plan = await real_reserve(*args, **kwargs)
        await _steal_claim(factory, seed)
        return plan

    async def no_validation(session, *, task_id, claim_token):
        return True

    monkeypatch.setattr(ingestion_module, "reserve_admission", stealing_reserve)
    monkeypatch.setattr(ingestion_module, "validate_persist_claim", no_validation)
    result = await _run_ingest(factory, seed, [_posting("hole-a")], _ctx(factory, seed))
    assert result.jobs_new == 1, "hole not reproduced: stale worker should persist pre-fix"
    assert len(await _jobs(factory, seed["source_id"])) == 1
    await _invariant_sweep(factory, [seed["source_id"]])
