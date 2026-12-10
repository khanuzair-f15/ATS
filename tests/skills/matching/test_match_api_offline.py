"""Gate 4 API contract tests (offline): HTTP surface + picker.

Covers activation-disabled default, generic error bodies, session
requirement, rate-limit wiring, response schema, and picker ranking
without a database. DB-path behaviour is in test_match_api_db.py.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from tests.skills.matching import gate4_harness as h

from jobindex.api.app import create_app
from jobindex.api.rate_limit import get_local_rate_limiter, get_rate_limiter
from jobindex.skills.matching import shapes
from jobindex.skills.matching.picker import PickerIndex

SESSION = {"X-Match-Session": "gate4-session-token-0001"}


@pytest.fixture(scope="module")
def corpus() -> shapes.Corpus:
    return shapes.generate_corpus(2_000)


def _client(runtime=None, pool=None) -> TestClient:  # type: ignore[no-untyped-def]
    app = create_app()
    app.dependency_overrides[get_rate_limiter] = get_local_rate_limiter
    if runtime is not None:
        app.state.match_runtime = runtime
    if pool is not None:
        app.state.match_pool = pool
    return TestClient(app, raise_server_exceptions=False)


def test_match_disabled_by_default() -> None:
    r = _client().post("/api/match", json={"skill_ids": [1]}, headers=SESSION)
    assert r.status_code == 503
    assert r.json() == {"error": {"code": "MATCH_DISABLED"}}


def test_picker_disabled_by_default() -> None:
    r = _client().get("/api/skills/search", params={"q": "skill"})
    assert r.status_code == 503


def test_session_token_required(corpus) -> None:  # type: ignore[no-untyped-def]
    runtime = h.build_runtime(corpus)
    client = _client(runtime=runtime, pool=object())
    r = client.post("/api/match", json={"skill_ids": [1]})
    assert r.status_code == 400
    assert r.json() == {"error": {"code": "MATCH_SKILL_SET_INVALID"}}


def test_unknown_body_field_rejected(corpus) -> None:  # type: ignore[no-untyped-def]
    runtime = h.build_runtime(corpus)
    client = _client(runtime=runtime, pool=object())
    r = client.post(
        "/api/match", json={"skill_ids": [1], "surprise": 1}, headers=SESSION
    )
    assert r.status_code == 422


def test_quota_class_disabled_defers(corpus) -> None:  # type: ignore[no-untyped-def]
    runtime = h.build_runtime(corpus, quota_enabled=False)
    client = _client(runtime=runtime, pool=object())
    r = client.post(
        "/api/match", json={"skill_ids": list(range(1, 150))}, headers=SESSION
    )
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "MATCH_ADMISSION_FULL"
    assert r.headers.get("retry-after") == "60"


def test_picker_ranking_and_visibility(corpus) -> None:  # type: ignore[no-untyped-def]
    index = PickerIndex(h.build_dictionary(corpus))
    hits = index.search("skill-1", limit=10)
    assert hits and hits[0].skill_id == 1 and hits[0].matched_on == "label"
    alias_hits = index.search("alias-2", limit=5)
    assert alias_hits and alias_hits[0].skill_id == 2
    assert alias_hits[0].matched_on == "alias"
    retired = index.search("skill-13999", limit=5)
    assert all(hit.skill_id != 13999 for hit in retired)
    assert index.search("   ") == ()
    again = index.search("skill-1", limit=10)
    assert again == hits  # deterministic


def test_picker_http(corpus) -> None:  # type: ignore[no-untyped-def]
    runtime = h.build_runtime(corpus)
    client = _client(runtime=runtime, pool=object())
    r = client.get("/api/skills/search", params={"q": "skill-12", "limit": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["dict_version"] == 1
    assert body["hits"] and body["hits"][0]["skill_id"] == 12
    assert set(body["hits"][0]) == {"skill_id", "label", "domain", "matched_on"}
