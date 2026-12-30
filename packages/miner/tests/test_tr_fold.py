"""Regression tests locking the single canonical tr_fold behavior."""

import src.storage as storage
from src.tr_fold import tr_fold
from src.web import queries
from src.web.app import _TR_FOLD_TABLE, _fold_char


def test_empty_and_none():
    assert tr_fold(None) == ""
    assert tr_fold("") == ""


def test_dotted_capital_i_maps_before_lower():
    # lower('İ') is 'i\u0307' (combining dot) — must never leak through.
    assert tr_fold("İ") == "i"
    assert "\u0307" not in tr_fold("İstanbul")


def test_i_variants_unify():
    assert tr_fold("İstanbul") == tr_fold("istanbul") == tr_fold("Istanbul") == tr_fold("ıstanbul")


def test_turkish_digraphs():
    assert tr_fold("ŞĞÜÖÇ") == "sguoc"
    assert tr_fold("şğüöç") == "sguoc"


def test_circumflex_both_cases():
    assert tr_fold("îâû") == "iau"
    # Uppercase circumflex must fold identically (app table diverged here).
    assert tr_fold("ÎÂÛ") == "iau"


def test_copies_are_the_canonical_function():
    assert storage._fold is tr_fold
    assert queries._fold_text is tr_fold


def test_app_char_table_covers_canonical_outputs():
    # Every non-ASCII char tr_fold consumes must be folded by the
    # per-char snippet table too, or highlighting misses index matches.
    for ch in "İIıîÎŞşĞğÜüÛûÖöÇçÂâ":
        assert _fold_char(ch) == tr_fold(ch), ch
    assert "Î" in "İIıîÎŞşĞğÜüÛûÖöÇçÂâ" and "Û" in "İIıîÎŞşĞğÜüÛûÖöÇçÂâ"
    _ = _TR_FOLD_TABLE
