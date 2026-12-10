"""Database test: platform table seeded row-for-row from docs/platforms.md.

Marked @pytest.mark.db so it runs only when JOBINDEX_DATABASE_URL points to a live
Postgres. Skips cleanly (pytest.skip) when no database is reachable.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from jobindex.db import Platform
from jobindex.platforms import load_platform_rows

pytestmark = pytest.mark.db


async def test_platform_table_seeded_row_for_row(db_session) -> None:
    """The platform table must contain exactly the 78 rows from docs/platforms.md."""
    # Count rows
    result = await db_session.execute(select(Platform))
    rows = result.scalars().all()

    doc_rows = load_platform_rows()
    assert len(rows) == len(doc_rows), (
        f"platform table has {len(rows)} rows, expected {len(doc_rows)}"
    )

    # Build lookup by key
    db_by_key = {row.key: row for row in rows}
    doc_by_key = {row.key: row for row in doc_rows}

    # Every doc row must exist in DB with matching values
    for key, doc_row in doc_by_key.items():
        assert key in db_by_key, f"platform key {key!r} missing from database"
        db_row = db_by_key[key]

        assert db_row.display_name == doc_row.display_name, (
            f"{key}: display_name mismatch: {db_row.display_name!r} vs {doc_row.display_name!r}"
        )
        assert db_row.family == doc_row.family, f"{key}: family mismatch"
        assert db_row.platform_class.value == doc_row.platform_class, f"{key}: class mismatch"
        assert db_row.wave == doc_row.wave, f"{key}: wave mismatch"
        # transport is NULL in seed migration
        assert db_row.transport is None, f"{key}: transport should be NULL in seed"
        assert db_row.auth_kind == doc_row.auth_kind, f"{key}: auth_kind mismatch"
        assert db_row.coverage_state.value == doc_row.coverage_state, (
            f"{key}: coverage_state mismatch"
        )
        assert db_row.coverage_reason == doc_row.coverage_reason, f"{key}: coverage_reason mismatch"
        assert db_row.notes == doc_row.notes, f"{key}: notes mismatch"


async def test_platform_transport_is_null(db_session) -> None:
    """All platforms have transport = NULL (no probe has run)."""
    result = await db_session.execute(select(Platform))
    for row in result.scalars().all():
        assert row.transport is None, f"{row.key}: transport should be NULL, got {row.transport!r}"


async def test_platform_coverage_matches_recorded_evidence(db_session) -> None:
    """WS2 D1 + Phase H: coverage reflects evidence — Greenhouse verified
    (S3 live runs), S7 C1 + Wave 1a/1b + Wave 2/3 tranches implemented,
    Wave 4 BLOCKED outstanding."""
    result = await db_session.execute(select(Platform))
    for row in result.scalars().all():
        assert row.coverage_reason is not None, f"{row.key}: coverage_reason required"
        if row.key == "greenhouse":
            assert row.coverage_state.value == "verified", (
                f"greenhouse: expected verified, got {row.coverage_state.value!r}"
            )
            assert "no connector yet" not in row.coverage_reason
        elif row.key in {
            "ashby",
            "breezyhr",
            "comeet",
            "leverco",
            "manatal",
            "personio",
            "pinpoint",
            "recruitee",
            "smartrecruiters",
            "workable",
            # Wave 1a tranche (JI-PROMPT-2026-12-08-03)
            "adp",
            "applicantpro",
            "bamboohr",
            "eightfoldai",
            "ejobsitesoftwarecom",
            "gemcom",
            "hibob",
            "hirehive",
            "isolvedhire",
            "jobkit",
            "joincom",
            "polymer",
            "rippling",
            "trakstar",
            "wpjobmanager",
            # Wave 1b enterprise tranche (JI-PROMPT-2026-12-08-08)
            "csod",
            "oraclerecruiting",
            "phenompeople",
            "taleo",
            "ultipro",
            "workday",
            "zohorecruit",
            # Wave 2 feeds (JI-PROMPT-2026-12-09-02)
            "teamtailor",
            "jobvite",
            "dover",
            "hirebridge",
            "jazzhr",
            "hiringthing",
            "werecruit",
            "niceboard",
            "smartjobboard",
            # Wave 3 HTML/boards (JI-PROMPT-2026-12-09-03)
            "dayforce",
            "paycom",
            "paylocity",
            "icims",
            "sapsuccessfactors",
            "avature",
            "deel",
            "freshteam",
            "careerplug",
            "firststage",
            "gohire",
            "hireology",
            "pageup",
            "recooty",
            "trinet",
            "jobboardly",
            "jboardio",
            "jobiqo",
            "jobboardsoftwarecom",
            "jobboardhq",
            "nodex",
            "talenetic",
            "jobmount",
            "artha",
        }:
            assert row.coverage_state.value == "implemented", (
                f"{row.key}: expected implemented, got {row.coverage_state.value!r}"
            )
        else:
            assert row.coverage_state.value == "outstanding", (
                f"{row.key}: expected outstanding, got {row.coverage_state.value!r}"
            )


async def test_platform_unique_constraint(db_session) -> None:
    """The primary key on platform.key is enforced."""
    from sqlalchemy.exc import IntegrityError

    # Try to insert a duplicate key
    dup = Platform(
        key="greenhouse",  # exists in seed
        display_name="Duplicate",
        family="ats",
        platform_class="C1",
        wave="S3",
        auth_kind="none",
        coverage_state="outstanding",
        coverage_reason="test",
    )
    db_session.add(dup)
    with pytest.raises(IntegrityError):
        await db_session.commit()
