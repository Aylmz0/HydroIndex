"""Local test configuration and shared fixtures for the offline package."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from hydroindex_offline.manifest import (  # noqa: E402
    Exclusion,
    ManifestInput,
    build_manifest,
)

SNAPSHOT_HASH = "a" * 64
SOURCE_HASH = "b" * 64


@pytest.fixture
def sample_manifest(tmp_path: Path):
    """Build a small manifest backed by two real artifact files."""
    root = tmp_path / "package"
    (root / "pdfs").mkdir(parents=True)
    (root / "pdfs" / "paper-1.pdf").write_bytes(b"paper one bytes")
    (root / "pdfs" / "paper-2.pdf").write_bytes(b"paper two bytes")
    data = ManifestInput(
        version="0.1.0",
        snapshot_hash=SNAPSHOT_HASH,
        selected_paper_ids=(1, 2),
        selected_pages=((1, 3), (2, 7)),
        measurement_count=2,
        evidence_count=2,
        license_ids=("cc-by",),
        display_allowed=True,
        download_allowed=True,
        redistribute_allowed=False,
        artifact_paths=("pdfs/paper-2.pdf", "pdfs/paper-1.pdf"),
        excluded_total=2,
        excluded_by_reason=(("missing_pdf", 1), ("pdf_limit", 1)),
        excluded_examples=(Exclusion(paper_id=3, page_no=1, measurement_id=9, reason="pdf_limit"),),
        generated_at=None,
    )
    return build_manifest(data, artifact_root=root)
