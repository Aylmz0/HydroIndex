"""Deterministic manifest for a bounded, offline HydroIndex package.

The manifest binds a source snapshot to the selected papers, pages, evidence
counts, licence permissions and the SHA-256 digest of every bundled artifact.
Its own digest covers every field except ``generated_at``, so a package built
from the same inputs has the same hash even when generated at a different
time. Writes are atomic and never touch a caller-unspecified location.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from hydroindex_offline.atomic import atomic_write_text

SCHEMA_VERSION = "offline-manifest-v1"
_CHUNK_SIZE = 1024 * 1024
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class Artifact:
    """One bundled file with its content digest.

    Attributes:
        path: Stable POSIX-style path relative to the package root.
        sha256: Lowercase SHA-256 hex digest of the file bytes.
        size_bytes: File size in bytes.
    """

    path: str
    sha256: str
    size_bytes: int

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-ready record for this artifact."""
        return {"path": self.path, "sha256": self.sha256, "size_bytes": self.size_bytes}

    @classmethod
    def from_file(cls, root: Path, relative_path: str) -> Artifact:
        """Digest a file under a package root in bounded memory.

        Args:
            root: Directory that owns the artifact.
            relative_path: Path relative to ``root``.

        Returns:
            Artifact record with normalized path, digest and byte size.

        Raises:
            ValueError: If the path escapes the root or the file is missing.
        """
        normalized = _normalize_relative_path(relative_path)
        source = (Path(root) / normalized).resolve()
        try:
            source.relative_to(Path(root).resolve())
        except ValueError as error:
            raise ValueError(f"artifact path escapes package root: {relative_path}") from error
        if not source.is_file():
            raise ValueError(f"artifact file is missing: {relative_path}")
        digest = hashlib.sha256()
        size = 0
        with source.open("rb") as handle:
            while chunk := handle.read(_CHUNK_SIZE):
                digest.update(chunk)
                size += len(chunk)
        return cls(path=normalized, sha256=digest.hexdigest(), size_bytes=size)


@dataclass(frozen=True)
class Exclusion:
    """One rejected evidence row with an explicit machine-readable reason.

    Attributes:
        paper_id: Paper identifier from the source row.
        page_no: Page number from the source row.
        measurement_id: Measurement identifier from the source row.
        reason: Closed-vocabulary reason code.
    """

    paper_id: int
    page_no: int
    measurement_id: int
    reason: str

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-ready record for this exclusion."""
        return {
            "paper_id": self.paper_id,
            "page_no": self.page_no,
            "measurement_id": self.measurement_id,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class ExclusionSummary:
    """Complete exclusion counts plus a bounded set of example rows.

    Attributes:
        total: Number of excluded rows, including those without an example.
        by_reason: Sorted ``(reason, count)`` pairs.
        examples: Bounded, deterministic sample of excluded rows.
    """

    total: int
    by_reason: tuple[tuple[str, int], ...]
    examples: tuple[Exclusion, ...]

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-ready record for this summary."""
        return {
            "total": self.total,
            "by_reason": [{"reason": reason, "count": count} for reason, count in self.by_reason],
            "examples": [example.to_dict() for example in self.examples],
        }


@dataclass(frozen=True)
class ManifestInput:
    """Selection and policy inputs used to build an offline manifest.

    Attributes:
        version: Offline package version supplied by the caller.
        snapshot_hash: SHA-256 of the source snapshot this package describes.
        selected_paper_ids: Sorted paper identifiers included in the package.
        selected_pages: Sorted ``(paper_id, page_no)`` pairs included.
        measurement_count: Number of distinct selected measurements.
        evidence_count: Number of selected evidence rows.
        license_ids: Sorted licence identifiers covering the package.
        display_allowed: Whether bundled material may be displayed.
        download_allowed: Whether bundled material may be downloaded.
        redistribute_allowed: Whether bundled material may be redistributed.
        artifact_paths: Package-relative paths of bundled files.
        excluded_total: Total number of rows rejected by the selector.
        excluded_by_reason: Sorted ``(reason, count)`` pairs for rejections.
        excluded_examples: Bounded sample of rejected rows.
        generated_at: Optional ISO timestamp; excluded from the manifest hash.
    """

    version: str
    snapshot_hash: str
    selected_paper_ids: tuple[int, ...]
    selected_pages: tuple[tuple[int, int], ...]
    measurement_count: int
    evidence_count: int
    license_ids: tuple[str, ...]
    display_allowed: bool
    download_allowed: bool
    redistribute_allowed: bool
    artifact_paths: tuple[str, ...] = ()
    excluded_total: int = 0
    excluded_by_reason: tuple[tuple[str, int], ...] = ()
    excluded_examples: tuple[Exclusion, ...] = ()
    generated_at: str | None = None


