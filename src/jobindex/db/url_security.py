"""Source-specific URL security validation for public search results.

Conservative parsed-URL validation (no external HTTP requests). Replaces the
regex-only URL check with rigorous validation:

- Require HTTPS for public external links
- Validate exact approved hosts and appropriate URL paths
- Reject userinfo, unsafe schemes, malformed URLs, unapproved ports and
  deceptive hostname suffixes (e.g. ``evil.com.greenhouse.io`` does not match
  ``greenhouse.io``)
- Distinguish employer board URLs from individual posting/application URLs
- Exclude URLs not approved by the relevant source policy

Figma and Boulevard remain deactivated for publication (their policies are
empty).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlsplit

_TENANT_LABEL: Final = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

# Default HTTPS port. Any other port on an approved host is rejected.
DEFAULT_HTTPS_PORT: Final = 443

# Unsafe schemes that must never be accepted for public links.
UNSAFE_SCHEMES: Final = frozenset({"javascript", "data", "vbscript", "file", "ftp"})


class UrlSecurityError(ValueError):
    """Raised when a URL fails source-specific URL security validation."""


@dataclass(frozen=True)
class ParsedUrl:
    """A validated, decomposed public URL."""

    scheme: str
    host: str
    port: int | None
    path: str
    query: str
    is_board_url: bool

    @property
    def effective_port(self) -> int:
        return self.port if self.port is not None else DEFAULT_HTTPS_PORT

    @property
    def origin(self) -> str:
        return f"{self.scheme}://{self.host}:{self.effective_port}"


@dataclass(frozen=True)
class SourceUrlPolicy:
    """Source-specific URL approval policy.

    ``approved_hosts`` are exact hosts (no wildcards). Host matching uses
    exact equality after stripping a deceptive suffix check —
    ``evil.com.greenhouse.io`` is NOT ``greenhouse.io``.

    ``board_hosts`` are hosts that may appear as employer board URLs
    (e.g. ``boards.greenhouse.io/acme``) but are distinct from individual
    posting/application URLs.

    ``application_path_prefixes`` are path prefixes that an application URL
    must begin with (e.g. ``/acme/jobs/``). Empty means any path on an
    approved host is acceptable.

    ``require_https`` must be True for public external links.
    """

    approved_hosts: frozenset[str] = frozenset()
    board_hosts: frozenset[str] = frozenset()
    application_path_prefixes: frozenset[str] = frozenset()
    require_https: bool = True
    allow_userinfo: bool = False
    # Tenant-subdomain platforms (e.g. {slug}.jobs.personio.com): each entry
    # is a suffix like ".jobs.personio.com"; a host matches only when exactly
    # one DNS label precedes the suffix, so deceptive multi-label hosts fail.
    approved_host_suffixes: frozenset[str] = frozenset()


# Per-source URL policy overrides. Empty by default: the platform
# registry (url_policies.PLATFORM_URL_POLICIES) supplies the default
# policy per platform, resolved per request for approved sources
# (search.resolve_url_policies). An entry here overrides the platform
# policy for one source_key. No entry can publish a source by itself.
SOURCE_URL_POLICIES: dict[str, SourceUrlPolicy] = {}


def register_url_policy(source_key: str, policy: SourceUrlPolicy) -> None:
    """Register a per-source URL security policy override.

    Publication approval is record-authoritative (D2): registering a
    URL policy never publishes anything by itself — the effective
    publication policy decides visibility, and URL policies only
    validate links for already-approved sources. The platform
    registry (``url_policies.PLATFORM_URL_POLICIES``) is the default
    source; entries here override it per source_key.
    """
    SOURCE_URL_POLICIES[source_key] = policy


def _is_deceptive_host(host: str, approved_host: str) -> bool:
    """True when ``host`` is a deceptive suffix variant of ``approved_host``.

    ``evil.com.greenhouse.io`` ends with ``.greenhouse.io`` but is not
    ``greenhouse.io`` — exact host matching prevents this.
    """
    return host != approved_host and host.endswith("." + approved_host)


def parse_and_validate_url(
    url: str | None,
    *,
    policy: SourceUrlPolicy,
    is_application_url: bool = False,
) -> ParsedUrl | None:
    """Parse and validate a URL against a source-specific policy.

    Returns None when the URL is None or invalid. Raises UrlSecurityError on
    validation failure (unsafe scheme, userinfo, deceptive host, unapproved
    port, disallowed path).

    No external HTTP requests are made.
    """
    if url is None:
        return None

    try:
        parsed = urlsplit(url.strip())
    except Exception as exc:
        raise UrlSecurityError(f"malformed URL: {url!r}") from exc

    scheme = parsed.scheme.lower()
    host = parsed.hostname or ""

    # Reject empty host
    if not host:
        raise UrlSecurityError(f"URL has no host: {url!r}")

    # Reject unsafe schemes
    if scheme in UNSAFE_SCHEMES:
        raise UrlSecurityError(f"unsafe scheme {scheme!r}: {url!r}")

    # Require HTTPS for public external links
    if policy.require_https and scheme != "https":
        raise UrlSecurityError(f"non-HTTPS URL: {url!r}")

    # Reject userinfo (username:password@host)
    if parsed.username or parsed.password:
        if not policy.allow_userinfo:
            raise UrlSecurityError(f"userinfo not permitted: {url!r}")

    # Exact host match against approved hosts; reject deceptive suffixes
    host_approved = False
    for approved_host in policy.approved_hosts:
        if host == approved_host:
            host_approved = True
            break
        if _is_deceptive_host(host, approved_host):
            raise UrlSecurityError(f"deceptive hostname suffix: {url!r}")

    # Tenant-subdomain suffixes: exactly one DNS label before the suffix.
    if not host_approved:
        for suffix in policy.approved_host_suffixes:
            if host.endswith(suffix):
                label = host[: -len(suffix)]
                if label and "." not in label and _TENANT_LABEL.fullmatch(label):
                    host_approved = True
                    break

    if not host_approved:
        raise UrlSecurityError(f"unapproved host {host!r}: {url!r}")

    # Port validation: only default HTTPS port or no port
    port = parsed.port
    if port is not None and port != DEFAULT_HTTPS_PORT:
        raise UrlSecurityError(f"unapproved port {port}: {url!r}")

    path = parsed.path or ""

    # Application URLs must match an approved path prefix
    if is_application_url and policy.application_path_prefixes:
        if not any(path.startswith(prefix) for prefix in policy.application_path_prefixes):
            raise UrlSecurityError(f"application URL path not approved: {url!r}")

    is_board_url = host in policy.board_hosts

    return ParsedUrl(
        scheme=scheme,
        host=host,
        port=port,
        path=path,
        query=parsed.query or "",
        is_board_url=is_board_url,
    )


def validate_application_urls(
    apply_urls: list[str],
    *,
    policy: SourceUrlPolicy,
) -> list[str]:
    """Validate a list of application URLs, returning only the safe ones.

    Invalid URLs are silently dropped (never raised) so that a single bad
    URL does not discard an entire occurrence.
    """
    safe: list[str] = []
    for url in apply_urls:
        try:
            parsed = parse_and_validate_url(
                url, policy=policy, is_application_url=True
            )
        except UrlSecurityError:
            continue
        if parsed is not None:
            safe.append(url)
    return safe


def validate_source_url(source_url: str | None, *, policy: SourceUrlPolicy) -> str | None:
    """Validate a single source URL against the policy.

    Returns the URL if valid, None if invalid or absent.
    """
    if source_url is None:
        return None
    try:
        parsed = parse_and_validate_url(source_url, policy=policy)
    except UrlSecurityError:
        return None
    return source_url if parsed is not None else None


def is_source_url_policy_configured(source_key: str) -> bool:
    """True when a URL security policy is registered for the source.

    Deny by default: sources without a registered policy have no approved
    URLs.
    """
    return source_key in SOURCE_URL_POLICIES
