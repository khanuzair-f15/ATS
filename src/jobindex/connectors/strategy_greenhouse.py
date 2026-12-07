"""The reviewed production method catalog. Creating it never initiates a request."""

from contextlib import AsyncExitStack

from jobindex import runtime_trace as diag
from jobindex.connectors.base import ListingPage
from jobindex.connectors.context import (
    ConnectorConfig,
    ConnectorContext,
    ConnectorParseError,
    RateLimitConfig,
)
from jobindex.connectors.greenhouse import PLATFORM, GreenhouseConnector, discover_board
from jobindex.connectors.registry import get_connector
from jobindex.connectors.strategy import Capability, Method, Target
from jobindex.db.greenhouse_ingestion import validate_greenhouse_posts


async def fetch_greenhouse(target: Target) -> ListingPage:
    if (
        target.platform != PLATFORM
        or discover_board(target.tenant.entry_url).tenant_key != target.tenant.tenant_key
    ):
        raise ValueError("Greenhouse strategy target mismatch")
    # The manager budgets logical attempts; each attempt issues a single SDK GET.
    config = ConnectorConfig(
        PLATFORM,
        target.tenant,
        str(target.id),
        max_attempts=1,
        detect_access_challenges=True,
        rate_limit_config=RateLimitConfig(1 / target.interval, 1, 1),
    )
    async with AsyncExitStack() as stack:
        with diag.span("connector.init"):
            context = await stack.enter_async_context(ConnectorContext(config))
            connector = get_connector(PLATFORM, context)
        with diag.span("connector.listing"):
            page = await connector.list_page(target.tenant)
        with diag.span("connector.validate"):
            _, rejected = validate_greenhouse_posts(page, target.id, target.tenant.tenant_key)
        if rejected:
            raise ConnectorParseError("Greenhouse posting failed ingestion validation")
        return page


def reviewed_capabilities() -> dict[str, dict[Method, Capability]]:
    return {
        PLATFORM: {
            Method.API: Capability(
                fetch_greenhouse, "greenhouse-job-board-api", GreenhouseConnector.completeness
            )
        }
    }
