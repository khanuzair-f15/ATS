"""Shared facet-partition completeness proof (D6 §1, D08-07).

Platforms whose listing route caps enumeration (Workday CXS at 2,000,
Oracle at 10,000) prove completeness by partitioning the board with a
facet whose values are mutually exclusive and jointly exhaustive, then
reconciling three ways. This module owns the platform-agnostic proof
arithmetic; connectors own fetching, parsing, and cursor streaming.

Proof chain (every link required; count equality alone never suffices):

1. Freeze the oracle total from the first response. When the unfiltered
   total is capped, the frozen total is the facet sum ``S`` reproduced by
   at least two independent facets.
2. A facet is a usable partition only when its value counts sum exactly
   to the frozen total. A larger sum means overlapping values (e.g.
   multi-location inflation); a smaller sum means a missing bucket.
   Either way the facet is rejected, never "corrected" by dedup.
3. Each bucket is walked under its facet filter. The bucket's own total
   must equal its facet count, and the walk must collect exactly that
   many rows. A bucket whose count reaches the platform cap is
   indistinguishable from truncation, so it recurses with a second facet
   (strict inequality: walkable buckets are ``count < cap``).
4. Reconcile: sum of bucket counts == frozen total, collected rows ==
   frozen total, and a second independent facet reproduces the same sum.
   Exact identity reconciliation (distinct external ids == frozen
   total) is enforced by generic ingestion against ``total_expected``;
   connectors additionally detect duplicate ids within a page and
   conflicting payloads for one id.
5. Drift (a bucket total or re-read total disagreeing with the frozen
   value) permits exactly one full re-walk; a second drift is
   INCOMPLETE and closes nothing.

The helper is pure arithmetic over parsed facet data: no I/O, no
platform shapes. Connectors translate their payloads into ``Facet``
values and drive ``PartitionWalk`` bucket by bucket.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAX_PARTITION_DEPTH = 2


class FacetProofError(ValueError):
    """The facet data cannot support a completeness proof."""


@dataclass(frozen=True, slots=True)
class FacetValue:
    value_id: str
    count: int


@dataclass(frozen=True, slots=True)
class Facet:
    name: str
    values: tuple[FacetValue, ...]

    @property
    def total(self) -> int:
        return sum(v.count for v in self.values)


def check_facet(facet: Facet) -> None:
    """Reject malformed facet data (shape violations, not proof failures)."""
    if not facet.name:
        raise FacetProofError("facet without a name")
    seen: set[str] = set()
    for value in facet.values:
        if not value.value_id:
            raise FacetProofError(f"facet {facet.name} has a value without an id")
        if value.value_id in seen:
            raise FacetProofError(f"facet {facet.name} repeats value {value.value_id}")
        seen.add(value.value_id)
        if type(value.count) is not int or value.count < 0:
            raise FacetProofError(f"facet {facet.name} has an invalid count")


def is_partition(facet: Facet, expected_total: int) -> bool:
    """True when the facet's counts prove exclusivity + exhaustiveness.

    Sum equality is the exclusivity test: a job matching two values
    inflates the sum past the board total, and a job matching no value
    deflates it. Zero-count values are tolerated (they walk empty) but
    a facet with no positive values partitions nothing.
    """
    check_facet(facet)
    if expected_total <= 0:
        return False
    if not any(v.count > 0 for v in facet.values):
        return False
    return facet.total == expected_total


def frozen_total_from_facets(facets: tuple[Facet, ...]) -> int:
    """Derive the frozen total when the unfiltered total is capped.

    Requires at least two independent facets reproducing the same sum;
    a single facet sum is an uncorroborated claim, not an oracle. Facets
    whose sums differ are simply non-partitions (e.g. multi-location
    facets inflate past the board total) and do not veto the corroborated
    sum — but two different sums each corroborated by two facets is
    ambiguous and fails closed.
    """
    counts: dict[int, int] = {}
    for facet in facets:
        if facet.total > 0:
            counts[facet.total] = counts.get(facet.total, 0) + 1
    corroborated = [total for total, n in counts.items() if n >= 2]
    if not corroborated:
        raise FacetProofError("no facet sum is corroborated by two facets")
    if len(corroborated) > 1:
        raise FacetProofError(f"ambiguous facet sums: {sorted(corroborated)}")
    return corroborated[0]


def choose_partition(
    facets: tuple[Facet, ...], expected_total: int, preference: tuple[str, ...]
) -> Facet:
    """Pick the first preferred facet that partitions ``expected_total``."""
    by_name = {f.name: f for f in facets}
    for name in preference:
        facet = by_name.get(name)
        if facet is not None and is_partition(facet, expected_total):
            return facet
    for facet in facets:
        if facet.name not in preference and is_partition(facet, expected_total):
            return facet
    raise FacetProofError("no facet partitions the frozen total")


def needs_recursion(count: int, cap: int) -> bool:
    """A bucket at the cap may be truncated; only ``count < cap`` walks."""
    return count >= cap


@dataclass(frozen=True, slots=True)
class Bucket:
    """One partition bucket: a facet value (plus optional sub-value)."""

    facet_name: str
    value_id: str
    expected: int
    sub_facet_name: str | None = None
    sub_value_id: str | None = None

    @property
    def key(self) -> str:
        if self.sub_facet_name is None:
            return f"{self.facet_name}={self.value_id}"
        return f"{self.facet_name}={self.value_id}&{self.sub_facet_name}={self.sub_value_id}"


def plan_buckets(facet: Facet) -> tuple[Bucket, ...]:
    """Buckets for a partition facet, in facet order, zero counts kept."""
    return tuple(
        Bucket(facet_name=facet.name, value_id=v.value_id, expected=v.count)
        for v in facet.values
    )


def plan_sub_buckets(bucket: Bucket, sub_facet: Facet) -> tuple[Bucket, ...]:
    """Recurse one capped bucket with a second facet (depth ≤ 2)."""
    if bucket.sub_facet_name is not None:
        raise FacetProofError("partition depth exceeds 2")
    if sub_facet.name == bucket.facet_name:
        raise FacetProofError("sub-partition must use an independent facet")
    if not is_partition(sub_facet, bucket.expected):
        raise FacetProofError("sub-facet does not partition the bucket")
    return tuple(
        Bucket(
            facet_name=bucket.facet_name,
            value_id=bucket.value_id,
            expected=v.count,
            sub_facet_name=sub_facet.name,
            sub_value_id=v.value_id,
        )
        for v in sub_facet.values
    )


@dataclass(slots=True)
class PartitionWalk:
    """Running reconciliation state for one facet-partition walk.

    The connector reports each bucket's observed total (from the
    bucket's first page) and its collected row count; the walk records
    drift and shortfalls instead of raising, so the connector can apply
    the one-re-walk rule before the final verdict.
    """

    frozen_total: int
    second_facet_total: int
    buckets: tuple[Bucket, ...]
    observed_totals: dict[str, int] = field(default_factory=dict)
    collected: dict[str, int] = field(default_factory=dict)
    drifted: bool = False

    def observe_bucket_total(self, bucket: Bucket, total: int) -> None:
        if total != bucket.expected:
            self.drifted = True
        self.observed_totals[bucket.key] = total

    def add_collected(self, bucket: Bucket, rows: int) -> None:
        self.collected[bucket.key] = self.collected.get(bucket.key, 0) + rows

    @property
    def expected_sum(self) -> int:
        return sum(b.expected for b in self.buckets)

    @property
    def collected_sum(self) -> int:
        return sum(self.collected.values())

    def failures(self) -> tuple[str, ...]:
        """Every proof link that currently fails; empty means FULL."""
        out: list[str] = []
        if self.second_facet_total != self.frozen_total:
            out.append("second facet sum disagrees with frozen total")
        if self.expected_sum != self.frozen_total:
            out.append("bucket counts do not sum to frozen total")
        if self.drifted:
            out.append("bucket total drifted from its facet count")
        for bucket in self.buckets:
            if bucket.key not in self.observed_totals:
                out.append(f"bucket {bucket.key} never observed")
            elif self.collected.get(bucket.key, 0) != bucket.expected:
                out.append(f"bucket {bucket.key} collected != expected")
        if self.collected_sum != self.frozen_total:
            out.append("collected rows do not equal frozen total")
        return tuple(out)

    def is_complete(self) -> bool:
        return not self.failures()


__all__ = [
    "MAX_PARTITION_DEPTH",
    "Bucket",
    "Facet",
    "FacetProofError",
    "FacetValue",
    "PartitionWalk",
    "check_facet",
    "choose_partition",
    "frozen_total_from_facets",
    "is_partition",
    "needs_recursion",
    "plan_buckets",
    "plan_sub_buckets",
]
