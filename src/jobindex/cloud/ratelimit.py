"""PostgreSQL-backed distributed rate limiter (JI-PROMPT-2026-12-08-01 Gate 2).

Gate 1B Option 1A: per-request reservations with atomic multi-domain
admission (M24). Replaces the process-local limiter's role in the
extraction path: pacing state lives in PostgreSQL, so it persists
across worker/invocation boundaries (M14) and is shared by every
worker (PERF-2026-12-07-06). Slot leasing is NOT implemented; it
remains a fallback requiring evidence and separate selection.

Admission mathematics (token-bucket form, per domain i):
  avail_i(t) = min(burst_i, tokens_i + rate_i * (t - updated_at_i))
  eligible_i = earliest t with avail_i(t) >= 1, raised to each floor:
    strict spacing: next_slot_at_i + min_spacing_i and
                    last_dispatch_at_i + min_spacing_i
    polling floor:  next_slot_at_i + poll_interval_i
    cooldown:       cooldown_until_i
    daily quota:    next UTC midnight when today's quota is exhausted
  T = max_i eligible_i  (the mutually eligible dispatch time)
  T past the deadline -> reject, update nothing (M15).
  Else, in one short transaction: tokens_i := avail_i(T) - 1,
  updated_at_i := T, next_slot_at_i := T, daily quota consumed,
  fairness counters bumped, reservation row inserted.

Concurrency: domain rows are locked ``SELECT ... FOR UPDATE`` in
fixed ``domain_key`` order (deadlock-free by construction; see
lock-deadlock-prevention). Transactions are short and never span a
network wait (lock-short-transactions): the caller sleeps until T
with no connection held, then revalidates at dispatch time (M16).

Dispatch-time revalidation (M16/M28) is a separate claim from
admission correctness: the reservation must still be live, its
fencing token must match, the owning task claim must still be
current (M19 stale-worker fencing), no domain may be in cooldown,
strict-spacing domains must also respect spacing from the last
*actual* dispatch, and concurrency caps must have a free slot.
A reservation that cannot dispatch within its grace window
(``min(50 ms, 0.2 / max_rate)``) expires and the caller re-reserves;
the wasted slot only ever slows the aggregate rate. No guaranteed
maximum race window is claimed from measurements (M28): admission
correctness, observed dispatch pacing, and residual races are
reported separately at Gate 2B.

Fairness: admission is gated by a waiter queue. A source may admit
only when it heads the queue for every domain it touches; queue
order is round-robin (fewest admissions on that domain first), then
enqueue time, with aging promotion for waiters older than
``AGING_WINDOW_S``. Per-source claim exclusion (M5) is unchanged and
still enforced by the task queue.

Fail-closed: any database error propagates; callers must not
dispatch. Hosted behaviour is not measured by this module's tests
(M29); all Gate 2/2B evidence is disposable local PostgreSQL.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jobindex.connectors.context import DeadlineExceeded

__all__ = [
    "DomainConfig",
    "LimiterStats",
    "PgRateLimiter",
    "RateLimitRejected",
    "StaleWorker",
    "domain_keys_for",
    "grace_s",
    "host_of",
    "platform_caps",
]

EPS = 1e-9
AGING_WINDOW_S = 30.0
WAITER_POLL_S = 0.02
RESERVATION_RETENTION_S = 600.0
WAITER_RETENTION_S = 300.0
DEFAULT_RATE_RPS = 0.5
MAX_COOLDOWN_S = 300.0


class RateLimitRejected(Exception):
    """Admission cannot fit before the deadline; nothing was consumed."""

    def __init__(self, earliest: datetime) -> None:
        super().__init__(f"rate-limit admission exceeds deadline; earliest {earliest}")
        self.earliest = earliest


class StaleWorker(Exception):
    """The task claim fencing check failed; this worker must not dispatch."""

    stale_worker = True  # retry policies must never retry a fenced worker


@dataclass(frozen=True)
class DomainConfig:
    """One quota domain's constraint set (distinct semantics, M17)."""

    key: str
    kind: str  # source | host | platform | shared
    rate_rps: float = DEFAULT_RATE_RPS
    burst: int = 1
    max_concurrency: int | None = None
    daily_quota: int | None = None
    min_spacing_s: float | None = None
    poll_interval_s: float | None = None
    crawl_delay_s: float | None = None

    @property
    def effective_spacing_s(self) -> float | None:
        """Spacing floor incl. robots Crawl-delay (D7 gap G3).

        Crawl-delay is binding on the public route: it floors the
        minimum spacing and caps the sustained rate at 1/delay.
        """
        floors = [
            v for v in (self.min_spacing_s, self.crawl_delay_s) if v is not None
        ]
        return max(floors) if floors else None

    @property
    def effective_rate_rps(self) -> float:
        if self.crawl_delay_s:
            return min(self.rate_rps, 1.0 / float(self.crawl_delay_s))
        return self.rate_rps


