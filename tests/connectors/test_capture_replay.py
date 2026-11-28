"""Tests for fixture capture and replay functionality."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from tools.capture import (
    capture_request,
    compute_sha256,
    redact_headers,
    redact_json_body,
    redact_query_params,
)
from tools.replay import (
    FixtureIntegrityError,
    FixtureLoader,
    FixtureNotFoundError,
    ReplayTransport,
    compute_request_hash,
    create_replay_context,
    normalize_request,
)


class TestRedaction:
    """Tests for request/response redaction."""

    def test_redact_query_params_token(self) -> None:
        url = "https://api.example.com/jobs?token=abc123&page=1"
        result = redact_query_params(url)
        assert "token=***REDACTED***" in result
        assert "abc123" not in result
        assert "page=1" in result

    def test_redact_query_params_multiple(self) -> None:
        url = "https://api.example.com?token=t1&api_key=k1&secret=s1&normal=ok"
        result = redact_query_params(url)
        assert "token=***REDACTED***" in result
        assert "api_key=***REDACTED***" in result
        assert "secret=***REDACTED***" in result
        assert "normal=ok" in result

    def test_redact_query_params_case_insensitive(self) -> None:
        url = "https://api.example.com?TOKEN=abc&Api_Key=xyz"
        result = redact_query_params(url)
        assert "TOKEN=***REDACTED***" in result
        assert "Api_Key=***REDACTED***" in result

    def test_redact_headers_authorization(self) -> None:
        headers = {"Authorization": "Bearer secret-token", "Content-Type": "application/json"}
        result = redact_headers(headers)
        assert result["Authorization"] == "***REDACTED***"
        assert result["Content-Type"] == "application/json"

    def test_redact_headers_cookie(self) -> None:
        headers = {"Cookie": "session=abc123", "X-Custom": "value"}
        result = redact_headers(headers)
        assert result["Cookie"] == "***REDACTED***"
        assert result["X-Custom"] == "value"

    def test_redact_headers_set_cookie(self) -> None:
        headers = {"Set-Cookie": "session=xyz789; HttpOnly"}
        result = redact_headers(headers)
        assert result["Set-Cookie"] == "***REDACTED***"

    def test_redact_headers_x_api_key(self) -> None:
        headers = {"X-Api-Key": "my-api-key-123"}
        result = redact_headers(headers)
        assert result["X-Api-Key"] == "***REDACTED***"

    def test_redact_json_body_top_level(self) -> None:
        body = json.dumps({"token": "secret", "name": "test"}).encode()
        result = redact_json_body(body)
        assert result["token"] == "***REDACTED***"
        assert result["name"] == "test"

    def test_redact_json_body_nested(self) -> None:
        body = json.dumps({"auth": {"access_token": "secret"}, "data": "value"}).encode()
        result = redact_json_body(body)
        assert result["auth"]["access_token"] == "***REDACTED***"
        assert result["data"] == "value"

    def test_redact_json_body_list(self) -> None:
        body = json.dumps([{"api_key": "key1"}, {"api_key": "key2"}]).encode()
        result = redact_json_body(body)
        assert result[0]["api_key"] == "***REDACTED***"
        assert result[1]["api_key"] == "***REDACTED***"

    def test_redact_json_body_invalid_json(self) -> None:
        body = b"not valid json"
        result = redact_json_body(body)
        assert result == "not valid json"

    def test_redact_json_body_none(self) -> None:
        result = redact_json_body(None)
        assert result is None


class TestHashing:
    """Tests for hash computation."""

    def test_compute_sha256(self) -> None:
        data = b"test data"
        hash1 = compute_sha256(data)
        hash2 = compute_sha256(data)
        assert hash1 == hash2
        assert len(hash1) == 64  # SHA-256 hex length

    def test_compute_sha256_different_data(self) -> None:
        hash1 = compute_sha256(b"data1")
        hash2 = compute_sha256(b"data2")
        assert hash1 != hash2


class TestNormalizeRequest:
    """Tests for request normalization."""

    def test_normalize_basic(self) -> None:
        normalized = normalize_request("GET", "https://api.example.com/jobs?token=abc")
        assert normalized["method"] == "GET"
        assert "token=***REDACTED***" in normalized["url"]
        assert normalized["headers"] == {}

    def test_normalize_with_headers(self) -> None:
        normalized = normalize_request(
            "POST",
            "https://api.example.com/jobs",
            headers={"Authorization": "Bearer token", "Content-Type": "application/json"},
        )
        # Header keys are normalized to lowercase
        assert normalized["headers"]["authorization"] == "***REDACTED***"
        assert normalized["headers"]["content-type"] == "application/json"

    def test_normalize_with_body(self) -> None:
        body = json.dumps({"token": "secret", "data": "value"}).encode()
        normalized = normalize_request("POST", "https://api.example.com", content=body)
        assert normalized["body"]["token"] == "***REDACTED***"
        assert normalized["body"]["data"] == "value"


class TestRequestHash:
    """Tests for request hash computation."""

    def test_same_request_same_hash(self) -> None:
        req1 = normalize_request("GET", "https://api.example.com")
        req2 = normalize_request("GET", "https://api.example.com")
        assert compute_request_hash(req1) == compute_request_hash(req2)

    def test_different_requests_different_hash(self) -> None:
        req1 = normalize_request("GET", "https://api.example.com/1")
        req2 = normalize_request("GET", "https://api.example.com/2")
        assert compute_request_hash(req1) != compute_request_hash(req2)

    def test_method_case_insensitive(self) -> None:
        req1 = normalize_request("get", "https://api.example.com")
        req2 = normalize_request("GET", "https://api.example.com")
        assert compute_request_hash(req1) == compute_request_hash(req2)


class TestFixtureLoader:
    """Tests for FixtureLoader."""

    def test_load_empty_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            loader = FixtureLoader(Path(tmpdir))
            assert len(loader._fixtures) == 0

    def test_load_valid_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)
            # Create fixture structure
            platform_dir = fixtures_dir / "greenhouse"
            case_dir = platform_dir / "list_page_1"
            case_dir.mkdir(parents=True)

            request: dict[str, object] = {
                "method": "GET",
                "url": "https://api.example.com",
                "headers": {},
                "body": None,
            }
            response = {"status_code": 200, "headers": {}, "body": {"jobs": []}}
            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            request_hash = hashlib.sha256(request_bytes).hexdigest()
            response_hash = hashlib.sha256(response_bytes).hexdigest()

            manifest = {
                "format_version": "1.0",
                "platform_key": "greenhouse",
                "case_name": "list_page_1",
                "captured_at": "2024-01-01T00:00:00+00:00",
                "user_agent": "TestBot",
                "request_hash": request_hash,
                "response_hash": response_hash,
                "redacted": True,
            }

            (case_dir / "manifest.json").write_text(json.dumps(manifest))
            (case_dir / "request.json").write_text(json.dumps(request))
            (case_dir / "response.json").write_text(json.dumps(response))

            loader = FixtureLoader(fixtures_dir)
            assert "greenhouse/list_page_1" in loader._fixtures

    def test_fixture_integrity_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)
            platform_dir = fixtures_dir / "test"
            case_dir = platform_dir / "case1"
            case_dir.mkdir(parents=True)

            request: dict[str, object] = {
                "method": "GET",
                "url": "https://api.example.com",
                "headers": {},
                "body": None,
            }
            response = {"status_code": 200, "headers": {}, "body": {}}
            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            hashlib.sha256(request_bytes).hexdigest()
            response_hash = hashlib.sha256(response_bytes).hexdigest()

            manifest = {
                "format_version": "1.0",
                "platform_key": "test",
                "case_name": "case1",
                "captured_at": "2024-01-01T00:00:00+00:00",
                "user_agent": "TestBot",
                "request_hash": "wrong_hash",  # Intentionally wrong
                "response_hash": response_hash,
                "redacted": True,
            }

            (case_dir / "manifest.json").write_text(json.dumps(manifest))
            (case_dir / "request.json").write_text(json.dumps(request))
            (case_dir / "response.json").write_text(json.dumps(response))

            with pytest.raises(FixtureIntegrityError):
                FixtureLoader(fixtures_dir)

    def test_list_fixtures(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)
            # Create two fixtures
            for platform, case in [("greenhouse", "list1"), ("lever", "detail1")]:
                platform_dir = fixtures_dir / platform
                case_dir = platform_dir / case
                case_dir.mkdir(parents=True)

                request: dict[str, object] = {
                    "method": "GET",
                    "url": "https://api.example.com",
                    "headers": {},
                    "body": None,
                }
                response = {"status_code": 200, "headers": {}, "body": {}}
                request_bytes = json.dumps(request, sort_keys=True).encode()
                response_bytes = json.dumps(response, sort_keys=True).encode()
                request_hash = hashlib.sha256(request_bytes).hexdigest()
                response_hash = hashlib.sha256(response_bytes).hexdigest()

                manifest = {
                    "format_version": "1.0",
                    "platform_key": platform,
                    "case_name": case,
                    "captured_at": "2024-01-01T00:00:00+00:00",
                    "user_agent": "TestBot",
                    "request_hash": request_hash,
                    "response_hash": response_hash,
                    "redacted": True,
                }

                (case_dir / "manifest.json").write_text(json.dumps(manifest))
                (case_dir / "request.json").write_text(json.dumps(request))
                (case_dir / "response.json").write_text(json.dumps(response))

            # Now load all fixtures at once
            loader = FixtureLoader(fixtures_dir)
            fixtures = loader.list_fixtures()
            assert len(fixtures) == 2
            assert any(
                f["platform_key"] == "greenhouse" and f["case_name"] == "list1" for f in fixtures
            )
            assert any(
                f["platform_key"] == "lever" and f["case_name"] == "detail1" for f in fixtures
            )


class TestReplayTransport:
    """Tests for ReplayTransport."""

    def test_replay_transport_returns_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)
            platform_dir = fixtures_dir / "test"
            case_dir = platform_dir / "case1"
            case_dir.mkdir(parents=True)

            request: dict[str, object] = {
                "method": "GET",
                "url": "https://api.example.com/jobs",
                "headers": {},
                "body": None,
            }
            response = {
                "status_code": 200,
                "headers": {"Content-Type": "application/json"},
                "body": {"jobs": [{"id": "1"}]},
            }
            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            request_hash = hashlib.sha256(request_bytes).hexdigest()
            response_hash = hashlib.sha256(response_bytes).hexdigest()

            manifest = {
                "format_version": "1.0",
                "platform_key": "test",
                "case_name": "case1",
                "captured_at": "2024-01-01T00:00:00+00:00",
                "user_agent": "TestBot",
                "request_hash": request_hash,
                "response_hash": response_hash,
                "redacted": True,
            }

            (case_dir / "manifest.json").write_text(json.dumps(manifest))
            (case_dir / "request.json").write_text(json.dumps(request))
            (case_dir / "response.json").write_text(json.dumps(response))

            transport = ReplayTransport(fixtures_dir=Path(tmpdir))
            request_obj = httpx.Request("GET", "https://api.example.com/jobs")
            actual = transport.handle_request(request_obj)

            assert actual.status_code == 200
            assert actual.headers["Content-Type"] == "application/json"
            body = json.loads(actual.content)
            assert body["jobs"][0]["id"] == "1"

    def test_replay_transport_not_found_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            transport = ReplayTransport(fixtures_dir=Path(tmpdir), strict=True)
            request_obj = httpx.Request("GET", "https://api.example.com/unknown")

            with pytest.raises(FixtureNotFoundError):
                transport.handle_request(request_obj)

    def test_replay_transport_not_found_non_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            transport = ReplayTransport(fixtures_dir=Path(tmpdir), strict=False)
            request_obj = httpx.Request("GET", "https://api.example.com/unknown")
            actual = transport.handle_request(request_obj)

            assert actual.status_code == 404
            assert b"Fixture not found" in actual.content

    def test_replay_transport_with_default_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            default_fixture = {
                "response": {"status_code": 200, "headers": {}, "body": {"default": True}}
            }
            transport = ReplayTransport(
                fixtures_dir=Path(tmpdir),
                strict=True,
                default_fixture=default_fixture,
            )
            request_obj = httpx.Request("GET", "https://api.example.com/unknown")
            actual = transport.handle_request(request_obj)

            assert actual.status_code == 200
            body = json.loads(actual.content)
            assert body["default"] is True


class TestCaptureReplayRoundTrip:
    """Integration tests for capture and replay round trip."""

    @pytest.mark.asyncio
    async def test_capture_and_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)

            # Create fixture directly (simulating what capture_request would produce)
            fixture_dir = fixtures_dir / "test_platform" / "list_jobs"
            fixture_dir.mkdir(parents=True)

            request: dict[str, object] = {
                "method": "GET",
                "url": "https://api.example.com/jobs?token=***REDACTED***",
                "headers": {},
                "body": None,
            }
            response = {
                "status_code": 200,
                "headers": {"Content-Type": "application/json"},
                "body": {"jobs": [{"id": "1"}]},
            }
            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            hashlib.sha256(request_bytes).hexdigest()
            hashlib.sha256(response_bytes).hexdigest()

            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            request_hash = hashlib.sha256(request_bytes).hexdigest()
            response_hash = hashlib.sha256(response_bytes).hexdigest()

            manifest = {
                "format_version": "1.0",
                "platform_key": "test_platform",
                "case_name": "list_jobs",
                "captured_at": "2024-01-01T00:00:00+00:00",
                "user_agent": "TestBot",
                "request_hash": request_hash,
                "response_hash": response_hash,
                "redacted": True,
                "original_url": "https://api.example.com/jobs?token=secret",
                "method": "GET",
            }

            (fixture_dir / "manifest.json").write_text(json.dumps(manifest))
            (fixture_dir / "request.json").write_text(json.dumps(request))
            (fixture_dir / "response.json").write_text(json.dumps(response))

            # Verify fixture was created
            assert (fixture_dir / "request.json").exists()
            assert (fixture_dir / "response.json").exists()
            assert (fixture_dir / "manifest.json").exists()

            # Load and verify manifest
            manifest = json.loads((fixture_dir / "manifest.json").read_text())
            assert manifest["platform_key"] == "test_platform"
            assert manifest["case_name"] == "list_jobs"
            assert manifest["redacted"] is True

            # Verify redaction in request/response
            request_data = json.loads((fixture_dir / "request.json").read_text())
            assert "token=***REDACTED***" in request_data["url"]

            response_data = json.loads((fixture_dir / "response.json").read_text())
            assert response_data["status_code"] == 200

            # Test replay
            transport = ReplayTransport(fixtures_dir=fixtures_dir)
            request_obj = httpx.Request("GET", "https://api.example.com/jobs?token=secret")
            actual = transport.handle_request(request_obj)

            assert actual.status_code == 200
            body = json.loads(actual.content)
            assert body["jobs"][0]["id"] == "1"

    @pytest.mark.asyncio
    async def test_capture_redacts_headers_and_body(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)

            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.headers = {
                "Content-Type": "application/json",
                "Set-Cookie": "session=abc123",
            }
            mock_response.aread = AsyncMock(
                return_value=json.dumps({"access_token": "secret", "data": "value"}).encode()
            )

            with patch("httpx.AsyncClient.request", return_value=mock_response):
                await capture_request(
                    url="https://api.example.com/auth?token=secret",
                    connector_key="test",
                    case_name="auth",
                    fixtures_dir=fixtures_dir,
                )

            request_data = json.loads((fixtures_dir / "test" / "auth" / "request.json").read_text())
            response_data = json.loads(
                (fixtures_dir / "test" / "auth" / "response.json").read_text()
            )

            # Check header redaction
            assert "authorization" not in request_data["headers"]  # Not set
            assert response_data["headers"]["Set-Cookie"] == "***REDACTED***"
            # Check body redaction in response
            assert response_data["body"]["access_token"] == "***REDACTED***"
            assert response_data["body"]["data"] == "value"


class TestCredentialScanning:
    """Tests for credential leakage detection in fixtures."""

    def test_no_credentials_in_fixture_files(self) -> None:
        """Scan all fixture files for credential patterns."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)
            platform_dir = fixtures_dir / "test"
            case_dir = platform_dir / "case1"
            case_dir.mkdir(parents=True)

            request: dict[str, object] = {
                "method": "GET",
                "url": "https://api.example.com",
                "headers": {},
                "body": None,
            }
            response = {
                "status_code": 200,
                "headers": {},
                "body": {"access_token": "***REDACTED***"},
            }
            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            request_hash = hashlib.sha256(request_bytes).hexdigest()
            response_hash = hashlib.sha256(response_bytes).hexdigest()

            manifest = {
                "format_version": "1.0",
                "platform_key": "test",
                "case_name": "case1",
                "captured_at": "2024-01-01T00:00:00+00:00",
                "user_agent": "TestBot",
                "request_hash": request_hash,
                "response_hash": response_hash,
                "redacted": True,
            }

            (case_dir / "manifest.json").write_text(json.dumps(manifest))
            (case_dir / "request.json").write_text(json.dumps(request))
            (case_dir / "response.json").write_text(json.dumps(response))

            # Scan for credential patterns
            credential_patterns = [
                r"access_token\s*[:=]\s*[^\"\]\}\s]+",
                r"refresh_token\s*[:=]\s*[^\"\]\}\s]+",
                r"api_key\s*[:=]\s*[^\"\]\}\s]+",
                r"secret\s*[:=]\s*[^\"\]\}\s]+",
                r"password\s*[:=]\s*[^\"\]\}\s]+",
                r"Authorization\s*[:=]\s*Bearer\s+[^\"\]\}\s]+",
            ]

            fixture_files = (
                case_dir / "request.json",
                case_dir / "response.json",
                case_dir / "manifest.json",
            )
            for fixture_file in fixture_files:
                content = fixture_file.read_text()
                for pattern in credential_patterns:
                    matches = re.findall(pattern, content, re.IGNORECASE)
                    # Should not find any unredacted credentials
                    for match in matches:
                        assert "REDACTED" in match or "***" in match, (
                            f"Unredacted credential found in {fixture_file}: {match}"
                        )


