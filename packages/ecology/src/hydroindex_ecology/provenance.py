"""Source registry and license gates for offline ecology imports.

A source may be displayed, downloaded or redistributed only when its license
is known, its attribution is present, and both the source flags and the license
policy allow the requested purpose. No network access happens here:
``retrieved_at`` and ``sha256`` describe a previously downloaded artifact.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

PURPOSES = ("display", "download", "redistribution")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

TAXON_MATCH_TYPES = frozenset(
    {"exact_name", "higher_rank", "fuzzy", "author_name", "geographic_name"}
)


@dataclass(frozen=True, slots=True, kw_only=True)
class LicensePolicy:
    """Purposes a license identifier permits, and whether approval is needed."""

    license_id: str
    display: bool
    download: bool
    redistribution: bool
    requires_approval: bool = False


# NC and permit-gated sources are listed so an importer can quarantine them
# with an explicit reason instead of silently publishing. Approval is a
# separate decision recorded on the source, not inferred from the license text.
LICENSE_POLICIES: Mapping[str, LicensePolicy] = {
    "CC0-1.0": LicensePolicy(
        license_id="CC0-1.0",
        display=True,
        download=True,
        redistribution=True,
    ),
    "CC-BY-4.0": LicensePolicy(
        license_id="CC-BY-4.0",
        display=True,
        download=True,
        redistribution=True,
    ),
    "ODbL-1.0": LicensePolicy(
        license_id="ODbL-1.0",
        display=True,
        download=True,
        redistribution=True,
    ),
    "CC-BY-NC-4.0": LicensePolicy(
        license_id="CC-BY-NC-4.0",
        display=True,
        download=True,
        redistribution=False,
        requires_approval=True,
    ),
    "IUCN-CATEGORY-LABEL": LicensePolicy(
        license_id="IUCN-CATEGORY-LABEL",
        display=True,
        download=False,
        redistribution=False,
    ),
    "PERMIT-GATED": LicensePolicy(
        license_id="PERMIT-GATED",
        display=False,
        download=False,
        redistribution=False,
        requires_approval=True,
    ),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceRecord:
    """One registered source with retrieval provenance and access flags."""

    source_id: str
    url: str
    version: str
    license_id: str
    attribution: str
    display: bool
    download: bool
    redistribution: bool
    retrieved_at: str
    sha256: str
    approved_for_use: bool = False


def check_source(
    source: SourceRecord,
    purpose: str,
    *,
    policies: Mapping[str, LicensePolicy] = LICENSE_POLICIES,
) -> tuple[str, ...]:
    """Return reason codes that block a source for one purpose.

    Args:
        source: Registered source to check.
        purpose: One of ``display``, ``download`` or ``redistribution``.
        policies: License policy table; defaults to the project policy.

    Returns:
        Empty tuple when the purpose is allowed, otherwise sorted reason
        codes such as ``unknown_license`` or ``missing_attribution``.
    """
    if purpose not in PURPOSES:
        return ("unknown_purpose",)

    issues: list[str] = []
    if not source.source_id.strip():
        issues.append("missing_source_id")
    if not source.url.strip():
        issues.append("missing_url")
    if not source.attribution.strip():
        issues.append("missing_attribution")
    if not _SHA256_RE.fullmatch(source.sha256.strip().lower()):
        issues.append("invalid_sha256")

    policy = policies.get(source.license_id)
    if policy is None:
        issues.append("unknown_license")
    else:
        if policy.requires_approval and not source.approved_for_use:
            issues.append("license_not_approved")
        if not getattr(source, purpose):
            issues.append(f"{purpose}_not_allowed")
        if not getattr(policy, purpose):
            issues.append("license_purpose_not_allowed")
    return tuple(dict.fromkeys(issues))


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceRegistry:
    """Immutable lookup of source records used by gates and importers."""

    sources: Mapping[str, SourceRecord]

    @classmethod
    def from_sources(cls, sources: Iterable[SourceRecord]) -> SourceRegistry:
        """Build a registry, rejecting duplicate source identifiers."""
        collected: dict[str, SourceRecord] = {}
        for source in sources:
            if source.source_id in collected:
                raise ValueError(f"duplicate source_id: {source.source_id}")
            collected[source.source_id] = source
        return cls(sources=MappingProxyType(collected))

    def check(self, source_id: str, purpose: str) -> tuple[str, ...]:
        """Return reason codes for using a registered source for a purpose."""
        source = self.sources.get(source_id)
        if source is None:
            return ("unknown_source",)
        return check_source(source, purpose)


def can_match_be_occurrence(match_type: str) -> bool:
    """Return False: a taxon name match is a mention, never an occurrence.

    Even an exact name match says only that a name appeared. Occurrence
    evidence needs its own basis, status, geometry and uncertainty; see
    ``gates.occurrence_gate``.
    """
    return match_type in TAXON_MATCH_TYPES and False