# Documented caps from the Gate 1B domain table
# (gate1b/quota_domain_evidence.md). Undocumented platforms use the
# initial 0.5 rps platform+host default pending U-03 vendor evidence;
# the default is an operating default, not permanent policy, and no
# PostgreSQL benchmark justifies raising an upstream quota.
_PLATFORM_CAPS: dict[str, dict[str, Any]] = {
    # Crawl-delay 10 (robots, verified) — binding on the public route.
    "csod": {"rate_rps": 0.1, "min_spacing_s": 10.0, "crawl_delay_s": 10.0},
    "leverco": {"rate_rps": 1.0, "min_spacing_s": 1.0},
    "smartrecruiters": {"rate_rps": 10.0, "max_concurrency": 8},
    "jazzhr": {"rate_rps": 4.0},  # 240/min keyed (API ceiling, zero headroom)
    # 100 requests / 5 min per egress IP (B4 research; jsapi
    # applicability unverified — cap conservatively until confirmed).
    "trakstar": {"rate_rps": 100.0 / 300.0},
    # Boards declaring Crawl-delay 10 (B4 research): floor pending the
    # per-board robots read at activation, which may only tighten.
    "jobiqo": {"crawl_delay_s": 10.0},
    "talenetic": {"crawl_delay_s": 10.0},
}

# Self-hosted board engines (Gate 1B selection; D7 gap G1): source +
# host domains only — a platform domain would serialize unrelated
# boards against each other. JobKit is a board engine with per-board
# canonical hosts, treated as self-hosted.
SELF_HOSTED_PLATFORMS = frozenset({"wpjobmanager", "ejobsitesoftwarecom", "jobkit"})

# Shared operator/IP cores (Gate 1B; D7 gap G2): provisioned by
# default so the shared domain cannot silently vanish; an explicit
# source.config["shared_domain_key"] overrides.
SHARED_CORE_KEYS: dict[str, str] = {
    "applicantpro": "applicantpro-isolvedhire-core",
    "isolvedhire": "applicantpro-isolvedhire-core",
    "comeet": "comeet-operator",
}
_SOURCE_CAPS: dict[str, dict[str, Any]] = {
    "jazzhr": {"poll_interval_s": 86400.0},  # feed once/day/account
    "personio": {"poll_interval_s": 900.0},  # <=1 poll/15min/board
    "hirebridge": {"poll_interval_s": 86400.0},  # <=1/day, inferred (U-03)
    "jobvite": {"daily_quota": 500},
}


def platform_caps(platform_key: str) -> dict[str, Any]:
    return dict(_PLATFORM_CAPS.get(platform_key, {}))


