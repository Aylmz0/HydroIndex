"""Re-export of the shared matcher (implementation in hydroindex-core).

The matcher moved to core because the miner's article gate needs the
same gazetteer-name scan as the extractor; this alias keeps extract-
internal import paths stable.
"""

from hydroindex_core.match import (
    ACCEPT_CONFIDENCE,
    GENERIC_BODY_NAMES,
    VariantIndex,
    build_variants,
    entries_with_aliases,
    expand_entry_aliases,
    find_mentions,
    is_linkable,
    sea_context_ok,
)

__all__ = [
    "ACCEPT_CONFIDENCE",
    "GENERIC_BODY_NAMES",
    "VariantIndex",
    "build_variants",
    "entries_with_aliases",
    "expand_entry_aliases",
    "find_mentions",
    "is_linkable",
    "sea_context_ok",
]
