"""Build the deterministic habitat SVG sprite atlas and SHA-256 manifest (PH.3).

Validates every icon SVG against ``LICENSES.md`` (license allowlist and exact
file SHA-256), rejects ``<script>`` tags and external URLs, compiles a single
hidden ``<svg>`` symbol atlas, and enforces the 600 kB size budget.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ATLAS_SCHEMA = "hydroindex-habitat-atlas-v1"
ATLAS_BUDGET_BYTES = 600 * 1024
ALLOWED_ICON_LICENSES = frozenset({"CC0-1.0", "CC-BY-4.0"})

_SVG_NS = "http://www.w3.org/2000/svg"
_ROW_RE = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*`([0-9a-f]{64})`")

_DEFAULT_HABITAT_DIR = (
    Path(__file__).resolve().parents[1] / "src" / "hydroindex_web" / "static" / "habitat"
)


def _strip_ns(tag: str) -> str:
    """Return local XML element name without namespace prefix."""
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _parse_ledger(ledger_path: Path) -> dict[str, tuple[str, str]]:
    """Parse ``LICENSES.md`` rows into ``{filename: (license_id, sha256)}``."""
    if not ledger_path.is_file():
        raise ValueError(f"missing icon license ledger: {ledger_path}")
    entries: dict[str, tuple[str, str]] = {}
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        match = _ROW_RE.match(line)
        if not match:
            continue
        filename, version, source, license_id, digest = (part.strip() for part in match.groups())
        if not version or not source:
            raise ValueError(f"{filename}: missing version or source in ledger")
        entries[filename] = (license_id, digest)
    return entries


def _validate_and_extract_symbol(svg_path: Path) -> tuple[str, str, set[str]]:
    """Validate an SVG file for safety and extract inner markup and element IDs."""
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    if _strip_ns(root.tag).lower() != "svg":
        raise ValueError(f"{svg_path.name}: root tag must be <svg>")
    viewbox = root.attrib.get("viewBox") or "0 0 128 128"

    elem_ids: set[str] = set()
    for elem in root.iter():
        tag = _strip_ns(elem.tag).lower()
        if tag == "script":
            raise ValueError(f"{svg_path.name}: <script> is forbidden in icon SVGs")
        if elem is not root:
            elem_id = elem.attrib.get("id")
            if elem_id:
                if elem_id in elem_ids:
                    raise ValueError(f"{svg_path.name}: duplicate element id {elem_id!r}")
                elem_ids.add(elem_id)
        for attr_val in elem.attrib.values():
            lowered = attr_val.lower()
            if "http://" in lowered or "https://" in lowered or "javascript:" in lowered:
                raise ValueError(f"{svg_path.name}: external or script URL forbidden: {attr_val}")

    ET.register_namespace("", _SVG_NS)
    inner_parts = [ET.tostring(child, encoding="unicode").strip() for child in root]
    return viewbox, "".join(inner_parts), elem_ids


def build_atlas(icons_dir: Path, output_svg: Path, output_manifest: Path) -> dict:
    """Validate icon SVGs against LICENSES.md and write a deterministic atlas."""
    ledger = _parse_ledger(icons_dir / "LICENSES.md")
    svg_files = sorted(icons_dir.glob("*.svg"))
    if not svg_files:
        raise ValueError(f"no SVG icons found in {icons_dir}")

    symbols: list[str] = []
    manifest_icons: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for svg_path in svg_files:
        if svg_path.name not in ledger:
            raise ValueError(f"{svg_path.name}: missing from LICENSES.md")
        license_id, expected_sha = ledger[svg_path.name]
        if license_id not in ALLOWED_ICON_LICENSES:
            raise ValueError(f"{svg_path.name}: disallowed icon license {license_id!r}")
        actual_sha = hashlib.sha256(svg_path.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(f"{svg_path.name}: SHA-256 mismatch ({actual_sha} != {expected_sha})")

        viewbox, inner, icon_ids = _validate_and_extract_symbol(svg_path)
        symbol_id = f"icon-{svg_path.stem}"
        overlap = seen_ids & (icon_ids | {symbol_id})
        if overlap:
            raise ValueError(
                f"{svg_path.name}: duplicate element id {sorted(overlap)[0]!r} across atlas"
            )
        seen_ids.update(icon_ids)
        seen_ids.add(symbol_id)
        symbols.append(f'  <symbol id="{symbol_id}" viewBox="{viewbox}">{inner}</symbol>')
        manifest_icons.append(
            {
                "id": symbol_id,
                "filename": svg_path.name,
                "license_id": license_id,
                "sha256": actual_sha,
            }
        )

    atlas_text = (
        '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">\n'
        + "\n".join(symbols)
        + "\n</svg>\n"
    )
    atlas_bytes = atlas_text.encode("utf-8")
    if len(atlas_bytes) > ATLAS_BUDGET_BYTES:
        raise ValueError(f"habitat atlas exceeds budget: {len(atlas_bytes)} > {ATLAS_BUDGET_BYTES}")

    output_svg.parent.mkdir(parents=True, exist_ok=True)
    tmp_svg = output_svg.with_name(output_svg.name + ".tmp")
    tmp_svg.write_bytes(atlas_bytes)
    tmp_svg.replace(output_svg)

    manifest = {
        "schema": ATLAS_SCHEMA,
        "icon_count": len(manifest_icons),
        "atlas_bytes": len(atlas_bytes),
        "budget_bytes": ATLAS_BUDGET_BYTES,
        "atlas_sha256": hashlib.sha256(atlas_bytes).hexdigest(),
        "icons": manifest_icons,
    }
    tmp_manifest = output_manifest.with_name(output_manifest.name + ".tmp")
    tmp_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp_manifest.replace(output_manifest)
    return manifest


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--icons-dir", default=str(_DEFAULT_HABITAT_DIR / "icons"))
    parser.add_argument("--output-svg", default=str(_DEFAULT_HABITAT_DIR / "habitat-atlas.svg"))
    parser.add_argument(
        "--output-manifest",
        default=str(_DEFAULT_HABITAT_DIR / "habitat-atlas.manifest.json"),
    )
    args = parser.parse_args()
    manifest = build_atlas(Path(args.icons_dir), Path(args.output_svg), Path(args.output_manifest))
    print(
        json.dumps(
            {
                "icon_count": manifest["icon_count"],
                "atlas_bytes": manifest["atlas_bytes"],
                "atlas_sha256": manifest["atlas_sha256"],
            }
        )
    )


if __name__ == "__main__":
    main()
