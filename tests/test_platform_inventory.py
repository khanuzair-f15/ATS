"""Platform inventory tests — offline, no database required.

These tests assert the frozen manifest (docs/brief-platforms.txt) and the
human-reviewable inventory (docs/platforms.md) agree exactly, and that the
in-code registry (jobindex.platforms) parses them correctly.

All 78 platforms must be present with:
- correct class (C1=11, C2=21, C3=26, C4=20)
- correct wave (S3=1, S7=10, S8=6, S10=8, S11=7, S12=20, S13=26)
- coverage_state matches recorded evidence (Greenhouse verified per S3
  live runs; all others outstanding — WS2 D1)
"""

from __future__ import annotations

from collections import Counter

from jobindex.platforms import PLATFORMS, load_platform_rows

EXPECTED_TOTAL = 78
EXPECTED_CLASS = {"C1": 11, "C2": 21, "C3": 26, "C4": 20}
EXPECTED_WAVE = {"S3": 1, "S7": 10, "S8": 6, "S10": 8, "S11": 7, "S12": 20, "S13": 26}
VALID_COVERAGE = {"implemented", "tested", "verified", "outstanding"}


def test_platforms_loaded_from_docs() -> None:
    rows = load_platform_rows()
    assert len(rows) == EXPECTED_TOTAL, f"expected {EXPECTED_TOTAL} rows, got {len(rows)}"


def test_platforms_module_constant_matches() -> None:
    # PLATFORMS tuple in jobindex.platforms should match the loader
    assert len(PLATFORMS) == EXPECTED_TOTAL


def test_no_duplicate_keys() -> None:
    keys = [row.key for row in PLATFORMS]
    assert len(keys) == len(set(keys)), "duplicate platform keys detected"


def test_class_distribution() -> None:
    counts = Counter(row.platform_class for row in PLATFORMS)
    assert dict(counts) == EXPECTED_CLASS, f"class mismatch: {dict(counts)} != {EXPECTED_CLASS}"


def test_wave_distribution() -> None:
    counts = Counter(row.wave for row in PLATFORMS)
    assert dict(counts) == EXPECTED_WAVE, f"wave mismatch: {dict(counts)} != {EXPECTED_WAVE}"


def test_coverage_matches_recorded_evidence() -> None:
    """WS2 D1 + Phase H: Greenhouse is verified (S3 live evidence); the
    S7 C1 + Wave 1a + Wave 1b + Wave 2/3 tranches are implemented
    (registered + fixture-backed tests, JI-PROMPT-2026-12-07-01 /
    -08-03 / -08-08 / -09-02 / -09-03); the 12 Wave 4 BLOCKED
    platforms stay outstanding."""
    counts = Counter(row.coverage_state for row in PLATFORMS)
    assert dict(counts) == {"verified": 1, "implemented": 65, "outstanding": 12}, (
        f"coverage counts {dict(counts)} != verified 1 / implemented 65 / outstanding 12"
    )
    s7 = {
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
    }
    wave1a = {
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
    }
    wave1b = {
        "csod",
        "oraclerecruiting",
        "phenompeople",
        "taleo",
        "ultipro",
        "workday",
        "zohorecruit",
    }
    wave23 = {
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
        # Wave 3 enterprise + ATS HTML + boards (JI-PROMPT-2026-12-09-03)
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
    }
    for row in PLATFORMS:
        assert row.coverage_state in VALID_COVERAGE
        if row.key == "greenhouse":
            assert row.coverage_state == "verified"
            assert "no connector yet" not in row.coverage_reason
        elif row.key in s7:
            assert row.coverage_state == "implemented", (
                f"{row.display_name}: coverage_state={row.coverage_state!r}, "
                "expected 'implemented' (S7 registration + fixture evidence)"
            )
        elif row.key in wave1a:
            assert row.coverage_state == "implemented", (
                f"{row.display_name}: coverage_state={row.coverage_state!r}, "
                "expected 'implemented' (Wave 1a registration + fixture evidence, "
                "JI-PROMPT-2026-12-08-03)"
            )
        elif row.key in wave1b:
            assert row.coverage_state == "implemented", (
                f"{row.display_name}: coverage_state={row.coverage_state!r}, "
                "expected 'implemented' (Wave 1b registration + fixture evidence, "
                "JI-PROMPT-2026-12-08-08)"
            )
        elif row.key in wave23:
            assert row.coverage_state == "implemented", (
                f"{row.display_name}: coverage_state={row.coverage_state!r}, "
                "expected 'implemented' (Wave 2/3 registration + fixture evidence, "
                "JI-PROMPT-2026-12-09-02/-03)"
            )
        else:
            assert row.coverage_state == "outstanding", (
                f"{row.display_name}: coverage_state={row.coverage_state!r}, "
                "expected 'outstanding' until its wave records evidence"
            )


def test_coverage_reason_present_when_outstanding() -> None:
    for row in PLATFORMS:
        if row.coverage_state == "outstanding":
            assert row.coverage_reason, (
                f"{row.display_name}: coverage_reason required when outstanding"
            )


def test_family_values() -> None:
    families = {row.family for row in PLATFORMS}
    assert families == {"ats", "board"}, f"unexpected families: {families}"


def test_auth_kind_values() -> None:
    auths = {row.auth_kind for row in PLATFORMS}
    assert auths.issubset({"none", "token", "partner"}), f"unexpected auth_kind: {auths}"


def test_discovery_and_risk_populated() -> None:
    for row in PLATFORMS:
        assert row.discovery, f"{row.display_name}: discovery is empty"
        assert row.risk, f"{row.display_name}: risk is empty"


def test_notes_field_contains_provenance() -> None:
    for row in PLATFORMS:
        notes = row.notes
        assert "discovery:" in notes
        assert "risk:" in notes
