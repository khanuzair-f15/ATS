"""Replay both publication fixtures through the registered, public listing contract."""

import json
import re
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from tools.replay import ReplayTransport

from jobindex.connectors.base import closure_eligible
from jobindex.connectors.context import ConnectorConfig, ConnectorContext
from jobindex.connectors.greenhouse import GreenhouseConnector, GreenhousePosting, discover_board

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.mark.parametrize(("board", "count"), [("figma", 140), ("boulevard", 11)])
async def test_real_listing(board: str, count: int) -> None:
    case = FIXTURES / "greenhouse" / f"{board}_list"
    request = json.loads((case / "request.json").read_bytes())
    body = json.loads((case / "response.json").read_bytes())["body"]
    assert body["meta"]["total"] == len(body["jobs"]) == count
    assert not re.search(r"[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}", json.dumps(body))
    originals = {str(row["id"]): row for row in body["jobs"]}
    manifest = json.loads((case / "manifest.json").read_bytes())
    assert (
        sum(len(row["content"].encode()) for row in originals.values()) == manifest["content_bytes"]
    )
    ids = set(originals)
    assert len(ids) == count
    tenant = discover_board(f"https://job-boards.greenhouse.io/{board}")
    context = ConnectorContext(ConnectorConfig("greenhouse", tenant, board, max_attempts=1))
    transport = ReplayTransport(FIXTURES)
    async with httpx.AsyncClient(transport=transport, headers=request["headers"]) as client:
        with patch.object(context, "_client", client):
            connector = GreenhouseConnector(context)
            first = await connector.list_page(tenant)
            assert await connector.list_page(tenant) == first
    assert client.is_closed
    assert closure_eligible(connector.completeness) and first.is_last and first.next_cursor is None
    assert len(first.postings) == count
    assert {post.external_id for post in first.postings} == ids
    normalized_bytes = 0
    for post in first.postings:
        assert isinstance(post, GreenhousePosting)
        assert (post.platform_key, post.tenant_key, post.source_id) == ("greenhouse", board, board)
        assert post.title.strip() and post.company_name and post.company_name.strip()
        assert post.description_html.strip() and post.location_raw and post.location_raw.strip()
        assert post.source_url == f"{tenant.entry_url}/jobs/{post.external_id}"
        row = originals[post.external_id]
        assert post.company_name == row["company_name"]
        assert (
            post.title == row["title"].strip()
            and post.location_raw == row["location"]["name"].strip()
        )
        assert post.apply_urls == (row["absolute_url"],) and post.apply_urls[0].startswith(
            "https://"
        )
        assert post.description_html.startswith(f"Synthetic fixture {post.external_id} section 1.")
        normalized_bytes += len(post.description_html.encode())
        assert post.internal_job_id == row["internal_job_id"]
        assert post.departments == tuple(d["name"].strip() for d in row["departments"])
        assert post.offices == tuple(o["name"].strip() for o in row["offices"])
    assert normalized_bytes == manifest["normalized_description_bytes"]
