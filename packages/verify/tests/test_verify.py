"""Tests for local licence, docs, backup and accessibility gates."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from hydroindex_verify.a11y import verify_axe_asset
from hydroindex_verify.backup import atomic_backup, verify_backup, verify_restore
from hydroindex_verify.docs_check import check_docs
from hydroindex_verify.licenses import check_licenses, check_vendor_ledger, check_web_ui_assets
from hydroindex_verify.perf import measure, run_panel_baseline
from hydroindex_verify.transfer import verify_transfer

ROOT = Path(__file__).resolve().parents[3]
VENDOR = ROOT / "packages/web/src/hydroindex_web/static/vendor"
FONTS = ROOT / "packages/web/src/hydroindex_web/static/fonts"


def test_vendor_ledger_matches_local_hashes() -> None:
    """Every vendored asset has a license, version and matching hash."""
    assert check_vendor_ledger(VENDOR / "LICENSES.md") == ()
    assert verify_axe_asset(VENDOR) == ()


def test_font_ledger_matches_local_hashes() -> None:
    """Every vendored font file has a license, version and matching hash."""
    assert check_vendor_ledger(FONTS / "LICENSES.md") == ()


def test_web_ui_static_manifest_is_gated(tmp_path: Path) -> None:
    """Web-ui static assets need a complete matching SHA256SUMS ledger."""
    static = tmp_path / "packages/web-ui/static/fonts"
    static.mkdir(parents=True)
    font = static / "inter-400.woff2"
    font.write_bytes(b"static font bytes")
    digest = hashlib.sha256(font.read_bytes()).hexdigest()
    sums = tmp_path / "packages/web-ui/static/SHA256SUMS"
    sums.write_text(f"{digest}  fonts/inter-400.woff2\n", encoding="utf-8")
    assert check_web_ui_assets(tmp_path) == ()

    font.write_bytes(b"tampered")
    assert any("hash mismatch" in issue for issue in check_web_ui_assets(tmp_path))

    font.write_bytes(b"static font bytes")
    unlisted = static / "inter-500.woff2"
    unlisted.write_bytes(b"unlisted")
    assert any("unlisted" in issue for issue in check_web_ui_assets(tmp_path))
    unlisted.unlink()
    sums.write_text("not-a-hash  fonts/inter-400.woff2\n", encoding="utf-8")
    assert any("invalid sha256" in issue for issue in check_web_ui_assets(tmp_path))


def test_vendor_subdirectory_manifest_detects_missing_and_modified_files(tmp_path: Path) -> None:
    """Nested vendor bundles are covered by their own SHA256SUMS inventory."""
    vendor = tmp_path / "vendor"
    bundle = vendor / "pdfjs"
    bundle.mkdir(parents=True)
    asset = bundle / "pdf.mjs"
    asset.write_bytes(b"pinned engine")
    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    (vendor / "LICENSES.md").write_text("# ledger\n", encoding="utf-8")
    manifest = bundle / "SHA256SUMS"
    manifest.write_text(f"{digest}  pdf.mjs\n", encoding="utf-8")
    assert check_vendor_ledger(vendor / "LICENSES.md") == ()

    asset.write_bytes(b"tampered")
    assert any("hash mismatch" in issue for issue in check_vendor_ledger(vendor / "LICENSES.md"))

    asset.unlink()
    assert any(
        "missing local file" in issue for issue in check_vendor_ledger(vendor / "LICENSES.md")
    )


def test_license_gate_flags_forbidden_declared_dependency(tmp_path: Path) -> None:
    """A GPL/AGPL runtime dependency is reported, never silently accepted."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["some-lib>=1"]\n',
        encoding="utf-8",
    )
    (tmp_path / "packages").mkdir()
    (tmp_path / "packages" / "bad").mkdir()
    (tmp_path / "packages" / "bad" / "pyproject.toml").write_text(
        '[project]\nname = "bad"\ndependencies = ["bad-lib>=1; license AGPL-3.0"]\n',
        encoding="utf-8",
    )
    issues = check_licenses(tmp_path)
    assert any("bad-lib" in issue or "bad:" in issue for issue in issues)


def test_license_gate_covers_frontend_dependencies(tmp_path: Path) -> None:
    """Web-ui deps must be registered with an allowed licence."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = []\n', encoding="utf-8"
    )
    (tmp_path / "packages" / "web-ui").mkdir(parents=True)
    (tmp_path / "packages" / "web-ui" / "package.json").write_text(
        json.dumps({"dependencies": {"three": "^0.188.0", "mystery": "^1"}}), encoding="utf-8"
    )
    issues = check_licenses(tmp_path)
    assert any("mystery" in issue for issue in issues)
    assert not any("three" in issue for issue in issues)


def test_docs_check_finds_dangling_links_only(tmp_path: Path) -> None:
    """Doc gate resolves relative links and flags missing ones."""
    (tmp_path / "README.md").write_text(
        "ok `packages/ok.txt` [ok](packages/ok.txt) [bad](packages/no.txt)\n", encoding="utf-8"
    )
    (tmp_path / "packages").mkdir()
    (tmp_path / "packages" / "ok.txt").write_text("ok\n", encoding="utf-8")
    issues = check_docs(tmp_path)
    assert any("dangling packages/no.txt" in issue for issue in issues)
    assert not any("dangling packages/ok.txt" in issue for issue in issues)
    assert not any("missing packages/ok.txt" in issue for issue in issues)


def test_transfer_verification_detects_missing_and_modified_files(tmp_path: Path) -> None:
    """The distilled transfer gate checks every manifested artifact."""
    payload = b"damitilmis veri"
    artifact = tmp_path / "artifact.parquet"
    artifact.write_bytes(payload)
    manifest = tmp_path / "TRANSFER.manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "local_path": "artifact.parquet",
                        "size_bytes": len(payload),
                        "sha256": hashlib.sha256(payload).hexdigest(),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert verify_transfer(tmp_path, manifest) == ()
    artifact.write_bytes(payload + b"x")
    assert any("hash mismatch" in issue for issue in verify_transfer(tmp_path, manifest))
    artifact.unlink()
    assert any("missing" in issue for issue in verify_transfer(tmp_path, manifest))


def test_perf_baseline_reports_p50_p95_and_budget(tmp_path: Path) -> None:
    """Performance measure is bounded and fails loudly beyond the cap."""
    result = measure(lambda: object(), iterations=5, budget_ms=1000)
    assert result["iterations"] == 5
    assert result["p50_ms"] <= result["p95_ms"]
    assert result["within_budget"] is True
    assert "local baseline" in result["scope"]
    with pytest.raises(ValueError, match="iterations"):
        measure(lambda: object(), iterations=0, budget_ms=1000)
    report = run_panel_baseline(
        (("ok", lambda: object()),), output=tmp_path / "perf.json", iterations=3
    )
    assert report["ok"]["within_budget"] is True


def test_backup_is_atomic_hash_checked_and_restorable(tmp_path: Path) -> None:
    """Backup manifest survives a restore into a disposable directory."""
    source = tmp_path / "db.sqlite"
    source.write_bytes(b"canonical database bytes")
    manifest = atomic_backup(source, tmp_path / "backup")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert payload["sha256"] == payload["sha256"].lower()
    assert verify_backup(manifest) is True
    restored = verify_restore(manifest, tmp_path / "restore")
    assert restored.read_bytes() == source.read_bytes()
    source.write_bytes(b"changed")
    assert verify_backup(manifest) is True
