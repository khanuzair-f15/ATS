"""All extraction methods in the fallback scenarios are local test doubles."""

import asyncio
import json
import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path
from uuid import UUID

import httpx
import pytest

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import AccessRestricted, ConnectorContext, ConnectorParseError
from jobindex.connectors.strategy import (
    Capability,
    ExtractionStrategyManager,
    Health,
    Method,
    Reason,
    Target,
    platform_health,
)
from jobindex.connectors.strategy_greenhouse import reviewed_capabilities

API, FEED, HTML = Method.API, Method.FEED, Method.HTML
TARGET = Target(
    UUID(int=1),
    "fixture",
    Tenant("example", "https://example.test/jobs"),
    frozenset(Method),
    interval=0.01,
)


@dataclass(frozen=True, kw_only=True)
class Post(RawPosting):
    source_id: str
    tenant_key: str
    platform_key: str


def listing(source=TARGET):
    return ListingPage(
        (
            Post(
                external_id="007",
                title="Engineer",
                source_url=source.tenant.entry_url,
                apply_urls=("https://apply.example.test/007?original=yes",),
                platform_key=source.platform,
                source_id=str(source.id),
                tenant_key=source.tenant.tenant_key,
            ),
        ),
        is_last=True,
    )


def error(status, headers=None):
    response = httpx.Response(
        status, headers=headers, request=httpx.Request("GET", "https://fixture.test")
    )
    return httpx.HTTPStatusError("fixture", request=response.request, response=response)


class Clock:
    def __init__(self):
        self.now = 1700000000.0

    async def sleep(self, delay):
        self.now += delay


def scenario(steps, **policy):
    clock, calls = Clock(), []

    def cap(method, answers):
        async def fetch(target):
            calls.append((method, target.id, clock.now))
            value = answers.pop(0)
            if isinstance(value, Exception):
                raise value
            return listing(target) if value == "ok" else value

        return Capability(fetch, method.value, Completeness.FULL, **policy)

    caps = {method: cap(method, answers) for method, answers in steps.items()}
    mgr = ExtractionStrategyManager(
        {"fixture": caps},
        platform_intervals={"fixture": 0.1},
        clock=lambda: clock.now,
        sleep=clock.sleep,
    )
    return mgr, calls, clock


@pytest.mark.parametrize("final", [API, FEED, HTML])
async def test_automatic_priority_and_audit(final, caplog):
    methods = [API, FEED, HTML]
    steps = {m: [error(503), httpx.ReadTimeout("fixture")] for m in methods[: methods.index(final)]}
    steps[final] = ["ok"]
    mgr, calls, _ = scenario(dict(reversed(list(steps.items()))))
    with caplog.at_level(logging.INFO):
        r = await mgr.run(TARGET)
    expected = [m for m in methods[: methods.index(final)] for _ in range(2)] + [final]
    assert [c[0] for c in calls] == [a.method for a in r.attempts] == expected
    assert r.selected == r.last_successful_method == final and r.last_success_at is not None
    assert r.health == (Health.HEALTHY if final == API else Health.DEGRADED)
    assert r.inventory == listing() and r.fallback == (final != API)
    records = [e for e in caplog.records if e.msg == "strategy.attempt"]
    assert [e.sequence for e in records] == list(range(1, len(expected) + 1))
    assert all(e.strategy_run == str(r.run_id) and e.source_id == str(TARGET.id) for e in records)
    assert caplog.records[-1].reason == r.reason


async def test_threshold_across_invocations_and_recovery():
    mgr, _, clock = scenario({API: [error(500), error(500), "ok"], FEED: ["ok", "ok"]}, attempts=1)
    r = await mgr.run(TARGET)
    assert r.reason == Reason.RETRY and r.next_retry_at == clock.now + 1
    assert (await mgr.run(TARGET)).attempts == ()
    clock.now = r.next_retry_at
    r = await mgr.run(TARGET)
    assert r.reason == Reason.FALLBACK and dict(r.method_failures)[API] == 2
    assert (await mgr.run(TARGET)).selected == FEED
    clock.now = dict(r.probe_after)[API]
    r = await mgr.run(TARGET)
    assert r.reason == Reason.RESTORED and r.health == Health.HEALTHY and not r.probe_after


@pytest.mark.parametrize("exc", [error(401), error(403), AccessRestricted("challenge")])
async def test_restriction_latches_one_source_and_never_falls_back(exc):
    mgr, calls, _ = scenario({API: [exc, "ok"], FEED: []})
    r = await mgr.run(TARGET)
    assert r.health == Health.BLOCKED and r.inventory is None
    assert (await mgr.run(TARGET)).attempts == ()
    second = replace(TARGET, id=UUID(int=2))
    assert (await mgr.run(second)).health == Health.HEALTHY
    assert [c[0] for c in calls] == [API, API]


