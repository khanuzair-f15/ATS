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

from collections.abc import Callable
from urllib.parse import urlsplit

from jobindex.connectors.base import Tenant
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
    # engines (wpjobmanager, jobkit, ejobsitesoftwarecom) have NO
    # platform policy: their posting hosts are per-tenant origins, so
    # resolve_url_policy() derives an exact-host tenant policy from the
    # validated entry_url instead (DEP-D-2026-12-08-01 fix, Step 6).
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
    # Legacy RecruiterBox domain included: the connector accepts
    # {slug}.recruiterbox.com hosted URLs (D7 §5.3 suffix defect).
    "trakstar": _policy(suffixes=frozenset({".hire.trakstar.com", ".recruiterbox.com"})),
    # Wave 1b enterprise tranche (JI-PROMPT-2026-12-08-08; policy
    # routes registered under ERR-D-2026-178): posting/apply hosts per
    # connector evidence. CSOD postings live on {tenant}.csod.com;
    # {tenant}.api.csod.com is the JSON API origin and never a posting
    # URL, so the single-label suffix excludes it. Taleo Enterprise
    # postings live on {tenant}.taleo.net; the deferred TBE edition
    # ({slug}.tbe.taleo.net, two labels) stays outside the suffix.
    # Zoho Recruit postings live on {company}.zohorecruit.com (the
    # connector's only supported data-center shape). UltiPro postings
    # live on its three fixed recruiting hosts. Workday
    # ({tenant}.wdN.myworkdayjobs.com), Oracle Recruiting
    # ({label}.fa.{pod}.oraclecloud.com) and Phenom People (arbitrary
    # career-site hosts) exceed single-label suffix matching and
    # resolve per tenant below.
    "csod": _policy(suffixes=frozenset({".csod.com"})),
    "taleo": _policy(suffixes=frozenset({".taleo.net"})),
    "zohorecruit": _policy(suffixes=frozenset({".zohorecruit.com"})),
    "ultipro": _policy(
        hosts=frozenset(
            {"recruiting.ultipro.com", "recruiting2.ultipro.com", "recruiting.ultipro.ca"}
        )
    ),
    # Wave 2 feed tranche (JI-PROMPT-2026-12-09-02/-03): posting/apply
    # hosts per connector evidence. Feed/API origins that never appear
    # as public posting URLs are excluded (Greenhouse precedent):
    # HireBridge rss.hirebridge.com, JazzHR app.jazz.co. Jobvite posts
    # on jobs.jobvite.com; app.jobvite.com serves the XML feed and the
    # nojobs redirect, never a posting URL. Tenant-host feed boards
    # (teamtailor, niceboard, smartjobboard) resolve per tenant below.
    "jobvite": _policy(hosts=frozenset({"jobs.jobvite.com"})),
    # Dover display-slug aliases are path-level on the one board host;
    # the host policy is unchanged by aliasing.
    "dover": _policy(hosts=frozenset({"jobs.dover.com"})),
    "hirebridge": _policy(hosts=frozenset({"recruit.hirebridge.com"})),
    "jazzhr": _policy(suffixes=frozenset({".applytojob.com"})),
    "hiringthing": _policy(suffixes=frozenset({".hiringthing.com"})),
    "werecruit": _policy(hosts=frozenset({"careers.werecruit.io"})),
    # Wave 3 enterprise HTML tranche (JI-PROMPT-2026-12-09-03, D-B).
    # SAP SuccessFactors and Avature run on arbitrary career-site
    # hosts and resolve per tenant below. iCIMS portals are single
    # labels (careers-{slug}.icims.com) under the platform suffix.
    "dayforce": _policy(hosts=frozenset({"jobs.dayforcehcm.com"})),
    "paycom": _policy(hosts=frozenset({"www.paycomonline.net"})),
    "paylocity": _policy(hosts=frozenset({"recruiting.paylocity.com"})),
    "icims": _policy(suffixes=frozenset({".icims.com"})),
    # Wave 3 ATS HTML/JSON-LD tranche (JI-PROMPT-2026-12-09-03, D-C).
    # GoHire boards run on arbitrary tenant hosts (per-tenant below).
    # Recooty canonicalizes legacy jobs.recooty.com boards onto
    # careerspage.io; both hosts stay approved for pre-canonicalization
    # sources.
    "deel": _policy(hosts=frozenset({"jobs.deel.com"})),
    "freshteam": _policy(suffixes=frozenset({".freshteam.com"})),
    "careerplug": _policy(suffixes=frozenset({".careerplug.com"})),
    "firststage": _policy(suffixes=frozenset({".firststage.co"})),
    "hireology": _policy(hosts=frozenset({"careers.hireology.com"})),
    "pageup": _policy(hosts=frozenset({"careers.pageuppeople.com"})),
    "recooty": _policy(hosts=frozenset({"careerspage.io", "jobs.recooty.com"})),
    "trinet": _policy(hosts=frozenset({"app.trinethire.com"})),
    # Wave 3 job-board tranche (JI-PROMPT-2026-12-09-03, D-D): every
    # board engine runs on per-tenant origins; all nine resolve per
    # tenant below, none carries a platform policy.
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


# ---------------------------------------------------------------------------
# Tenant-host policy resolution (DEP-D-2026-12-08-01 fix, D7 §5.2)
# ---------------------------------------------------------------------------

# Multi-instance board engines whose posting hosts are per-tenant origins.
# Wave 2 self-hosted feed platforms join by adding their discovery rule.
_TENANT_HOST_DISCOVERY: dict[str, Callable[[str], Tenant]] = {}


