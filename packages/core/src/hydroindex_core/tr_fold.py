"""Shared Turkish text folding for search and matching.

Single canonical implementation. Former copies lived in miner
(storage._fold, web.queries._fold_text, web.app._fold_char); the app copy
had already drifted on uppercase circumflex vowels (Î, Û) — the drift
this module prevents. Everyone imports from here; nobody reimplements.

Folding rule: 'İ' maps to 'i' BEFORE lower() (lower('İ') yields
'i\\u0307' — i + combining dot — which breaks both LIKE and the FTS
trigram index). Remaining mappings apply after lower(), so both cases
of circumflex vowels (Î/î, Â/â, Û/û) fold identically.
"""

from __future__ import annotations


def tr_fold(text: str | None) -> str:
    """Fold Turkish text to plain ASCII lowercase for matching.

    Args:
        text: Input string or None.

    Returns:
        Folded string; "" for None or empty input.
    """
    if not text:
        return ""
    return (
        text.replace("İ", "i")
        .lower()
        .replace("ı", "i")
        .replace("ş", "s")
        .replace("ğ", "g")
        .replace("ü", "u")
        .replace("ö", "o")
        .replace("ç", "c")
        .replace("î", "i")
        .replace("â", "a")
        .replace("û", "u")
    )