@pytest.mark.parametrize(
    "status,header,seconds",
    [
        (429, "130", 130),
        (429, None, 60),
        (503, "140", 140),
        (429, format_datetime(datetime.fromtimestamp(1700000180, UTC), usegmt=True), 180),
    ],
)
async def test_retry_after_shared_across_sources_and_methods(status, header, seconds):
    mgr, calls, clock = scenario(
        {API: [error(status, {"Retry-After": header} if header else {}), "ok"], FEED: []}
    )
    r = await mgr.run(TARGET)
    assert r.next_retry_at == clock.now + seconds
    assert r.selected == API and r.inventory is None
    other = replace(TARGET, id=UUID(int=2), approved=frozenset({FEED}))
    assert (await mgr.run(other)).reason == Reason.COOLDOWN and len(calls) == 1
    clock.now += seconds
    assert (await mgr.run(TARGET)).selected == API


@pytest.mark.parametrize(
    "bad",
    [
        ListingPage((), is_last=True),
        replace(listing(), next_cursor="more"),
        replace(listing(), is_last=False),
        ConnectorParseError("malformed"),
        json.JSONDecodeError("bad", "", 0),
    ],
)
async def test_exhaustion_never_supplies_partial_closure_evidence(bad):
    mgr, _, _ = scenario({API: [bad, bad], FEED: [ListingPage((), is_last=False)] * 2})
    r = await mgr.run(TARGET)
    assert r.inventory is None and r.health == Health.UNAVAILABLE and r.reason == Reason.EXHAUSTED
    assert len(r.attempts) == 4 and r.consecutive_failures == 1
    assert (await mgr.run(TARGET)).attempts == ()


async def test_wrong_source_aborts_and_unsupported_methods_do_not_count():
    mgr, calls, _ = scenario({API: [listing(replace(TARGET, id=UUID(int=7)))], HTML: []})
    assert (await mgr.run(replace(TARGET, approved=frozenset({FEED})))).reason == Reason.UNSUPPORTED
    r = await mgr.run(TARGET)
    assert len(calls) == 1 and r.reason == Reason.IDENTITY and r.inventory is None
    with pytest.raises(ValueError, match="identity"):
        await mgr.run(replace(TARGET, tenant=Tenant("different", "different")))


async def test_independence_and_windowed_capabilities():
    calls = []

    async def fetch(target):
        calls.append(target.id)
        return listing(target)

    api = Capability(fetch, "shared", Completeness.WINDOWED, threshold=1)
    mgr = ExtractionStrategyManager(
        {"fixture": {API: api, FEED: replace(api, completeness=Completeness.FULL)}}
    )
    r = await mgr.run(TARGET)
    assert r.inventory is None and len(calls) == 1 and r.attempts[0].reason == Reason.PARTIAL


async def test_platform_requires_recent_distinct_source_evidence():
    mgr, _, clock = scenario({API: [error(403), "ok"]})
    a = await mgr.run(TARGET)
    reports = {a.source_id: a}
    assert platform_health(reports, "fixture", now=clock.now, max_age=60) is None
    b = await mgr.run(replace(TARGET, id=UUID(int=2)))
    reports[b.source_id] = b
    assert platform_health(reports, "fixture", now=clock.now, max_age=60) == Health.DEGRADED
    assert platform_health(reports, "fixture", now=clock.now + 61, max_age=60) is None


async def test_platform_lock_observes_pending_rate_limit_before_second_fetch():
    started, release = asyncio.Event(), asyncio.Event()

    async def fetch(target):
        started.set()
        await release.wait()
        raise error(429)

    mgr = ExtractionStrategyManager({"fixture": {API: Capability(fetch, "api", Completeness.FULL)}})
    first = asyncio.create_task(mgr.run(TARGET))
    await started.wait()
    second = asyncio.create_task(mgr.run(replace(TARGET, id=UUID(int=2))))
    release.set()
    a, b = await asyncio.gather(first, second)
    assert len(a.attempts) == 1 and b.reason == Reason.COOLDOWN and not b.attempts


async def test_timeout_cancels_method_and_respects_platform_spacing():
    clock = Clock()

    async def slow(_):
        await asyncio.Event().wait()

    async def feed(target):
        return listing(target)

    mgr = ExtractionStrategyManager(
        {
            "fixture": {
                API: Capability(slow, "a", Completeness.FULL, timeout=0.01, threshold=1),
                FEED: Capability(feed, "b", Completeness.FULL),
            }
        },
        platform_intervals={"fixture": 4},
        clock=lambda: clock.now,
        sleep=clock.sleep,
    )
    r = await mgr.run(TARGET)
    assert [a.reason for a in r.attempts] == [Reason.TIMEOUT, Reason.COMPLETE]
    assert r.attempts[1].at - r.attempts[0].at >= 4


