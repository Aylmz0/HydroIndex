"""Contract tests for the deterministic offline manifest."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
from hydroindex_offline.atomic import atomic_write_text
from hydroindex_offline.manifest import (
    SCHEMA_VERSION,
    Artifact,
    ManifestInput,
    build_manifest,
    write_manifest,
)

SNAPSHOT_HASH = "a" * 64


def test_manifest_hash_is_stable_and_excludes_generated_at(sample_manifest, tmp_path: Path) -> None:
    """Same inputs plus a different timestamp yield the same manifest hash."""
    again = build_manifest(
        replace(_input_from(sample_manifest), generated_at="2026-01-01T00:00:00Z"),
        artifact_root=tmp_path / "package",
    )
    assert again.manifest_hash == sample_manifest.manifest_hash
    assert again.to_dict()["generated_at"] == "2026-01-01T00:00:00Z"
    assert "generated_at" not in sample_manifest.to_dict()


def test_manifest_records_selection_counts_permissions_and_artifact_hashes(
    sample_manifest, tmp_path: Path
) -> None:
    """All required fields are present and artifact digests match file bytes."""
    payload = sample_manifest.to_dict()
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["version"] == "0.1.0"
    assert payload["snapshot_hash"] == SNAPSHOT_HASH
    assert payload["selected_paper_ids"] == [1, 2]
    assert payload["selected_pages"] == [[1, 3], [2, 7]]
    assert payload["measurement_count"] == 2
    assert payload["evidence_count"] == 2
    assert payload["license_ids"] == ["cc-by"]
    assert payload["display_allowed"] is True
    assert payload["download_allowed"] is True
    assert payload["redistribute_allowed"] is False
    assert payload["excluded_total"] == 2
    assert payload["excluded_by_reason"] == [
        {"reason": "missing_pdf", "count": 1},
        {"reason": "pdf_limit", "count": 1},
    ]
    artifacts = payload["artifacts"]
    assert [item["path"] for item in artifacts] == ["pdfs/paper-1.pdf", "pdfs/paper-2.pdf"]
    digests = {item["path"]: item["sha256"] for item in artifacts}
    root = tmp_path / "package"
    assert (
        digests["pdfs/paper-1.pdf"]
        == hashlib.sha256((root / "pdfs/paper-1.pdf").read_bytes()).hexdigest()
    )
    assert (
        digests["pdfs/paper-2.pdf"]
        == hashlib.sha256((root / "pdfs/paper-2.pdf").read_bytes()).hexdigest()
    )
    assert all(len(value) == 64 for value in digests.values())


def test_manifest_hash_changes_with_content_or_policy(sample_manifest, tmp_path: Path) -> None:
    """A content, count, version or permission change changes the hash."""
    base = _input_from(sample_manifest)
    variants = (
        replace(base, version="0.2.0"),
        replace(base, measurement_count=3),
        replace(base, redistribute_allowed=True),
        replace(base, selected_pages=((1, 3),)),
    )
    for variant in variants:
        built = build_manifest(variant, artifact_root=tmp_path / "package")
        assert built.manifest_hash != sample_manifest.manifest_hash
    (tmp_path / "package" / "pdfs" / "paper-1.pdf").write_bytes(b"changed bytes")
    changed = build_manifest(base, artifact_root=tmp_path / "package")
    assert changed.manifest_hash != sample_manifest.manifest_hash


def test_write_manifest_is_atomic_and_repeatable(sample_manifest, tmp_path: Path) -> None:
    """Rewriting a manifest never leaves a partial or temporary file."""
    target = tmp_path / "out" / "manifest.json"
    write_manifest(sample_manifest, target)
    first = target.read_bytes()
    assert json.loads(first)["manifest_hash"] == sample_manifest.manifest_hash
    write_manifest(sample_manifest, target)
    assert target.read_bytes() == first
    assert list(target.parent.glob("*.tmp")) == []


def test_atomic_write_text_replaces_complete_content(tmp_path: Path) -> None:
    """A shorter rewrite replaces the old file in one step."""
    target = tmp_path / "note.txt"
    atomic_write_text(target, "uzun içerik\n" * 100)
    atomic_write_text(target, "kısa\n")
    assert target.read_text(encoding="utf-8") == "kısa\n"
    assert list(tmp_path.glob(".*.tmp")) == []


def test_invalid_manifest_inputs_are_rejected(sample_manifest, tmp_path: Path) -> None:
    """Bad hashes, counts, version and escaping artifact paths fail loudly."""
    base = _input_from(sample_manifest)
    with pytest.raises(ValueError, match="snapshot_hash"):
        build_manifest(replace(base, snapshot_hash="xyz"))
    with pytest.raises(ValueError, match="measurement_count"):
        build_manifest(replace(base, measurement_count=-1))
    with pytest.raises(ValueError, match="version"):
        build_manifest(replace(base, version=""))
    with pytest.raises(ValueError, match="artifact_root"):
        build_manifest(base)
    with pytest.raises(ValueError, match="escapes"):
        build_manifest(replace(base, artifact_paths=("../secret.txt",)), artifact_root=tmp_path)
    with pytest.raises(ValueError, match="missing"):
        build_manifest(replace(base, artifact_paths=("nope.pdf",)), artifact_root=tmp_path)


def test_artifact_records_use_posix_paths() -> None:
    """Artifact records serialize with stable keys and values."""
    artifact = Artifact(path="pdfs/paper.pdf", sha256="c" * 64, size_bytes=12)
    assert artifact.to_dict() == {
        "path": "pdfs/paper.pdf",
        "sha256": "c" * 64,
        "size_bytes": 12,
    }


def _input_from(manifest) -> ManifestInput:
    """Recreate the manifest input from a built manifest."""
    return ManifestInput(
        version=manifest.version,
        snapshot_hash=manifest.snapshot_hash,
        selected_paper_ids=manifest.selected_paper_ids,
        selected_pages=manifest.selected_pages,
        measurement_count=manifest.measurement_count,
        evidence_count=manifest.evidence_count,
        license_ids=manifest.license_ids,
        display_allowed=manifest.display_allowed,
        download_allowed=manifest.download_allowed,
        redistribute_allowed=manifest.redistribute_allowed,
        artifact_paths=tuple(item.path for item in manifest.artifacts),
        excluded_total=manifest.excluded_total,
        excluded_by_reason=manifest.excluded_by_reason,
        excluded_examples=manifest.excluded_examples,
        generated_at=manifest.generated_at,
    )