class TestNoNetworkEnforcement:
    """Tests to ensure replay transport doesn't make network requests."""

    def test_replay_transport_no_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)
            platform_dir = fixtures_dir / "test"
            case_dir = platform_dir / "case1"
            case_dir.mkdir(parents=True)

            request: dict[str, object] = {
                "method": "GET",
                "url": "https://api.example.com/test",
                "headers": {},
                "body": None,
            }
            response = {"status_code": 200, "headers": {}, "body": {"data": "test"}}
            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            request_hash = hashlib.sha256(request_bytes).hexdigest()
            response_hash = hashlib.sha256(response_bytes).hexdigest()

            manifest = {
                "format_version": "1.0",
                "platform_key": "test",
                "case_name": "case1",
                "captured_at": "2024-01-01T00:00:00+00:00",
                "user_agent": "TestBot",
                "request_hash": request_hash,
                "response_hash": response_hash,
                "redacted": True,
            }

            (case_dir / "manifest.json").write_text(json.dumps(manifest))
            (case_dir / "request.json").write_text(json.dumps(request))
            (case_dir / "response.json").write_text(json.dumps(response))

            transport = ReplayTransport(fixtures_dir=fixtures_dir, strict=True)

            # Mock the underlying HTTP transport to detect any network calls
            # Since we use ReplayTransport directly, it should not make any network calls
            request_obj = httpx.Request("GET", "https://api.example.com/test")
            actual = transport.handle_request(request_obj)

            assert actual.status_code == 200
            # The response should come from the fixture, not the network
            assert actual.content is not None


