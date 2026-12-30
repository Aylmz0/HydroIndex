"""Tests for the PDF-free service worker and deterministic publishing outputs."""

from __future__ import annotations

import pytest
from hydroindex_offline.guide import generate_chapters, generate_summary
from hydroindex_offline.idb import generate_idb_script
from hydroindex_offline.report import (
    ConflictNote,
    MissingNote,
    SourceRef,
    generate_report,
    generate_slides,
)
from hydroindex_offline.service_worker import (
    generate_service_worker,
    write_service_worker,
)


def test_service_worker_caches_only_shell_and_immutable_assets(tmp_path) -> None:
    """Generated script rejects PDFs, Range requests and cross-origin fetches."""
    script = generate_service_worker(
        ["/", "/atlas"],
        ["/assets/panel.a1.css", "/assets/vendor/leaflet.js"],
    )
    assert script == generate_service_worker(
        ["/atlas", "/"],
        ["/assets/vendor/leaflet.js", "/assets/panel.a1.css"],
    )
    assert "request.headers.has('range')" in script
    assert "url.origin !== self.location.origin" in script
    assert "path.toLowerCase().endsWith('.pdf')" in script
    assert "response.status === 200" in script
    with pytest.raises(ValueError, match="PDF"):
        generate_service_worker(["/"], ["/pdfs/1.pdf"])
    with pytest.raises(ValueError, match="escape"):
        generate_service_worker(["/../secret"], [])
    target = tmp_path / "sw" / "sw.js"
    write_service_worker(target, ["/"], [])
    assert target.read_text(encoding="utf-8") == generate_service_worker(["/"], [])


def test_idb_helper_is_deterministic_and_surfaces_quota_errors() -> None:
    """IndexedDB helper is stable and never swallows write failures."""
    script = generate_idb_script()
    assert script == generate_idb_script()
    assert "indexedDB.open" in script
    assert "quota_or_eviction" in script
    assert "window.hydroindexOffline" in script
    assert "pdf" not in script.lower()


def test_report_and_slides_are_deterministic_and_state_gaps(sample_manifest) -> None:
    """Reports cite hash-backed sources and never average conflicts away."""
    source = SourceRef(
        paper_id=349,
        page_no=3,
        url="https://dergipark.org.tr/tr/download/article-file/181173",
        sha256="b" * 64,
        quote="çözünmüş oksijen",
    )
    args = {
        "sources": [source],
        "missing": [MissingNote(label="Zaman serisi", detail="senkron veri yok")],
        "conflicts": [
            ConflictNote(
                label="Çözünmüş oksijen",
                values=("8 mg/l", "15,8 mg/l"),
                detail="Farklı aylar; ortalanmaz",
            )
        ],
    }
    report = generate_report(sample_manifest, **args)  # type: ignore[arg-type]
    assert report == generate_report(sample_manifest, **args)  # type: ignore[arg-type]
    assert sample_manifest.snapshot_hash in report
    assert "b" * 64 in report
    assert "Zaman serisi" in report
    assert "8 mg/l" in report and "15,8 mg/l" in report
    assert "ortalanmaz" in report
    slides = generate_slides(sample_manifest, **args)  # type: ignore[arg-type]
    assert slides == generate_slides(sample_manifest, **args)  # type: ignore[arg-type]
    assert "---" in slides
    assert sample_manifest.snapshot_hash in slides


def test_guide_has_api_data_license_and_contribution_chapters(sample_manifest) -> None:
    """mdBook output is deterministic and covers the reader-facing contracts."""
    summary = generate_summary(sample_manifest)
    chapters = generate_chapters(sample_manifest)
    assert summary == generate_summary(sample_manifest)
    assert "SUMMARY.md" not in summary
    assert "api.md" in summary and "lisans.md" in summary and "katki.md" in summary
    assert set(chapters) >= {"api.md", "veri-modeli.md", "lisans.md", "katki.md"}
    assert all(text.strip() for text in chapters.values())
    assert all(sample_manifest.snapshot_hash in text for text in chapters.values())
