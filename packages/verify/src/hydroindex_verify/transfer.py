"""Verify a hash-manifested distilled artifact transfer."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def verify_transfer(root: Path, manifest_path: Path) -> tuple[str, ...]:
    """Return issues for missing, modified or undersized transferred files."""
    if not manifest_path.is_file():
        return (f"missing transfer manifest: {manifest_path}",)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError:
        return ("invalid transfer manifest",)
    issues: list[str] = []
    entries = manifest.get("files", [])
    if not isinstance(entries, list) or not entries:
        return ("empty transfer manifest",)
    for entry in entries:
        local = root / str(entry.get("local_path", ""))
        if not local.is_file():
            issues.append(f"missing: {entry.get('local_path')}")
            continue
        digest = hashlib.sha256(local.read_bytes()).hexdigest()
        if digest != entry.get("sha256"):
            issues.append(f"hash mismatch: {entry.get('local_path')}")
        if local.stat().st_size != entry.get("size_bytes"):
            issues.append(f"size mismatch: {entry.get('local_path')}")
    return tuple(sorted(set(issues)))


__all__ = ["verify_transfer"]