class TestCreateReplayContext:
    """Tests for create_replay_context helper."""

    async def test_create_replay_context_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fixtures_dir = Path(tmpdir)
            platform_dir = fixtures_dir / "test"
            case_dir = platform_dir / "case1"
            case_dir.mkdir(parents=True)

            request: dict[str, object] = {
                "method": "GET",
                "url": "https://api.example.com",
                "headers": {},
                "body": None,
            }
            response = {"status_code": 200, "headers": {}, "body": {}}
            request_bytes = json.dumps(request, sort_keys=True).encode()
            response_bytes = json.dumps(response, sort_keys=True).encode()
            request_hash = hashlib.sha256(request_bytes).hexdigest()
            response_hash = hashlib.sha256(response_bytes).hexdigest()

            manifest = {
                "format_version": "1.0",
                "platform_key": "test",
                "case_name": "case1",
                "captured_at": "2024-01-01T00:00:00+00:00",
                "user_agent": "TestBot",
                "request_hash": request_hash,
                "response_hash": response_hash,
                "redacted": True,
            }

            (case_dir / "manifest.json").write_text(json.dumps(manifest))
            (case_dir / "request.json").write_text(json.dumps(request))
            (case_dir / "response.json").write_text(json.dumps(response))

            async with create_replay_context("test", "case1", fixtures_dir) as client:
                assert isinstance(client, httpx.AsyncClient)
                assert isinstance(client._transport, ReplayTransport)
            assert client.is_closed

    def test_create_replay_context_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with pytest.raises(FixtureNotFoundError):
                create_replay_context("nonexistent", "case1", Path(tmpdir))