def _tenant_host_discovery() -> dict[str, Callable[[str], Tenant]]:
    if not _TENANT_HOST_DISCOVERY:
        from jobindex.connectors.artha import discover_board as artha_discover
        from jobindex.connectors.avature import discover_tenant as avature_discover
        from jobindex.connectors.ejobsite import discover_board as ejobsite_discover
        from jobindex.connectors.exenzo import discover_board as exenzo_discover
        from jobindex.connectors.gohire import discover_board as gohire_discover
        from jobindex.connectors.jboard import discover_board as jboard_discover
        from jobindex.connectors.jobboardhq import discover_board as jobboardhq_discover
        from jobindex.connectors.jobboardly import discover_board as jobboardly_discover
        from jobindex.connectors.jobiqo import discover_board as jobiqo_discover
        from jobindex.connectors.jobkit import discover_board as jobkit_discover
        from jobindex.connectors.jobmount import discover_board as jobmount_discover
        from jobindex.connectors.niceboard import discover_board as niceboard_discover
        from jobindex.connectors.nodex import discover_board as nodex_discover
        from jobindex.connectors.oracle import discover_careers as oracle_discover
        from jobindex.connectors.phenom import discover_careers as phenom_discover
        from jobindex.connectors.sapsuccessfactors import (
            discover_tenant as sapsuccessfactors_discover,
        )
        from jobindex.connectors.smartjobboard import (
            discover_board as smartjobboard_discover,
        )
        from jobindex.connectors.talenetic import discover_board as talenetic_discover
        from jobindex.connectors.teamtailor import discover_board as teamtailor_discover
        from jobindex.connectors.workday import discover_careers as workday_discover
        from jobindex.connectors.wpjobmanager import discover_board as wpjobmanager_discover

        _TENANT_HOST_DISCOVERY.update(
            {
                "wpjobmanager": wpjobmanager_discover,
                "jobkit": jobkit_discover,
                "ejobsitesoftwarecom": ejobsite_discover,
                # Wave 2 tenant-host feed boards (JI-PROMPT-2026-12-09-03):
                # hosted subdomains and custom careers domains alike
                # canonicalize to the board host as tenant key.
                "teamtailor": teamtailor_discover,
                "niceboard": niceboard_discover,
                "smartjobboard": smartjobboard_discover,
                # Wave 3 tenant-host platforms: arbitrary career-site /
                # board hosts; each discovery rule returns the host as
                # tenant key except Avature, whose tenant key is the
                # composite host/base_path (host derived from the
                # canonical entry_url in resolve_url_policy).
                "sapsuccessfactors": sapsuccessfactors_discover,
                "avature": avature_discover,
                "gohire": gohire_discover,
                "jobboardly": jobboardly_discover,
                "jboardio": jboard_discover,
                "jobiqo": jobiqo_discover,
                "jobboardsoftwarecom": exenzo_discover,
                "jobboardhq": jobboardhq_discover,
                "nodex": nodex_discover,
                "talenetic": talenetic_discover,
                "jobmount": jobmount_discover,
                "artha": artha_discover,
                # Wave 1b enterprise tenant hosts (ERR-D-2026-178):
                # each discovery rule returns the posting host as the
                # tenant key, so the resolver derives the exact-host
                # policy from the validated entry_url. Phenom apply
                # URLs point at the system of record (Workday /
                # SuccessFactors) and are filtered as off-host apply
                # links; the Phenom posting host itself is approved.
                "workday": workday_discover,
                "oraclerecruiting": oracle_discover,
                "phenompeople": phenom_discover,
            }
        )
    return _TENANT_HOST_DISCOVERY


def tenant_host_platforms() -> frozenset[str]:
    """Platforms whose URL policy is derived per tenant, not per platform."""
    return frozenset(_tenant_host_discovery())


def resolve_url_policy(
    platform_key: str,
    tenant_key: str,
    entry_url: str,
    *,
    tenant_validated: bool,
) -> SourceUrlPolicy | None:
    """Resolve the URL policy for one source (one resolver, two consumers).

    Resolution order (D7 §5.2): (a) the registered platform policy when
    one exists — byte-identical behaviour for fixed-host platforms;
    (b) for multi-instance board engines, an exact-host policy derived
    from the source's validated ``entry_url`` canonicalized by the
    platform's own discovery rule (never from posting-supplied URLs;
    alias hosts resolve by discovery canonicalization at onboarding,
    never by widening to a suffix); (c) fail closed (``None``) when the
    tenant is not validated, the entry_url cannot be canonicalized by
    the platform rule, or the canonical tenant identity does not match
    the source's tenant_key.

    Pure computation over the source row: callers resolve once per
    ingest/request, outside any DB transaction.
    """
    policy = platform_url_policy(platform_key)
    if policy is not None:
        return policy
    discover = _tenant_host_discovery().get(platform_key)
    if discover is None or not tenant_validated:
        return None
    try:
        canonical = discover(entry_url)
    except ValueError:
        return None
    if canonical.tenant_key != tenant_key:
        return None
    # The approved host is the canonical entry_url's hostname. For
    # every board engine whose tenant key is the host this is the
    # tenant key itself; Avature's composite tenant key
    # (host/base_path) reduces to its entry host here. Fail closed if
    # the canonical entry_url carries no hostname.
    host = urlsplit(canonical.entry_url).hostname
    if not host:
        return None
    return SourceUrlPolicy(
        approved_hosts=frozenset({host}),
        board_hosts=frozenset({host}),
        require_https=True,
    )


__all__ = [
    "PLATFORM_URL_POLICIES",
    "platform_url_policy",
    "register_platform_policies",
    "register_platform_policy",
    "resolve_url_policy",
    "tenant_host_platforms",
]
