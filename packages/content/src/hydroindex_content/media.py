"""Deterministic media licence and attribution gate for reader assets."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_LICENSES = frozenset({"CC0", "PD", "CC BY"})
_ALLOWED_SOURCES = frozenset({"commons", "openverse", "gbif", "inaturalist", "local"})
_ALLOWED_TARGETS = frozenset({"avif", "webp"})


@dataclass(frozen=True, slots=True, kw_only=True)
class MediaSource:
    """One candidate media file with provenance and rights metadata."""

    asset_id: str
    source_kind: str
    source_url: str
    license_id: str
    attribution: str
    sha256: str
    source_format: str
    target_format: str
    ai_generated: bool = False
    ai_disclosure: str = ""


def media_issues(source: MediaSource) -> tuple[str, ...]:
    """Return stable reason codes that block publication of a media asset."""
    issues: list[str] = []
    for value, code in (
        (source.asset_id, "missing_asset_id"),
        (source.source_url, "missing_source_url"),
        (source.attribution, "missing_attribution"),
    ):
        if not value.strip():
            issues.append(code)
    if source.source_kind not in _ALLOWED_SOURCES:
        issues.append("unknown_source_kind")
    if source.license_id not in _ALLOWED_LICENSES:
        issues.append("unsupported_license")
    if not _SHA256.fullmatch(source.sha256.strip().lower()):
        issues.append("invalid_sha256")
    if source.target_format not in _ALLOWED_TARGETS:
        issues.append("unsupported_target_format")
    if source.ai_generated and not source.ai_disclosure.strip():
        issues.append("missing_ai_disclosure")
    return tuple(dict.fromkeys(issues))


def build_media_manifest(sources: tuple[MediaSource, ...]) -> dict:
    """Build a deterministic, publishable-only media manifest."""
    publishable = sorted(
        (source for source in sources if not media_issues(source)),
        key=lambda source: source.asset_id,
    )
    return {
        "schema": "hydroindex-media-v1",
        "allowed_licenses": sorted(_ALLOWED_LICENSES),
        "publishable": [
            {
                "asset_id": source.asset_id,
                "source_kind": source.source_kind,
                "source_url": source.source_url,
                "license_id": source.license_id,
                "attribution": source.attribution,
                "sha256": source.sha256,
                "target_format": source.target_format,
                "ai_generated": source.ai_generated,
                "ai_disclosure": source.ai_disclosure,
            }
            for source in publishable
        ],
        "excluded": [
            {"asset_id": source.asset_id, "reason_codes": list(media_issues(source))}
            for source in sorted(sources, key=lambda item: item.asset_id)
            if media_issues(source)
        ],
    }


def write_media_manifest(sources: tuple[MediaSource, ...], output: Path) -> dict:
    """Atomically write the deterministic media manifest."""
    manifest = build_media_manifest(sources)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


__all__ = ["MediaSource", "build_media_manifest", "media_issues", "write_media_manifest"]
