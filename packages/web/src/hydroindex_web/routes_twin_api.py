"""Read-only LakeTwinBundle v1 endpoint (static manifest gate + static bytes)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

router = APIRouter()


def _twin_dir() -> Path:
    """Resolve the committed/static twin bundle directory."""
    configured = os.environ.get("HYDROINDEX_TWIN_DIR")
    if configured:
        return Path(configured).expanduser()
    root = Path(__file__).resolve().parents[4]
    return root / "packages" / "web-ui" / "static" / "twin"


def manifest_lists_lake(twin_dir: Path, body_id: int) -> bool:
    """Return whether the static twin catalog lists ``body_id`` with a bundle file.

    Fail closed: a missing, unreadable or structurally invalid manifest returns
    ``False`` rather than granting access. Entries with non-integer (including
    boolean) ``water_body_id`` values are ignored.

    Args:
        twin_dir: Directory holding ``manifest.json`` and ``lake-<id>.json``.
        body_id: Water-body primary key to check.

    Returns:
        ``True`` only when the manifest lists ``body_id`` and its JSON bundle exists.
    """
    manifest_path = twin_dir / "manifest.json"
    if not manifest_path.is_file():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError, UnicodeDecodeError, json.JSONDecodeError:
        return False
    if not isinstance(manifest, dict):
        return False
    lakes = manifest.get("lakes")
    if not isinstance(lakes, list):
        return False
    listed = any(
        isinstance(entry, dict)
        and type(entry.get("water_body_id")) is int
        and entry["water_body_id"] == body_id
        for entry in lakes
    )
    if not listed:
        return False
    return (twin_dir / f"lake-{body_id}.json").is_file()


@router.get("/api/v1/water-bodies/{body_id}/twin")
def water_body_twin_v1(body_id: int) -> Response:
    """Return the exact committed LakeTwinBundle bytes for one catalogued water body.

    The static ``manifest.json`` catalog and bundle file gate access without
    touching SQLite, so a lake exported to the static catalog is served even
    when absent from the flagship database. Missing or invalid manifests fail
    closed with 404.

    Args:
        body_id: Water-body primary key.

    Returns:
        Raw canonical bundle bytes with application/json content type.

    Raises:
        HTTPException: 404 for unlisted body/missing or invalid manifest;
            500 if bundle JSON is malformed or its id mismatches.
    """
    twin_dir = _twin_dir()
    if not manifest_lists_lake(twin_dir, body_id):
        raise HTTPException(status_code=404, detail="twin bundle not available")
    path = twin_dir / f"lake-{body_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="twin bundle not available")
    raw = path.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="invalid twin bundle JSON") from exc
    if (
        not isinstance(payload, dict)
        or type(payload.get("water_body_id")) is not int
        or payload.get("water_body_id") != body_id
    ):
        raise HTTPException(status_code=500, detail="twin bundle water_body_id mismatch")
    return Response(
        content=raw,
        media_type="application/json",
        headers={
            "Cache-Control": "private, max-age=60",
            "X-Content-Type-Options": "nosniff",
        },
    )


__all__ = ["manifest_lists_lake", "router"]