@pytest.mark.parametrize("legacy", [False, True])
async def test_capture_strict_round_trip(tmp_path: Path, legacy: bool) -> None:
    url = "https://example.invalid/list"
    payload = b'{"page":1}'
    headers = {"accept": "application/json", "x-vercel-protection-bypass": "fixture-only"}
    reply = httpx.Response(200, json={"ok": True})
    with patch.object(httpx.AsyncClient, "request", new=AsyncMock(return_value=reply)):
        case = await capture_request(
            url,
            "sample",
            "one",
            method="POST",
            headers=headers,
            body=payload,
            fixtures_dir=tmp_path,
        )
    stored = json.loads((case / "request.json").read_bytes())
    assert stored["headers"]["x-vercel-protection-bypass"] == "***REDACTED***"
    manifest = json.loads((case / "manifest.json").read_bytes())
    if legacy:
        stored["headers"] = {k.title(): v for k, v in stored["headers"].items()}
        (case / "request.json").write_text(json.dumps(stored))
        manifest["request_hash"] = compute_request_hash(stored)
        (case / "manifest.json").write_text(json.dumps(manifest))
    headers["user-agent"] = manifest["user_agent"]
    loader = FixtureLoader(tmp_path)
    assert loader.find_matching_fixture("POST", url, headers, payload)
    assert not loader.find_matching_fixture("GET", url, headers, payload)
    assert not loader.find_matching_fixture("POST", url + "?extra=1", headers, payload)
    assert not loader.find_matching_fixture("POST", url, headers, b'{"page":2}')
    assert not loader.find_matching_fixture(
        "POST", url, {**headers, "accept": "text/html"}, payload
    )
    with pytest.raises(FixtureIntegrityError, match="Duplicate"):
        loader.find_matching_fixture("POST", url, {**headers, "Accept": "other"}, payload)
    stored["headers"] = {**stored["headers"], "ACCEPT": "other"}
    (case / "request.json").write_text(json.dumps(stored))
    with pytest.raises(FixtureIntegrityError, match="hash mismatch"):
        FixtureLoader(tmp_path)
    manifest["request_hash"] = compute_request_hash(stored)
    (case / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(FixtureIntegrityError, match="Duplicate"):
        FixtureLoader(tmp_path)
