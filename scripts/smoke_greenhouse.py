"""Explicit live read of one approved public board. No database or worker invocation."""

import argparse
import asyncio

from jobindex.connectors.context import create_connector_context
from jobindex.connectors.greenhouse import GreenhouseConnector, discover_board


async def smoke(url: str) -> None:
    tenant = discover_board(url)
    context = await create_connector_context("greenhouse", tenant, "smoke-" + tenant.tenant_key)
    async with context:
        connector = GreenhouseConnector(context)
        page = await connector.list_page(tenant)
        if page.postings:
            await connector.fetch_detail(tenant, page.postings[0])
        print(f"{tenant.tenant_key}: {len(page.postings)} unique posts; complete={page.is_last}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("board_url")
    asyncio.run(smoke(parser.parse_args().board_url))
