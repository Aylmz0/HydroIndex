"""Static Cache-Control policy regression tests (issue #145)."""

from __future__ import annotations

from hydroindex_web.routes_static import cache_control_for_path


def test_immutable_and_font_assets_cache_policy() -> None:
    assert cache_control_for_path("/_app/immutable/chunks/abc.js") == (
        "public, max-age=31536000, immutable"
    )
    assert cache_control_for_path("/fonts/fraunces-latin.woff2") == "public, max-age=2592000"


def test_static_twin_entity_and_api_fresh_policy() -> None:
    assert cache_control_for_path("/twin/manifest.json") == "public, max-age=3600"
    assert (
        cache_control_for_path("/entity-workshop/design-system-v4.json") == "public, max-age=3600"
    )
    assert cache_control_for_path("/api/v1/home/summary") == "no-cache"
    # HTML routes fall through to middleware content-type no-cache handling.
    assert cache_control_for_path("/") is None
    assert cache_control_for_path("/ikiz/1") is None
