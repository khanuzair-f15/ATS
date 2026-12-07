"""Publication policy: deny-by-default allowlist for public job publication.

The publication policy is independently testable and makes no database queries
itself. It receives domain data (source keys, liveness, application URLs) and
returns whether a job or occurrence is eligible for public publication.

Default configuration publishes **no** sources. Extraction is not publication
(ADR 0006 §4). `source.enabled` is never used as a publication permission.

Approval is record-authoritative (JI-PROMPT-2026-12-08-06 D2): a source is
publishable only when the effective policy built from append-only decision
records (``jobindex.db.publication_recording``) approves it. There is no
separate pending-source mechanism: "pending" simply means no approve record
exists yet, and the deny-by-default allowlist already excludes such sources.
The kill-switch is a revoke record, never source disablement.

Synthetic/validation tenants (``__…__`` pattern) are permanently excluded
from publication at every boundary: the database CHECK constraint, the
effective-policy view, the record fold, the write path, and this policy
object itself.
"""

from __future__ import annotations

import re

# Synthetic/validation tenant pattern: permanently never publishable,
# even if an erroneous approval record exists (SEC-28 / F-KS-03).
_SYNTHETIC_TENANT_RE = re.compile(r"^__.*__$")


def is_never_publishable_tenant(tenant_key: str) -> bool:
    """True for synthetic/validation tenants that must never publish."""
    return bool(_SYNTHETIC_TENANT_RE.match(tenant_key))


def is_never_publishable_source_key(source_key: str) -> bool:
    """True when a source key's tenant segment is synthetic/validation.

    ``source_key_for`` escapes platform hyphens as ``%2D``, so the first
    ``-`` separates platform from tenant.
    """
    _, _, tenant = source_key.partition("-")
    return bool(tenant) and is_never_publishable_tenant(tenant)


class PublicationPolicy:
    """Deny-by-default publication allowlist.

    Parameters
    ----------
    approved_source_keys:
        Stable public source keys approved for publication. Defaults to empty
        (deny by default). Figma and Boulevard are never implicitly approved.
    """

    def __init__(self, approved_source_keys: frozenset[str] = frozenset()) -> None:
        # Synthetic/validation sources are excluded even if a caller
        # (or an erroneous record) lists them: permanent exclusion.
        self._approved = frozenset(
            key
            for key in approved_source_keys
            if not is_never_publishable_source_key(key)
        )

    @property
    def approved_keys(self) -> frozenset[str]:
        """Source keys approved for publication (empty = deny by default)."""
        return self._approved

    def is_source_approved(self, source_key: str) -> bool:
        """True only when the source key is explicitly approved for publication.

        Deny by default: an empty or unset allowlist approves nothing.
        `source.enabled` is not consulted here.
        """
        return source_key in self._approved

    def is_occurrence_eligible(
        self,
        *,
        source_key: str,
        is_live: bool,
        apply_url: str | None,
    ) -> bool:
        """True when an occurrence is independently allowlisted for publication.

        Requires an approved source, a live occurrence, and an approved application
        URL. Synthetic validation records (not backed by an approved source) are
        excluded because their source key is not in the allowlist.
        """
        if not self.is_source_approved(source_key):
            return False
        if not is_live:
            return False
        if not apply_url:
            return False
        return True

    def is_job_eligible(
        self,
        *,
        is_open: bool,
        is_canonical: bool,
        canonical_source_approved: bool,
        occurrences: list[dict[str, str | bool | None]],
    ) -> bool:
        """True when a canonical job is publicly visible.

        All of the following must hold (shared visibility predicate, ADR 0006 §4):
        - canonical job status is open
        - the job is the designated canonical record
        - the canonical origin independently satisfies the publication policy
        - at least one eligible live occurrence with an approved application URL
        - every returned occurrence is independently allowlisted
        - synthetic validation records excluded
        """
        if not is_open:
            return False
        if not is_canonical:
            return False
        if not canonical_source_approved:
            return False

        eligible_occurrence_exists = False
        for occurrence in occurrences:
            source_key = occurrence.get("source_key")
            is_live = occurrence.get("is_live")
            apply_url = occurrence.get("apply_url")
            apply_url_str: str | None = apply_url if isinstance(apply_url, str) else None
            if not self.is_occurrence_eligible(
                source_key=str(source_key or ""),
                is_live=bool(is_live),
                apply_url=apply_url_str,
            ):
                continue
            eligible_occurrence_exists = True
            break

        return eligible_occurrence_exists


def default_policy() -> PublicationPolicy:
    """Empty deny-by-default policy: no sources approved for publication.

    Retained as an explicit deny-all constructor for tests and callers
    that need one. Production routes do not use it: they load the
    record-backed effective policy per request
    (``publication_recording.load_effective_policy``).
    """
    return PublicationPolicy()
