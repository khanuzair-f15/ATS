"""Publication policy: deny-by-default allowlist for public job publication.

The publication policy is independently testable and make no database queries itself.
It receives domain data (source keys, liveness, application URLs) and returns whether
a job or occurrence is eligible for public publication.

Default configuration publishes **no** sources. Extraction is not publication
(ADR 0006 §4). `source.enabled` is never used as a publication permission.

Sources whose publication approval is pending (Figma, Boulevard) are not in the
approved allowlist and remain excluded.

Policies can also be built from append-only decision records
(``jobindex.db.publication_recording``): the latest decision per source wins
and a revoke removes the source. That construction is opt-in — wiring a
record-backed policy into the search path requires migration 0022 to be
applied and a separate approval; ``default_policy()`` below remains the
empty deny-by-default policy until then.
"""

from __future__ import annotations

from functools import lru_cache

# Publication approval is pending for these sources; they are never activated.
PENDING_PUBLICATION_SOURCES = frozenset({"figma", "boulevard"})


class PublicationPolicy:
    """Deny-by-default publication allowlist.

    Parameters
    ----------
    approved_source_keys:
        Stable public source keys approved for publication. Defaults to empty
        (deny by default). Figma and Boulevard are never implicitly approved.
    """

    def __init__(self, approved_source_keys: frozenset[str] = frozenset()) -> None:
        self._approved = frozenset(approved_source_keys)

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


@lru_cache(maxsize=1)
def default_policy() -> PublicationPolicy:
    """Default deny-by-default policy: no sources approved for publication."""
    return PublicationPolicy()
