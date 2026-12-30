"""Tests for low-text page classification."""

from hydroindex_extract.audit_low_text import classify_page


def test_empty_code_fence_is_visual_review():
    assert classify_page(10, "") == "visual"


def test_sparse_text_is_advisory():
    assert classify_page(73, "") == "sparse"


def test_page_error_wins():
    assert classify_page(10, "page decode failed") == "error"


def test_normal_page_needs_no_review():
    assert classify_page(400, "") is None
