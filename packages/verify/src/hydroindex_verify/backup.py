"""Atomic backup and hash-checked restore verification for local artifacts."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path


def _sha256(path: Path) -> str:
    """Return the SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_backup(source: Path, destination_dir: Path) -> Path:
    """Copy one file atomically into a backup directory with a hash manifest."""
    if not source.is_file():
        raise FileNotFoundError(f"backup source missing: {source}")
    destination_dir.mkdir(parents=True, exist_ok=True)
    temporary = destination_dir / f".{source.name}.part"
    target = destination_dir / source.name
    try:
        shutil.copyfile(source, temporary)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    manifest = {
        "schema": "hydroindex-backup-v1",
        "name": source.name,
        "sha256": _sha256(target),
        "size_bytes": target.stat().st_size,
    }
    manifest_path = destination_dir / f"{source.name}.manifest.json"
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, manifest_path)
    return manifest_path


def verify_backup(manifest_path: Path) -> bool:
    """Return whether the backed-up file still matches its manifest hash."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    target = manifest_path.parent / data["name"]
    return target.is_file() and _sha256(target) == data["sha256"]


def verify_restore(manifest_path: Path, restore_dir: Path) -> Path:
    """Restore into a disposable directory and verify the hash there."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    source = manifest_path.parent / data["name"]
    if not verify_backup(manifest_path):
        raise ValueError("backup hash mismatch; restore refused")
    restore_dir.mkdir(parents=True, exist_ok=True)
    target = restore_dir / data["name"]
    shutil.copyfile(source, target)
    if _sha256(target) != data["sha256"]:
        raise ValueError("restored hash mismatch")
    return target


__all__ = ["atomic_backup", "verify_backup", "verify_restore"]
