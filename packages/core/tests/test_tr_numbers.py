"""Regression tests for the Turkish number trap (thousands dot)."""

from hydroindex_core.numbers import parse_tr_number


def test_thousands_dot():
    assert parse_tr_number("1.300") == 1300.0
    assert parse_tr_number("12.345") == 12345.0
    assert parse_tr_number("1.300.500") == 1300500.0


def test_decimal_comma():
    assert parse_tr_number("1,3") == 1.3
    assert parse_tr_number("1.300,5") == 1300.5


def test_english_thousands_commas():
    assert parse_tr_number("14,184,650") == 14184650.0


def test_plain_decimals_untouched():
    assert parse_tr_number("3.14") == 3.14
    assert parse_tr_number("0.975") == 0.975
    assert parse_tr_number("0.649") == 0.649
    assert parse_tr_number("0.5") == 0.5
    assert parse_tr_number("25") == 25.0


def test_sign_and_uncertainty_prefix():
    assert parse_tr_number("±12") == 12.0
    assert parse_tr_number("+/- 0,5") == 0.5


def test_garbage_returns_none():
    assert parse_tr_number("") is None
    assert parse_tr_number(None) is None
    assert parse_tr_number("abc") is None
    assert parse_tr_number("12a3") is None
