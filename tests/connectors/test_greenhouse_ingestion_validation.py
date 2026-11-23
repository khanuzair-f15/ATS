"""Validate the ingestion boundary offline using actual Greenhouse connector output."""

from dataclasses import replace
from uuid import uuid4

import httpx
import pytest

from jobindex.connectors.base import ListingPage
from jobindex.connectors.context import ConnectorConfig, ConnectorContext
from jobindex.connectors.greenhouse import GreenhouseConnector, InvalidListing, discover_board
from jobindex.db.greenhouse_ingestion import _validate
from jobindex.db.models import Source


@pytest.fixture
def board():
    source = Source(id=uuid4(), tenant_key="atlas")
    tenant = discover_board("https://boards.greenhouse.io/atlas")
    connector = GreenhouseConnector(
        ConnectorContext(ConnectorConfig("greenhouse", tenant, str(source.id)))
    )
    return source, tenant, connector


async def test_invalid_listing_reports_observed_identity_and_rejection_counts(board, monkeypatch):
    _, tenant, connector = board
    body = {
        "meta": {"total": 2},
        "jobs": [
            {"id": 19, "title": "One"},
            {"id": 19, "title": "Two"},
            {"id": 20, "title": None},
            {},
        ],
    }
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    ) as client:
        monkeypatch.setattr(connector.context, "_client", client)
        with pytest.raises(InvalidListing) as e:
            await connector.list_page(tenant)
        assert (e.value.discovered, e.value.rejected) == (2, 3)


@pytest.mark.parametrize(
    "overrides",
    [
        {"tenant_key": "other"},
        {"source_id": str(uuid4())},
        {"platform_key": "other"},
        {"external_id": "07"},
        {"posted_at_raw": "2025-01-02"},
        {"raw": {"id": 7, "bad": "\x00"}},
    ],
)
def test_reject_invalid_normalized_identity_or_data(board, overrides):
    source, tenant, connector = board
    post = connector._posting({"id": 7, "title": "Example"}, tenant.tenant_key)
    posts, rejected = _validate(
        ListingPage((post, replace(post, **overrides)), is_last=True), source
    )
    assert posts == {"7": post} and rejected == 1


def test_literal_backslash_escape_is_valid_posting_text(board):
    source, tenant, connector = board
    post = connector._posting({"id": 7, "title": r"Explain \u0000 escapes"}, tenant.tenant_key)
    assert _validate(ListingPage((post, post), is_last=True), source) == ({"7": post}, 0)
