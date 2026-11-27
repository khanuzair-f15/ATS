from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.greenhouse import register_board
from jobindex.db.models import Source


@pytest.mark.db
async def test_greenhouse_aliases_share_one_disabled_source(db_session: AsyncSession) -> None:
    token = uuid4().hex
    source_id = await register_board(db_session, f"https://boards.greenhouse.io/{token}")
    assert (
        await register_board(db_session, f"https://job-boards.greenhouse.io/{token}/jobs/123")
        == source_id
    )
    assert await register_board(db_session, f"https://boards.greenhouse.io/{token}b") != source_id
    source = await db_session.get(Source, source_id)
    assert source is not None and not source.enabled
    assert (source.platform_key, source.tenant_key, source.tenant_status) == (
        "greenhouse",
        token,
        "candidate",
    )