def host_of(url: str) -> str:
    """Actual request host for attribution (lowercase hostname[:port]).

    Trailing-dot FQDNs canonicalize to the bare host (D7 gap G4) so
    ``host.`` and ``host`` cannot split into two domains.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError(f"URL has no host: {url!r}")
    port = parsed.port
    default = 443 if parsed.scheme == "https" else 80
    return host if port is None or port == default else f"{host}:{port}"


def domain_keys_for(
    *,
    source_id: str,
    platform_key: str,
    url: str,
    shared_key: str | None = None,
) -> list[str]:
    keys = [f"source:{source_id}", f"host:{host_of(url)}", f"platform:{platform_key}"]
    if shared_key:
        keys.append(f"shared:{shared_key}")
    return sorted(set(keys))


def grace_s(max_rate_rps: float) -> float:
    """Dispatch grace: min(50 ms, 0.2 / max_rate) (Gate 1B selection)."""
    if max_rate_rps <= 0:
        return 0.05
    return min(0.05, 0.2 / max_rate_rps)


@dataclass
class LimiterStats:
    """Gate 2B accounting: every attempt, not only successful dispatches."""

    admission_attempts: int = 0
    admissions: int = 0
    rejections: int = 0
    readmits: int = 0
    fairness_waits: int = 0
    revalidation_txns: int = 0
    cooldowns_set: int = 0
    dispatches: int = 0
    stale_fences: int = 0
    transactions: int = 0


@dataclass
class _Permit:
    reservation_id: uuid.UUID
    fencing_token: uuid.UUID
    dispatch_at: datetime
    expires_at: datetime
    domain_keys: list[str]
    stats: LimiterStats = field(default_factory=LimiterStats)
    dispatch_mark: datetime | None = None
    send_margin_s: float = 0.0


def strict_send_margin_s(max_min_spacing_s: float | None) -> float:
    """Dispatch-only send margin for strict minimum-spacing domains.

    Gate 2B spacing evidence (gate2b-spacing/REPORT.md): reservation
    marks are spaced >= nominal, but receive gap = mark gap +
    mark-to-send lag differential, shrinking gaps by up to 66 ms
    locally (worst 0.9336 s at 1.0 s nominal). Holding the send until
    mark + margin makes the differential negligible when the margin
    exceeds it; >=100 ms for 1 s domains per the experiment. Sized
    from local measurements; hosted re-measurement required before
    strict-spacing acceptance (M28: no guaranteed maximum race window
    is claimed from measurements alone).
    """
    if max_min_spacing_s is None:
        return 0.0
    return min(0.25, max(0.1, 0.1 * float(max_min_spacing_s)))


def _avail(t: datetime, tokens: float, updated_at: datetime, rate: float, burst: int) -> float:
    return min(float(burst), tokens + rate * (t - updated_at).total_seconds())


def _eligible(now: datetime, row: dict[str, Any]) -> datetime:
    rate = float(row["rate_rps"])
    burst = int(row["burst"])
    avail = _avail(now, float(row["tokens"]), row["updated_at"], rate, burst)
    t = now if avail >= 1.0 - EPS else now + timedelta(seconds=(1.0 - avail) / rate)
    spacing = row["min_spacing_s"]
    if spacing is not None:
        for anchor in (row["next_slot_at"], row["last_dispatch_at"]):
            # '-infinity' anchors come back naive from asyncpg; skip them.
            if anchor is not None and anchor.year > 1000:
                t = max(t, anchor + timedelta(seconds=float(spacing)))
    poll = row["poll_interval_s"]
    if poll is not None and row["next_slot_at"] is not None and row["next_slot_at"].year > 1000:
        t = max(t, row["next_slot_at"] + timedelta(seconds=float(poll)))
    if row["cooldown_until"] is not None:
        t = max(t, row["cooldown_until"])
    quota = row["daily_quota"]
    if (
        quota is not None
        and row["quota_day"] == now.date()
        and int(row["quota_used"]) >= int(quota)
    ):
        t = max(t, datetime(now.year, now.month, now.day, tzinfo=UTC) + timedelta(days=1))
    return t


_LOCK_DOMAINS_SQL = text(
    """
    SELECT domain_key, kind, rate_rps, burst, max_concurrency, daily_quota,
           min_spacing_s, poll_interval_s, tokens, updated_at, next_slot_at,
           last_dispatch_at, cooldown_until, generation, quota_day, quota_used,
           inflight
    FROM rate_domain
    WHERE domain_key = ANY(CAST(:keys AS text[]))
    ORDER BY domain_key
    FOR UPDATE
    """
)

_UPSERT_DOMAIN_SQL = text(
    """
    INSERT INTO rate_domain (
        domain_key, kind, rate_rps, burst, max_concurrency, daily_quota,
        min_spacing_s, poll_interval_s, tokens, updated_at
    ) VALUES (
        :key, :kind, :rate, :burst, :conc, :quota, :spacing, :poll,
        :tokens, clock_timestamp()
    )
    ON CONFLICT (domain_key) DO UPDATE SET
        rate_rps = EXCLUDED.rate_rps, burst = EXCLUDED.burst,
        max_concurrency = EXCLUDED.max_concurrency,
        daily_quota = EXCLUDED.daily_quota,
        min_spacing_s = EXCLUDED.min_spacing_s,
        poll_interval_s = EXCLUDED.poll_interval_s
    """
)

_HEAD_CHECK_SQL = text(
    """
    SELECT w.id, w.source_id, w.domain_keys, w.enqueued_at,
           COALESCE(d.admissions_total, 0) AS admissions
    FROM rate_waiter w
    LEFT JOIN rate_domain d ON d.domain_key = 'source:' || w.source_id::text
    WHERE :domain_key = ANY(w.domain_keys)
    ORDER BY (w.enqueued_at <= clock_timestamp() - make_interval(secs => :aging)) DESC,
             COALESCE(d.admissions_total, 0) ASC, w.enqueued_at ASC, w.id ASC
    LIMIT 1
    """
)


class PgRateLimiter:
    """Distributed limiter bound to one source/platform identity.

    One instance per task (worker-built). ``session_factory`` must
    yield independent short transactions; the limiter never holds a
    session across a sleep.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        source_id: str,
        platform_key: str,
        source_rate_rps: float = DEFAULT_RATE_RPS,
        source_max_concurrency: int = 1,
        shared_key: str | None = None,
        task_id: int | None = None,
        claim_token: str | None = None,
        stats: LimiterStats | None = None,
    ) -> None:
        self._factory = session_factory
        self.source_id = source_id
        self.platform_key = platform_key
        self.source_rate_rps = max(0.1, source_rate_rps)
        self.source_max_concurrency = max(1, source_max_concurrency)
        # G2: shared-core platforms provision their shared domain by
        # default; explicit shared_key (source onboarding) overrides.
        self.shared_key = shared_key or SHARED_CORE_KEYS.get(platform_key)
        self.task_id = task_id
        self.claim_token = claim_token
        self.stats = stats or LimiterStats()
        self._ensured: set[str] = set()

    # -- domain provisioning -------------------------------------------------

    def _configs_for(self, url: str) -> list[DomainConfig]:
        caps = platform_caps(self.platform_key)
        source_caps = dict(_SOURCE_CAPS.get(self.platform_key, {}))
        configs = [
            DomainConfig(
                key=f"source:{self.source_id}", kind="source",
                rate_rps=self.source_rate_rps,
                max_concurrency=self.source_max_concurrency,
                **{k: v for k, v in source_caps.items()},
            ),
            DomainConfig(key=f"host:{host_of(url)}", kind="host", **caps),
        ]
        # G1: self-hosted board engines get source + host only; a
        # platform domain would serialize unrelated boards.
        if self.platform_key not in SELF_HOSTED_PLATFORMS:
            configs.append(
                DomainConfig(key=f"platform:{self.platform_key}", kind="platform", **caps)
            )
        if self.shared_key:
            configs.append(DomainConfig(key=f"shared:{self.shared_key}", kind="shared", **caps))
        return configs

    async def ensure_domains(self, configs: list[DomainConfig]) -> None:
        # Sorted key order: concurrent upserts lock rows in the same
        # order as admission, so ensure cannot deadlock against it.
        missing = sorted(
            (c for c in configs if c.key not in self._ensured), key=lambda c: c.key
        )
        if not missing:
            return
        async with self._factory() as session:
            for c in missing:
                await session.execute(
                    _UPSERT_DOMAIN_SQL,
                    {
                        "key": c.key, "kind": c.kind, "rate": c.effective_rate_rps,
                        "burst": c.burst, "conc": c.max_concurrency,
                        "quota": c.daily_quota, "spacing": c.effective_spacing_s,
                        "poll": c.poll_interval_s, "tokens": float(c.burst),
                    },
                )
            await session.commit()
        self.stats.transactions += 1
        self._ensured.update(c.key for c in missing)

    # -- admission -----------------------------------------------------------

    async def _admit_once(
        self, keys: list[str], waiter_id: uuid.UUID, remaining_s: float
    ) -> _Permit | None:
        """One admission attempt. None = not fairness head (retry after sleep)."""
        self.stats.admission_attempts += 1
        async with self._factory() as session:
            async with session.begin():
                rows = [
                    dict(r)
                    for r in (
                        await session.execute(_LOCK_DOMAINS_SQL, {"keys": keys})
                    ).mappings()
                ]
                if len(rows) != len(keys):
                    raise RuntimeError(f"missing rate domains: {keys}")
                now = (
                    await session.execute(text("SELECT clock_timestamp()"))
                ).scalar_one()
                for key in keys:
                    head = (
                        await session.execute(
                            _HEAD_CHECK_SQL, {"domain_key": key, "aging": AGING_WINDOW_S}
                        )
                    ).mappings().first()
                    if head is None or head["id"] != waiter_id:
                        self.stats.fairness_waits += 1
                        return None
                dispatch_at = max(_eligible(now, r) for r in rows)
                if (dispatch_at - now).total_seconds() > remaining_s:
                    await session.execute(
                        text("DELETE FROM rate_waiter WHERE id = :id"), {"id": waiter_id}
                    )
                    self.stats.rejections += 1
                    raise RateLimitRejected(dispatch_at)
                for r in rows:
                    new_tokens = (
                        _avail(dispatch_at, float(r["tokens"]), r["updated_at"],
                               float(r["rate_rps"]), int(r["burst"])) - 1.0
                    )
                    quota_used = int(r["quota_used"])
                    quota_day = r["quota_day"]
                    if r["daily_quota"] is not None:
                        if quota_day != now.date():
                            quota_day, quota_used = now.date(), 1
                        else:
                            quota_used += 1
                    await session.execute(
                        text(
                            """
                            UPDATE rate_domain
                            SET tokens = :tokens, updated_at = :t, next_slot_at = :t,
                                quota_day = :qday, quota_used = :qused
                            WHERE domain_key = :key
                            """
                        ),
                        {"tokens": new_tokens, "t": dispatch_at, "key": r["domain_key"],
                         "qday": quota_day, "qused": quota_used},
                    )
                await session.execute(
                    text(
                        "UPDATE rate_domain SET admissions_total = admissions_total + 1, "
                        "last_admitted_at = :now WHERE domain_key = :skey"
                    ),
                    {"now": now, "skey": f"source:{self.source_id}"},
                )
                max_rate = max(float(r["rate_rps"]) for r in rows)
                reservation_id = uuid.uuid4()
                fencing_token = uuid.uuid4()
                expires_at = dispatch_at + timedelta(seconds=grace_s(max_rate))
                await session.execute(
                    text(
                        """
                        INSERT INTO rate_reservation (
                            id, source_id, task_id, claim_token, fencing_token,
                            domain_keys, dispatch_at, expires_at, state
                        ) VALUES (
                            :id, CAST(:source AS uuid), :task, CAST(:claim AS uuid),
                            :fence, CAST(:keys AS text[]), :t, :exp, 'reserved'
                        )
                        """
                    ),
                    {
                        "id": reservation_id, "source": self.source_id,
                        "task": self.task_id, "claim": self.claim_token,
                        "fence": fencing_token, "keys": keys,
                        "t": dispatch_at, "exp": expires_at,
                    },
                )
                await session.execute(
                    text("DELETE FROM rate_waiter WHERE id = :id"), {"id": waiter_id}
                )
        self.stats.transactions += 1
        self.stats.admissions += 1
        if self.stats.admissions % 64 == 0:
            await self.prune()
        return _Permit(reservation_id, fencing_token, dispatch_at, expires_at, keys, self.stats)

    async def _admit(self, keys: list[str], deadline: float | None) -> _Permit:
        waiter_id = uuid.uuid4()
        async with self._factory() as session:
            await session.execute(
                text(
                    "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                    "VALUES (:id, CAST(:source AS uuid), CAST(:keys AS text[]))"
                ),
                {"id": waiter_id, "source": self.source_id, "keys": keys},
            )
            await session.commit()
        self.stats.transactions += 1
        try:
            while True:
                remaining = (
                    float("inf") if deadline is None else deadline - time.monotonic()
                )
                if remaining <= 0:
                    raise DeadlineExceeded("rate-limit admission exceeds deadline")
                permit = await self._admit_once(keys, waiter_id, remaining)
                if permit is not None:
                    return permit
                await asyncio.sleep(WAITER_POLL_S)
        except BaseException:
            async with self._factory() as session:
                await session.execute(
                    text("DELETE FROM rate_waiter WHERE id = :id"), {"id": waiter_id}
                )
                await session.commit()
            raise

    # -- dispatch revalidation ------------------------------------------------

    async def _revalidate(self, permit: _Permit) -> str:
        """'dispatch' now, 'retry' shortly (spacing/concurrency), or
        'expired' (re-reserve)."""
        self.stats.revalidation_txns += 1
        async with self._factory() as session:
            async with session.begin():
                # Global lock order (Gate C merged order, Track E joint
                # review 2026-12-08): storage_budget_state →
                # retention_state → rate_domain (key order) →
                # rate_reservation → job → job_cluster →
                # job_occurrence → change_event → job_tombstone →
                # storage_admission_reservation. This module locks only
                # rate_domain rows first (key order), then
                # the reservation row — every limiter transaction follows
                # it, so no lock cycle can form.
                rows = [
                    dict(r)
                    for r in (
                        await session.execute(
                            _LOCK_DOMAINS_SQL, {"keys": permit.domain_keys}
                        )
                    ).mappings()
                ]
                res = (
                    await session.execute(
                        text(
                            "SELECT state, fencing_token, expires_at FROM rate_reservation "
                            "WHERE id = :id FOR UPDATE"
                        ),
                        {"id": permit.reservation_id},
                    )
                ).mappings().first()
                if (
                    res is None
                    or res["state"] != "reserved"
                    or res["fencing_token"] != permit.fencing_token
                ):
                    return "expired"
                now = (
                    await session.execute(text("SELECT clock_timestamp()"))
                ).scalar_one()
                if now > res["expires_at"]:
                    # Past grace: dispatching late is still ordered (and
                    # therefore safe) iff no later slot on a shared
                    # domain has come due; crossing that slot would
                    # bunch dispatches, so only then expire. Without
                    # this, wake lateness above grace livelocks under
                    # load (every dispatch expires, none progresses).
                    next_slot = (
                        await session.execute(
                            text(
                                """
                                SELECT min(dispatch_at) FROM rate_reservation
                                WHERE state IN ('reserved', 'dispatched', 'completed')
                                  AND id <> :id
                                  AND dispatch_at > :t
                                  AND domain_keys && CAST(:keys AS text[])
                                """
                            ),
                            {"id": permit.reservation_id, "t": permit.dispatch_at,
                             "keys": permit.domain_keys},
                        )
                    ).scalar_one()
                    if next_slot is not None and now >= next_slot:
                        await session.execute(
                            text("UPDATE rate_reservation SET state = 'expired' WHERE id = :id"),
                            {"id": permit.reservation_id},
                        )
                        return "expired"
                if self.task_id is not None and self.claim_token is not None:
                    claim = (
                        await session.execute(
                            text(
                                "SELECT state, claim_token FROM serverless_task_queue "
                                "WHERE id = :id"
                            ),
                            {"id": self.task_id},
                        )
                    ).mappings().first()
                    if (
                        claim is None
                        or claim["state"] != "running"
                        or str(claim["claim_token"]) != str(self.claim_token)
                    ):
                        await session.execute(
                            text(
                                "UPDATE rate_reservation SET state = 'cancelled' WHERE id = :id"
                            ),
                            {"id": permit.reservation_id},
                        )
                        self.stats.stale_fences += 1
                        raise StaleWorker("task claim no longer current")
                for r in rows:
                    if r["cooldown_until"] is not None and r["cooldown_until"] > now:
                        await session.execute(
                            text(
                                "UPDATE rate_reservation SET state = 'expired' WHERE id = :id"
                            ),
                            {"id": permit.reservation_id},
                        )
                        return "expired"
                    spacing = r["min_spacing_s"]
                    if (
                        spacing is not None
                        and r["last_dispatch_at"] is not None
                        and now < r["last_dispatch_at"] + timedelta(seconds=float(spacing))
                    ):
                        return "retry"  # caller sleeps briefly, then re-checks
                    cap = r["max_concurrency"]
                    if cap is not None and int(r["inflight"]) >= int(cap):
                        return "retry"
                await session.execute(
                    text(
                        "UPDATE rate_reservation SET state = 'dispatched', "
                        "dispatched_at = clock_timestamp() WHERE id = :id"
                    ),
                    {"id": permit.reservation_id},
                )
                await session.execute(
                    text(
                        "UPDATE rate_domain SET inflight = inflight + 1, "
                        "last_dispatch_at = clock_timestamp() "
                        "WHERE domain_key = ANY(CAST(:keys AS text[]))"
                    ),
                    {"keys": permit.domain_keys},
                )
                # Record the dispatch mark so acquire() can enforce the
                # strict-spacing send margin (Gate 2B spacing evidence:
                # receive gap = mark gap + mark-to-send lag differential;
                # a dispatch-only margin absorbs the differential).
                # Margin derives from the DB rows (authoritative), not
                # the caller's configs.
                permit.dispatch_mark = (
                    await session.execute(text("SELECT clock_timestamp()"))
                ).scalar_one()
                permit.send_margin_s = strict_send_margin_s(
                    max(
                        (float(r["min_spacing_s"]) for r in rows if r["min_spacing_s"]),
                        default=None,
                    )
                )
        self.stats.transactions += 1
        self.stats.dispatches += 1
        return "dispatch"

    async def _finish(self, permit: _Permit, *, dispatched: bool) -> None:
        async with self._factory() as session:
            async with session.begin():
                # Global lock order: domains (key order) before reservation.
                await session.execute(_LOCK_DOMAINS_SQL, {"keys": permit.domain_keys})
                if dispatched:
                    # Post-send anchoring (Gate 2B spacing): re-stamp
                    # last_dispatch_at at send completion so the next
                    # worker's spacing floor anchors on the actual
                    # send, not the pre-send mark. Combined with the
                    # dispatch-only margin (covers the in-flight
                    # window), observed gaps stay >= nominal whenever
                    # the predecessor has finished.
                    await session.execute(
                        text(
                            "UPDATE rate_domain SET inflight = GREATEST(inflight - 1, 0), "
                            "last_dispatch_at = clock_timestamp() "
                            "WHERE domain_key = ANY(CAST(:keys AS text[]))"
                        ),
                        {"keys": permit.domain_keys},
                    )
                    await session.execute(
                        text(
                            "UPDATE rate_reservation SET state = 'completed' "
                            "WHERE id = :id AND state = 'dispatched'"
                        ),
                        {"id": permit.reservation_id},
                    )
                else:
                    await session.execute(
                        text(
                            "UPDATE rate_reservation SET state = 'cancelled' "
                            "WHERE id = :id AND state = 'reserved'"
                        ),
                        {"id": permit.reservation_id},
                    )
        self.stats.transactions += 1

    # -- public API ------------------------------------------------------------

    @asynccontextmanager
    async def acquire(
        self, url: str, deadline: float | None = None
    ) -> AsyncIterator[_Permit]:
        """Admit, wait connection-free, revalidate, dispatch, release.

        Mirrors the legacy limiter's contract: raises DeadlineExceeded
        (consuming nothing) when admission cannot fit, and
        StaleWorker when the task claim fence fails (M19).
        """
        configs = self._configs_for(url)
        await self.ensure_domains(configs)
        keys = sorted(c.key for c in configs)
        readmits = 0
        while True:
            try:
                permit = await self._admit(keys, deadline)
            except RateLimitRejected as exc:
                raise DeadlineExceeded(str(exc)) from exc
            wait = (permit.dispatch_at - datetime.now(UTC)).total_seconds()
            if wait > 0:
                if deadline is not None and time.monotonic() + wait > deadline:
                    await self._finish(permit, dispatched=False)
                    raise DeadlineExceeded("rate-limit wait exceeds deadline")
                await asyncio.sleep(wait)  # no connection held (M18)
            dispatched = False
            # Deadline pre-check uses the margin cap (0.25 s) when the
            # configs indicate a strict-spacing domain; the exact
            # margin derives from DB rows at revalidation time.
            margin_cap_s = (
                0.25
                if any(c.min_spacing_s for c in configs)
                else 0.0
            )
            try:
                while True:
                    # Do not stamp a dispatch mark whose margin wait
                    # would cross the deadline; re-reserve instead.
                    if (
                        deadline is not None
                        and time.monotonic() + margin_cap_s > deadline
                    ):
                        break
                    verdict = await self._revalidate(permit)
                    if verdict == "dispatch":
                        dispatched = True
                        break
                    if verdict == "expired":
                        break
                    # Spacing/concurrency not yet satisfiable: brief
                    # connection-free pause, bounded by the deadline.
                    if deadline is not None and time.monotonic() >= deadline:
                        break
                    await asyncio.sleep(0.005)
                if not dispatched:
                    await self._finish(permit, dispatched=False)
                    readmits += 1
                    self.stats.readmits += 1
                    if deadline is not None and time.monotonic() >= deadline:
                        raise DeadlineExceeded("rate-limit re-reserve exceeds deadline")
                    continue
                if permit.send_margin_s > 0 and permit.dispatch_mark is not None:
                    # Hold the send until mark + margin (connection-free)
                    # so mark-to-send lag differentials cannot shrink
                    # the observed gap below nominal spacing.
                    hold = (
                        permit.dispatch_mark
                        + timedelta(seconds=permit.send_margin_s)
                        - datetime.now(UTC)
                    ).total_seconds()
                    if hold > 0:
                        await asyncio.sleep(hold)
                yield permit
                return
            finally:
                await self._finish(permit, dispatched=dispatched)

    async def note_rate_limited(
        self, url: str, retry_after_s: float | None
    ) -> float:
        """Propagate a 429 as a shared cooldown on host+platform (+shared).

        G5 composition: the domain cooldown is capped at MAX_COOLDOWN_S;
        a longer Retry-After is returned to the caller as the required
        run deferral so domain cooldown + deferral never admits early.
        Returns the full Retry-After seconds the caller must defer.
        """
        requested = max(retry_after_s or 1.0, 0.1)
        seconds = min(requested, MAX_COOLDOWN_S)
        keys = [f"host:{host_of(url)}"]
        if self.platform_key not in SELF_HOSTED_PLATFORMS:
            keys.append(f"platform:{self.platform_key}")
        if self.shared_key:
            keys.append(f"shared:{self.shared_key}")
        async with self._factory() as session:
            await session.execute(
                text(
                    """
                    UPDATE rate_domain
                    SET cooldown_until = GREATEST(
                            COALESCE(cooldown_until, '-infinity'::timestamptz),
                            clock_timestamp() + make_interval(secs => :secs)),
                        generation = generation + 1
                    WHERE domain_key = ANY(CAST(:keys AS text[]))
                    """
                ),
                {"secs": seconds, "keys": keys},
            )
            await session.commit()
        self.stats.transactions += 1
        self.stats.cooldowns_set += 1
        return requested

    async def snapshot(self, url: str) -> tuple[float, float, float]:
        """(available_tokens, rate, burst) for the URL's host domain."""
        await self.ensure_domains(self._configs_for(url))
        key = f"host:{host_of(url)}"
        async with self._factory() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT tokens, updated_at, rate_rps, burst, "
                        "clock_timestamp() AS now FROM rate_domain WHERE domain_key = :key"
                    ),
                    {"key": key},
                )
            ).mappings().first()
        self.stats.transactions += 1
        if row is None:  # pragma: no cover - ensured above
            return 1.0, DEFAULT_RATE_RPS, 1.0
        avail = _avail(row["now"], float(row["tokens"]), row["updated_at"],
                       float(row["rate_rps"]), int(row["burst"]))
        return avail, float(row["rate_rps"]), float(row["burst"])

    async def prune(self) -> dict[str, int]:
        """Expire stale reservations and delete aged history (storage bound)."""
        async with self._factory() as session:
            async with session.begin():
                expired = await session.execute(
                    text(
                        "UPDATE rate_reservation SET state = 'expired' "
                        "WHERE state = 'reserved' AND expires_at < clock_timestamp()"
                    )
                )
                deleted = await session.execute(
                    text(
                        "DELETE FROM rate_reservation "
                        "WHERE state IN ('completed', 'expired', 'cancelled') "
                        "AND created_at < clock_timestamp() - make_interval(secs => :ret)"
                    ),
                    {"ret": RESERVATION_RETENTION_S},
                )
                waiters = await session.execute(
                    text(
                        "DELETE FROM rate_waiter "
                        "WHERE enqueued_at < clock_timestamp() - make_interval(secs => :ret)"
                    ),
                    {"ret": WAITER_RETENTION_S},
                )
        self.stats.transactions += 1
        return {
            "expired": cast("CursorResult[Any]", expired).rowcount or 0,
            "deleted": cast("CursorResult[Any]", deleted).rowcount or 0,
            "waiters_deleted": cast("CursorResult[Any]", waiters).rowcount or 0,
        }
