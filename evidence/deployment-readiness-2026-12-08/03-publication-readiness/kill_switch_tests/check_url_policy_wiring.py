"""Supplementary check: search-path URL-policy wiring gap.

Fresh process. Overrides ONLY the publication policy dependency with a
record-loaded policy (beta is approved in the current disposable DB
state) and deliberately does NOT populate SOURCE_URL_POLICIES, to test
whether the platform URL-policy registry (db/url_policies.py) reaches
the search path on its own. Expectation if wired: beta jobs visible.
If not wired: occurrences fail URL validation and no jobs render.
"""

from __future__ import annotations

import asyncio
import json
import os

os.environ.setdefault(
    "JOBINDEX_DATABASE_URL",
    "postgresql+asyncpg://postgres@127.0.0.1:55433/jobindex_test_disposable",
)
os.environ.setdefault(
    "JOBINDEX_SEARCH_DATABASE_URL",
    "postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55433/jobindex_test_disposable",
)
os.environ.setdefault("JOBINDEX_SEARCH_CURSOR_SECRET", "killswitch-test-secret")
os.environ.setdefault("JOBINDEX_SEARCH_LIMITER_MODE", "local")

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.db.publication_recording import load_publication_policy  # noqa: E402
from jobindex.db.url_policies import PLATFORM_URL_POLICIES  # noqa: E402
from jobindex.db.url_security import SOURCE_URL_POLICIES  # noqa: E402

op_engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
OpSession = async_sessionmaker(op_engine, expire_on_commit=False)


async def main() -> None:
    out = {
        "source_url_policies_at_start": sorted(SOURCE_URL_POLICIES.keys()),
        "platform_url_policies_at_start": sorted(PLATFORM_URL_POLICIES.keys()),
    }
    from httpx import ASGITransport, AsyncClient

    from jobindex.api.app import create_local_search_app
    from jobindex.api.search_routes import default_policy as route_default_policy
    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "killswitch-test-secret"

        def require_search_database_url(self) -> str:
            return os.environ["JOBINDEX_SEARCH_DATABASE_URL"]

    async def record_loaded_policy():
        async with OpSession() as s:
            return await load_publication_policy(s)

    app = create_local_search_app()
    app.dependency_overrides[get_search_settings] = lambda: _Settings()
    app.dependency_overrides[route_default_policy] = record_loaded_policy
    async with AsyncClient(transport=ASGITransport(app=app),
                           base_url="http://test") as client:
        r = await client.get("/v1/jobs?limit=50")
        out["search_status"] = r.status_code
        out["search_jobs"] = len(r.json().get("jobs", []))
        r = await client.get("/v1/sources")
        out["sources_status"] = r.status_code
        out["sources_count"] = len(r.json().get("sources", []))
    out["source_url_policies_after"] = sorted(SOURCE_URL_POLICIES.keys())
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