@pytest.mark.parametrize("case", ["ok", "payload", "captcha", "json_challenge"])
async def test_production_greenhouse_catalog_with_mock_http(monkeypatch, case):
    caps = reviewed_capabilities()
    assert list(caps) == ["greenhouse"] and list(caps["greenhouse"]) == [API]
    rows = json.loads((Path(__file__).parents[1] / "fixtures/greenhouse/atlas.json").read_text())
    requests = []

    async def enter(ctx):
        def handle(req):
            requests.append(req)
            if case == "json_challenge":
                return httpx.Response(200, json={"error": "Access denied"})
            if case == "captcha":
                return httpx.Response(200, html="<html><title>Verify you are human</title></html>")
            return httpx.Response(200, json=rows if case == "ok" else {"jobs": [False]})

        ctx._client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        return ctx

    monkeypatch.setattr(ConnectorContext, "__aenter__", enter)
    clock = Clock()
    target = replace(
        TARGET,
        platform="greenhouse",
        tenant=Tenant("atlas", "https://job-boards.greenhouse.io/atlas"),
    )
    r = await ExtractionStrategyManager(caps, clock=lambda: clock.now, sleep=clock.sleep).run(
        target
    )
    assert all(
        str(req.url) == "https://boards-api.greenhouse.io/v1/boards/atlas/jobs?content=true"
        for req in requests
    )
    if case == "ok":
        assert r.health == Health.HEALTHY and len(r.inventory.postings) == 2
        assert r.inventory.postings[0].raw == rows["jobs"][0]
        assert r.inventory.postings[0].apply_urls == (rows["jobs"][0]["absolute_url"],)
    else:
        assert r.inventory is None and len(requests) == (2 if case == "payload" else 1)
        assert r.health == (Health.UNAVAILABLE if case == "payload" else Health.BLOCKED)


async def test_checkpoint_roundtrip_preserves_retry_state_and_blocked_sources():
    mgr, _, clock = scenario({API: [error(500), error(403)]}, attempts=1)
    first = await mgr.run(TARGET)
    other = replace(TARGET, id=UUID(int=3))
    assert (await mgr.run(other)).health == Health.BLOCKED

    async def failing(target):
        raise error(503)

    async def fallback(target):
        return listing(target)

    recovered = ExtractionStrategyManager(
        {
            "fixture": {
                API: Capability(failing, "official", Completeness.FULL, attempts=1),
                FEED: Capability(fallback, "feed", Completeness.FULL),
            }
        },
        checkpoint=mgr.checkpoint(),
        clock=lambda: clock.now,
        sleep=clock.sleep,
    )
    assert (await recovered.run(other)).attempts == ()
    clock.now = first.next_retry_at
    result = await recovered.run(TARGET)
    assert [a.method for a in result.attempts] == [API, FEED]
    assert dict(result.method_failures)[API] == 2


@pytest.mark.parametrize(
    "terminal,reason", [(error(404), Reason.HTTP), (RuntimeError("private"), Reason.ADAPTER)]
)
async def test_terminal_errors_cannot_trigger_alternate_method(terminal, reason, caplog):
    mgr, calls, _ = scenario({API: [terminal], FEED: []}, threshold=1)
    with caplog.at_level(logging.INFO):
        report = await mgr.run(TARGET)
    assert report.reason == reason and len(calls) == 1
    assert report.health == Health.UNAVAILABLE and report.inventory is None
    assert "private" not in caplog.text


async def test_rate_limit_is_not_a_qualifying_failure():
    mgr, _, clock = scenario(
        {API: [error(500), error(429), error(503), "ok"], FEED: []}, attempts=1
    )
    r = await mgr.run(TARGET)
    clock.now = r.next_retry_at
    r = await mgr.run(TARGET)
    clock.now = r.next_retry_at
    r = await mgr.run(TARGET)
    assert r.reason == Reason.RETRY and dict(r.method_failures)[API] == 3
    clock.now = r.next_retry_at
    assert (await mgr.run(TARGET)).reason == Reason.COMPLETE


async def test_cancellation_releases_admission_and_publishes_no_inventory():
    started = asyncio.Event()

    async def hold(target):
        started.set()
        await asyncio.Event().wait()

    mgr = ExtractionStrategyManager({"fixture": {API: Capability(hold, "api", Completeness.FULL)}})
    task = asyncio.create_task(mgr.run(TARGET))
    await started.wait()
    with pytest.raises(RuntimeError, match="active"):
        mgr.checkpoint()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert mgr.checkpoint()
