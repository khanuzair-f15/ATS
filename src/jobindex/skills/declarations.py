"""Contract v1 per-connector skill-extraction declarations (DEP-C-16).

The frozen 10-field declaration set (GATE1_ARCHITECTURE_FREEZE §11,
contract v1, 2026-12-08) is consumed here by the shared extraction
hook: ``description_availability`` decides what an empty description
means (retryable detail gap vs terminal absence), and
``detail_budget_class`` bounds how the shared 20/run detail budget may
be spent. Fields the hook does not act on are carried verbatim so a
declaration is auditable end to end; they never gate extraction
silently.

Resolution order: an explicit registry entry for the platform key
wins; otherwise the conservative default applies (``detail``
availability — an empty listing description is a retryable gap, never
a fabricated terminal state). Track D owns per-connector declarations
for its waves; entries land here only from verified records (Wave 1a
local completion is a separate record — preserved WIP is not a
verified declaration).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class DescriptionAvailability(StrEnum):
    LISTING = "listing"  # description carried in the listing payload
    LISTING_PARTIAL = "listing_partial"  # listing carries a truncated form
    DETAIL = "detail"  # description only via the detail route
    BOTH = "both"  # listing carries it; detail may enrich
    NONE = "none"  # no description route exists


class DetailBudgetClass(StrEnum):
    NONE = "none"  # no detail fetches for skill purposes
    SHARED = "shared"  # draws on the shared 20/run detail budget
    DEDICATED = "dedicated"  # separately approved budget (none approved today)


@dataclass(frozen=True)
class SkillDeclaration:
    """The contract v1 10-field set (freeze §11 field names govern)."""

    platform_key: str
    description_availability: DescriptionAvailability
    description_format: str = "html"
    detail_fetch_route: str = ""
    detail_budget_class: DetailBudgetClass = DetailBudgetClass.SHARED
    rate_domain: str = ""
    extraction_state_mapping: str = "m19-default"
    description_languages: tuple[str, ...] = ("en",)
    description_stability: str = "content-hash"
    permission_basis: str = "m23-source-row"
    coverage_claim_basis: str = "unverified"


# Verified declarations only. Greenhouse's listing payload carries the
# full description (the existing Greenhouse path normalizes
# description_text from the listing; detail fetches only enrich pay).
_REGISTRY: dict[str, SkillDeclaration] = {
    "greenhouse": SkillDeclaration(
        platform_key="greenhouse",
        description_availability=DescriptionAvailability.LISTING,
        description_format="html",
        detail_fetch_route="greenhouse-detail",
        detail_budget_class=DetailBudgetClass.SHARED,
        rate_domain="greenhouse",
        coverage_claim_basis="verified-greenhouse-path",
    ),
}

_DEFAULT = SkillDeclaration(
    platform_key="*",
    description_availability=DescriptionAvailability.DETAIL,
)


def declaration_for(platform_key: str) -> SkillDeclaration:
    """Resolve the contract v1 declaration for a platform key."""
    return _REGISTRY.get(platform_key, _DEFAULT)


def register_declaration(declaration: SkillDeclaration) -> None:
    """Register a verified declaration (Track D verified records only)."""
    _REGISTRY[declaration.platform_key] = declaration


__all__ = [
    "DescriptionAvailability",
    "DetailBudgetClass",
    "SkillDeclaration",
    "declaration_for",
    "register_declaration",
]
