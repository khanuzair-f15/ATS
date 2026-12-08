"""Platform URL-policy registration (Phase H C-6).

One registration module maps each implemented platform to the
``SourceUrlPolicy`` its postings must satisfy. Generic ingestion validates
posting URLs against the policy for the source's platform; search wiring
consults the same registry so apply links validate for approved sources
later.

Registration is a code-level safety policy, NOT publication approval:
registering a platform here never makes its jobs publicly visible (that
stays with ``publication_policy`` and its deny-by-default allowlist).
Platforms without a registered policy have no approved URLs, so generic
ingestion rejects their postings until a policy is registered — a new
connector must register its policy in the same change that lands it.
"""

from __future__ import annotations

from jobindex.db.url_security import SourceUrlPolicy

# Platform key -> URL policy. Populated by register_platform_policies().
PLATFORM_URL_POLICIES: dict[str, SourceUrlPolicy] = {}

# Greenhouse hosted boards: posting and application URLs live on the two
# hosted board hosts. The API origin (boards-api.greenhouse.io) serves JSON
# only and never appears as a public posting URL, so it is not approved
# for public links.
_GREENHOUSE_POLICY = SourceUrlPolicy(
    approved_hosts=frozenset({"job-boards.greenhouse.io", "boards.greenhouse.io"}),
    board_hosts=frozenset({"job-boards.greenhouse.io", "boards.greenhouse.io"}),
    require_https=True,
)


def _policy(
    hosts: frozenset[str] = frozenset(),
    suffixes: frozenset[str] = frozenset(),
) -> SourceUrlPolicy:
    return SourceUrlPolicy(
        approved_hosts=hosts,
        board_hosts=hosts,
        approved_host_suffixes=suffixes,
        require_https=True,
    )


# Phase H S7 C1 tranche: posting/apply hosts per connector evidence
# (live-verified 2026-12-07 except Comeet, doc-derived; see connector
# modules). Tenant-subdomain platforms use single-label suffix matching.
_BUILTIN_POLICIES: dict[str, SourceUrlPolicy] = {
    "greenhouse": _GREENHOUSE_POLICY,
    "ashby": _policy(hosts=frozenset({"jobs.ashbyhq.com"})),
    "breezyhr": _policy(suffixes=frozenset({".breezy.hr"})),
    "comeet": _policy(
        hosts=frozenset({"www.comeet.co", "www.comeet.com"}),
        suffixes=frozenset({".comeet.co", ".comeet.com"}),
    ),
    "leverco": _policy(hosts=frozenset({"jobs.lever.co", "jobs.eu.lever.co"})),
    "manatal": _policy(hosts=frozenset({"www.careers-page.com", "careers-page.com"})),
    "personio": _policy(suffixes=frozenset({".jobs.personio.com", ".jobs.personio.de"})),
    "pinpoint": _policy(suffixes=frozenset({".pinpointhq.com"})),
    "recruitee": _policy(suffixes=frozenset({".recruitee.com"})),
    "smartrecruiters": _policy(hosts=frozenset({"jobs.smartrecruiters.com"})),
    "workable": _policy(hosts=frozenset({"apply.workable.com"})),
    # Wave 1a tranche (JI-PROMPT-2026-12-08-03): posting/apply hosts per
    # connector evidence. Eightfold vanity domains fail closed until a
    # per-tenant policy is registered. The three multi-instance board
    # engines (wpjobmanager, jobkit, ejobsitesoftwarecom) intentionally
    # have NO platform policy yet: their posting hosts are per-tenant
    # origins, and tenant-host policy resolution is an ingestion-template
    # change owned by the B/E-sequenced template track (M11: -03 makes
    # zero edits to db/ingestion.py). Ingestion fail-closes for them
    # (no_url_policy) until that lands; connectors validate tenant-host
    # URLs in-connector meanwhile.
    "adp": _policy(hosts=frozenset({"workforcenow.adp.com"})),
    "applicantpro": _policy(suffixes=frozenset({".applicantpro.com"})),
    "bamboohr": _policy(suffixes=frozenset({".bamboohr.com"})),
    "eightfoldai": _policy(suffixes=frozenset({".eightfold.ai"})),
    "gemcom": _policy(hosts=frozenset({"jobs.gem.com"})),
    "hibob": _policy(suffixes=frozenset({".careers.hibob.com"})),
    "hirehive": _policy(suffixes=frozenset({".hirehive.com"})),
    "isolvedhire": _policy(suffixes=frozenset({".isolvedhire.com"})),
    "joincom": _policy(hosts=frozenset({"join.com"})),
    "polymer": _policy(hosts=frozenset({"jobs.polymer.co"})),
    "rippling": _policy(hosts=frozenset({"ats.rippling.com"})),
    "trakstar": _policy(suffixes=frozenset({".hire.trakstar.com"})),
}


def register_platform_policy(platform_key: str, policy: SourceUrlPolicy) -> None:
    """Register (or replace) the URL policy for one platform."""
    if not platform_key or platform_key != platform_key.strip():
        raise ValueError("platform_key must be a non-empty, unpadded string")
    PLATFORM_URL_POLICIES[platform_key] = policy


def register_platform_policies() -> dict[str, SourceUrlPolicy]:
    """Register every built-in platform policy. Idempotent.

    Connector tracks add their platform's policy to ``_BUILTIN_POLICIES``
    (via the coordinator) so this single call wires the whole registry.
    Returns the live registry for inspection.
    """
    for platform_key, policy in _BUILTIN_POLICIES.items():
        PLATFORM_URL_POLICIES.setdefault(platform_key, policy)
    return PLATFORM_URL_POLICIES


def platform_url_policy(platform_key: str) -> SourceUrlPolicy | None:
    """Return the registered policy for a platform, or None (deny by default)."""
    register_platform_policies()
    return PLATFORM_URL_POLICIES.get(platform_key)


__all__ = [
    "PLATFORM_URL_POLICIES",
    "platform_url_policy",
    "register_platform_policies",
    "register_platform_policy",
]
