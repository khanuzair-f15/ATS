"""Explicit onboarding for public Greenhouse boards; the caller owns the transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.connectors.greenhouse import PLATFORM, GreenhouseConnector, discover_board
from jobindex.db.models import Source


async def register_board(session: AsyncSession, board_url: str) -> UUID:
    tenant = discover_board(board_url)
    stmt = (
        insert(Source)
        .values(
            platform_key=PLATFORM,
            tenant_key=tenant.tenant_key,
            entry_url=tenant.entry_url,
            connector=PLATFORM,
            transport_class=GreenhouseConnector.transport,
            enabled=False,
        )
        .on_conflict_do_nothing(constraint="source_tenant")
        .returning(Source.id)
    )
    source_id = await session.scalar(stmt)
    if source_id is not None:
        return source_id
    return (
        await session.scalars(
            select(Source.id).where(
                Source.platform_key == PLATFORM, Source.tenant_key == tenant.tenant_key
            )
        )
    ).one()
