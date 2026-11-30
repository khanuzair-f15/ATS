"""Preview or commit one Boulevard Greenhouse listing on the confirmed staging project."""

import argparse
import asyncio
import json
import re
import sys
from typing import Never
from uuid import UUID

from sqlalchemy import func, literal_column, or_, select, text, update as sa_update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.connectors.context import create_connector_context
from jobindex.connectors.greenhouse import PLATFORM, GreenhouseConnector, discover_board
from jobindex.db.enums import FetchOutcome, SourceHealth, TenantStatus
from jobindex.db.greenhouse_ingestion import assess_greenhouse_listing, ingest_greenhouse
from jobindex.db.models import FetchRun, Source
from jobindex.db.session import dispose_engine, get_session_factory
from jobindex.settings import get_settings

SOURCE_ID = UUID("882427ad-5ea0-4b78-b084-9cb99911f68e")
BOARD = "boulevard"
BOARD_URL = "https://job-boards.greenhouse.io/boulevard"


class Refused(ValueError):
    """Operator-facing message containing only fixed, non-secret text."""


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        self.exit(2, "Invalid or missing arguments. Use --help.\n")


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source-id", required=True, type=UUID)
    parser.add_argument("--board-url", required=True)
    parser.add_argument("--confirm-board", required=True, help="Approved board token")
    parser.add_argument("--confirm-project", required=True, help="Supabase staging project reference")
    parser.add_argument("--commit", action="store_true", help="Persist this single attempt")
    args = parser.parse_args(argv)
    if (args.source_id, args.board_url, args.confirm_board) != (SOURCE_ID, BOARD_URL, BOARD):
        raise Refused("Source or board confirmation does not match the approved Boulevard source.")
    return args


def verify_project(database_url: str, reference: str) -> None:
    url = make_url(database_url)
    direct = url.host == f"db.{reference}.supabase.co"
    pooled = bool(
        re.fullmatch(r"aws-[0-9]+-[a-z0-9-]+\.pooler\.supabase\.com", url.host or "")
        and (url.username or "").endswith("." + reference)
    )
    if (
        not re.fullmatch("[a-z0-9]{20}", reference)
        or not (direct or pooled)
        or url.drivername != "postgresql+asyncpg"
        or url.database != "postgres"
        or url.port not in (None, 5432, 6543)
        or url.query.keys() - {"ssl", "prepared_statement_cache_size", "statement_cache_size"}
    ):
        raise Refused("Configured database does not match the confirmed staging destination.")


async def run_once(session: AsyncSession, *, commit: bool) -> FetchRun:
    if session.in_transaction():
        raise Refused("Boulevard preview requires a transaction-free session.")
    async with session.begin():
        stmt = select(Source).where(
            Source.id == SOURCE_ID,
            Source.platform_key == PLATFORM,
            Source.connector == PLATFORM,
        )
        source = await session.scalar(stmt)
        if source is None:
            raise Refused("Boulevard source is missing, mismatched, busy or ineligible.")
        rate_limit_rps = float(source.rate_limit_rps)
        max_concurrency = source.max_concurrency
        source_id = str(source.id)
        # Activate the source (enabled=True, tenant_status=VALIDATED) before
        # ingestion; the strict path requires eligible sources.
        await session.execute(
            sa_update(Source)
            .where(Source.id == source_id)
            .values(enabled=True, tenant_status=TenantStatus.VALIDATED)
        )
    # The short snapshot transaction has completed before connector HTTP starts.
    context = await create_connector_context(
        PLATFORM,
        discover_board(BOARD_URL),
        source_id,
        rate_limit_rps=rate_limit_rps,
        max_concurrency=max_concurrency,
    )
    async with context:
        connector = GreenhouseConnector(context)
        if commit:
            run = await ingest_greenhouse(
                session, SOURCE_ID, connector, allow_caller_transaction=True
            )
            await session.commit()
        else:
            # Preview mode: run in read-only transaction.
            await session.execute(text("SET TRANSACTION READ ONLY"))
            run = FetchRun(
                jobs_found=0,
                jobs_new=0,
                jobs_updated=0,
                jobs_unchanged=0,
                jobs_rejected=0,
                jobs_stale=0,
                jobs_closed=0,
                listing_complete=False,
            )
            await assess_greenhouse_listing(connector, source, run)
    return run


async def execute(args: argparse.Namespace) -> int:
    verify_project(get_settings().database_url, args.confirm_project)
    try:
        async with get_session_factory()() as session:
            run = await run_once(session, commit=args.commit)
            print(
                json.dumps(
                    {
                        "mode": "commit" if args.commit else "dry-run",
                        "source_id": str(SOURCE_ID),
                        "board": BOARD,
                        "outcome": run.outcome,
                        "complete": run.listing_complete,
                        "error_class": run.error_class,
                        "fetch_run_id": str(run.id) if args.commit else None,
                        "discovered": run.jobs_found,
                        "inserted": run.jobs_new,
                        "updated": run.jobs_updated,
                        "unchanged": run.jobs_unchanged,
                        "rejected": run.jobs_rejected,
                        "stale": run.jobs_stale,
                        "closed": run.jobs_closed,
                    }
                )
            )
            return 0 if run.outcome == FetchOutcome.SUCCESS and run.listing_complete else 1
    finally:
        await dispose_engine()


def main(argv: list[str] | None = None) -> int:
    try:
        return asyncio.run(execute(arguments(argv)))
    except Refused as exc:
        print(str(exc), file=sys.stderr)
    except Exception:
        # Driver/config exceptions can include credentials or full connection parameters.
        print("Runner failed. Inspect staging run history before retrying.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())