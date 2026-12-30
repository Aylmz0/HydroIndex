"""Canonical tr_fold, re-exported for intra-miner imports.

The implementation lives in hydroindex_core (shared by miner, extract,
normalize); this alias keeps miner-internal import paths stable.
"""

from hydroindex_core.tr_fold import tr_fold

__all__ = ["tr_fold"]