@dataclass(frozen=True)
class OfflineManifest:
    """Immutable manifest with a hash over all deterministic fields.

    Attributes:
        schema_version: Version of this manifest shape.
        version: Offline package version.
        snapshot_hash: SHA-256 of the source snapshot.
        selected_paper_ids: Sorted paper identifiers.
        selected_pages: Sorted ``(paper_id, page_no)`` pairs.
        measurement_count: Number of distinct selected measurements.
        evidence_count: Number of selected evidence rows.
        license_ids: Sorted licence identifiers.
        display_allowed: Display permission flag.
        download_allowed: Download permission flag.
        redistribute_allowed: Redistribution permission flag.
        artifacts: Sorted artifact records with content digests.
        excluded_total: Total number of rejected rows.
        excluded_by_reason: Sorted ``(reason, count)`` pairs for rejections.
        excluded_examples: Bounded sample of rejected rows.
        generated_at: Optional timestamp, not covered by ``manifest_hash``.
        manifest_hash: SHA-256 of the canonical deterministic payload.
    """

    schema_version: str
    version: str
    snapshot_hash: str
    selected_paper_ids: tuple[int, ...]
    selected_pages: tuple[tuple[int, int], ...]
    measurement_count: int
    evidence_count: int
    license_ids: tuple[str, ...]
    display_allowed: bool
    download_allowed: bool
    redistribute_allowed: bool
    artifacts: tuple[Artifact, ...]
    excluded_total: int
    excluded_by_reason: tuple[tuple[str, int], ...]
    excluded_examples: tuple[Exclusion, ...]
    generated_at: str | None
    manifest_hash: str

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-ready manifest, including the optional timestamp."""
        payload = _manifest_payload(self)
        payload["manifest_hash"] = self.manifest_hash
        if self.generated_at is not None:
            payload["generated_at"] = self.generated_at
        return payload


def build_manifest(data: ManifestInput, *, artifact_root: Path | None = None) -> OfflineManifest:
    """Build a manifest and compute its canonical hash.

    Args:
        data: Selection and policy inputs.
        artifact_root: Root used to digest ``data.artifact_paths``. Required
            when artifact paths are present.

    Returns:
        Manifest with sorted artifacts and a deterministic hash.

    Raises:
        ValueError: If a hash, count, version or artifact path is invalid.
    """
    _validate_input(data)
    paths = tuple(dict.fromkeys(_normalize_relative_path(path) for path in data.artifact_paths))
    if paths and artifact_root is None:
        raise ValueError("artifact_root is required when artifact paths are present")
    artifacts = (
        tuple(Artifact.from_file(artifact_root, path) for path in sorted(paths)) if paths else ()
    )
    candidate = OfflineManifest(
        schema_version=SCHEMA_VERSION,
        version=data.version,
        snapshot_hash=data.snapshot_hash,
        selected_paper_ids=data.selected_paper_ids,
        selected_pages=data.selected_pages,
        measurement_count=data.measurement_count,
        evidence_count=data.evidence_count,
        license_ids=data.license_ids,
        display_allowed=data.display_allowed,
        download_allowed=data.download_allowed,
        redistribute_allowed=data.redistribute_allowed,
        artifacts=artifacts,
        excluded_total=data.excluded_total,
        excluded_by_reason=data.excluded_by_reason,
        excluded_examples=data.excluded_examples,
        generated_at=data.generated_at,
        manifest_hash="",
    )
    return replace(candidate, manifest_hash=_hash_payload(_manifest_payload(candidate)))


def write_manifest(manifest: OfflineManifest, path: Path) -> None:
    """Write a manifest as atomically replaced, sorted UTF-8 JSON.

    Args:
        manifest: Manifest to serialize.
        path: Destination file chosen by the caller.
    """
    text = json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    atomic_write_text(path, text)


def _manifest_payload(manifest: OfflineManifest) -> dict[str, object]:
    """Return the hash-covered payload; ``generated_at`` is deliberately absent."""
    return {
        "schema_version": manifest.schema_version,
        "version": manifest.version,
        "snapshot_hash": manifest.snapshot_hash,
        "selected_paper_ids": list(manifest.selected_paper_ids),
        "selected_pages": [list(page) for page in manifest.selected_pages],
        "measurement_count": manifest.measurement_count,
        "evidence_count": manifest.evidence_count,
        "license_ids": list(manifest.license_ids),
        "display_allowed": manifest.display_allowed,
        "download_allowed": manifest.download_allowed,
        "redistribute_allowed": manifest.redistribute_allowed,
        "artifacts": [artifact.to_dict() for artifact in manifest.artifacts],
        "excluded_total": manifest.excluded_total,
        "excluded_by_reason": [
            {"reason": reason, "count": count} for reason, count in manifest.excluded_by_reason
        ],
        "excluded_examples": [example.to_dict() for example in manifest.excluded_examples],
    }


def _hash_payload(payload: dict[str, object]) -> str:
    """Hash a canonical JSON representation of a manifest payload."""
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalize_relative_path(value: str) -> str:
    """Normalize a package-relative POSIX path and reject escaping segments."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("artifact path must be a non-empty string")
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"artifact path escapes package root: {value}")
    normalized = path.as_posix()
    if normalized == ".":
        raise ValueError("artifact path must name a file")
    return normalized


def _validate_input(data: ManifestInput) -> None:
    """Validate manifest inputs before any hashing or file access."""
    if not isinstance(data.version, str) or not data.version.strip():
        raise ValueError("version must be a non-empty string")
    if not _SHA256_RE.fullmatch(data.snapshot_hash or ""):
        raise ValueError("snapshot_hash must be a lowercase SHA-256 hex digest")
    if any(not _is_positive_int(value) for value in data.selected_paper_ids):
        raise ValueError("selected_paper_ids must contain positive integers")
    if any(
        not _is_positive_int(paper_id) or not _is_positive_int(page_no)
        for paper_id, page_no in data.selected_pages
    ):
        raise ValueError("selected_pages must contain positive integers")
    for field in ("measurement_count", "evidence_count", "excluded_total"):
        value = getattr(data, field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{field} must be a non-negative integer")
    if any(not isinstance(item, str) or not item.strip() for item in data.license_ids):
        raise ValueError("license_ids must contain non-empty strings")
    for field in ("display_allowed", "download_allowed", "redistribute_allowed"):
        if not isinstance(getattr(data, field), bool):
            raise ValueError(f"{field} must be a boolean")


def _is_positive_int(value: object) -> bool:
    """Return whether a value is a positive integer and not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
