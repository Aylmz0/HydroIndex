"""Tests for the PH.3 habitat SVG icon library and deterministic atlas."""

from __future__ import annotations

import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db

_TOOLS_DIR = Path(__file__).resolve().parents[1] / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from build_habitat_atlas import ATLAS_BUDGET_BYTES, build_atlas  # noqa: E402

_HABITAT_DIR = Path(__file__).resolve().parents[1] / "src" / "hydroindex_web" / "static" / "habitat"
_ICONS_DIR = _HABITAT_DIR / "icons"
_EXPECTED_ICONS = (
    "algae",
    "bird",
    "buoy",
    "conifer",
    "fish",
    "insect",
    "macrophyte",
    "microbial_mat",
    "microbialite",
    "trait_pin",
    "zooplankton",
)

# ASSETS.md universal SVG contract: dark boundary strokes that must clear the
# 3:1 non-text contrast floor on both gallery ground and shallow water, even
# under the 0.94 underwater alpha used by habitat_engine.js.
_BOUNDARY_STROKES = ("#1B363C", "#2B3F2E", "#3F2E22")
_BOUNDARY_BACKGROUNDS = ((244, 246, 244), (122, 196, 197))
_UNDERWATER_ALPHA = 0.94


def _hex_rgb(value: str) -> tuple[int, int, int]:
    """Parse ``#RRGGBB`` into an ``(r, g, b)`` tuple."""
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Return WCAG 2.1 relative luminance for an sRGB triplet."""

    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    """Return the WCAG contrast ratio between two sRGB triplets."""
    la, lb = _relative_luminance(a), _relative_luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _composite(fg: tuple[int, int, int], bg: tuple[int, int, int], alpha: float):
    """Alpha-composite ``fg`` over ``bg`` and return the visible sRGB triplet."""
    return tuple(round(f * alpha + b * (1 - alpha)) for f, b in zip(fg, bg, strict=False))


def test_habitat_atlas_is_deterministic_licensed_and_within_budget(tmp_path: Path) -> None:
    out_svg = tmp_path / "habitat-atlas.svg"
    out_manifest = tmp_path / "habitat-atlas.manifest.json"
    manifest = build_atlas(_ICONS_DIR, out_svg, out_manifest)

    committed_svg = (_HABITAT_DIR / "habitat-atlas.svg").read_bytes()
    committed_manifest = json.loads(
        (_HABITAT_DIR / "habitat-atlas.manifest.json").read_text(encoding="utf-8")
    )
    assert out_svg.read_bytes() == committed_svg
    assert manifest == committed_manifest
    assert manifest["icon_count"] == len(_EXPECTED_ICONS)
    assert manifest["atlas_bytes"] <= ATLAS_BUDGET_BYTES

    svg_text = committed_svg.decode("utf-8")
    assert "<script" not in svg_text.lower()
    for name in _EXPECTED_ICONS:
        assert f'id="icon-{name}"' in svg_text
        icon_bytes = (_ICONS_DIR / f"{name}.svg").read_bytes()
        digest = hashlib.sha256(icon_bytes).hexdigest()
        assert any(
            row["id"] == f"icon-{name}"
            and row["sha256"] == digest
            and row["license_id"] in {"CC0-1.0", "CC-BY-4.0"}
            for row in manifest["icons"]
        )


def test_build_atlas_rejects_unlisted_or_script_svg(tmp_path: Path) -> None:
    icons = tmp_path / "icons"
    icons.mkdir()
    bad_svg = icons / "fish.svg"
    bad_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>x()</script></svg>')
    digest = hashlib.sha256(bad_svg.read_bytes()).hexdigest()
    (icons / "LICENSES.md").write_text(
        f"| `fish.svg` | 1.0.0 | test | CC0-1.0 | `{digest}` |\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="<script>"):
        build_atlas(icons, tmp_path / "atlas.svg", tmp_path / "manifest.json")


def test_build_atlas_rejects_duplicate_element_ids(tmp_path: Path) -> None:
    icons = tmp_path / "icons"
    icons.mkdir()
    a_svg = icons / "a.svg"
    b_svg = icons / "b.svg"
    markup = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
        '<defs><linearGradient id="sharedGrad"/></defs></svg>'
    )
    a_svg.write_text(markup, encoding="utf-8")
    b_svg.write_text(markup, encoding="utf-8")
    digest = hashlib.sha256(a_svg.read_bytes()).hexdigest()
    (icons / "LICENSES.md").write_text(
        f"| `a.svg` | 1.0.0 | test | CC0-1.0 | `{digest}` |\n"
        f"| `b.svg` | 1.0.0 | test | CC0-1.0 | `{digest}` |\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate element id"):
        build_atlas(icons, tmp_path / "atlas.svg", tmp_path / "manifest.json")


def test_icon_boundary_strokes_clear_contrast_floor_under_underwater_alpha() -> None:
    for stroke in _BOUNDARY_STROKES:
        foreground = _hex_rgb(stroke)
        for background in _BOUNDARY_BACKGROUNDS:
            visible = _composite(foreground, background, _UNDERWATER_ALPHA)
            assert _contrast_ratio(visible, background) >= 3.0, (stroke, background)

    for name in _EXPECTED_ICONS:
        root = ET.parse(_ICONS_DIR / f"{name}.svg").getroot()
        outlines = [
            elem
            for elem in root.iter()
            if elem.attrib.get("stroke") in _BOUNDARY_STROKES
            and float(elem.attrib.get("stroke-width", 0)) >= 2.0
        ]
        assert outlines, f"{name}: missing >=2px dark boundary stroke"


def test_habitat_atlas_is_served_with_svg_mime_and_nosniff(tmp_path: Path, monkeypatch) -> None:
    db = tmp_path / "atlas.sqlite"
    conn = init_db(db)
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    client = TestClient(app_module.app)
    response = client.get("/assets/habitat/habitat-atlas.svg")
    assert response.status_code == 200
    assert "image/svg+xml" in response.headers["content-type"]
    assert response.headers["x-content-type-options"] == "nosniff"
