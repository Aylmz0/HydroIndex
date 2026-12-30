"""CLI for local, read-only HydroIndex verification gates."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from hydroindex_verify.a11y import audit_routes, verify_axe_asset
from hydroindex_verify.backup import atomic_backup, verify_backup, verify_restore
from hydroindex_verify.docs_check import check_docs
from hydroindex_verify.licenses import (
    check_licenses,
    check_vendor_ledger,
    check_web_ui_assets,
    documented_exceptions,
    write_sbom,
)


def main(argv: list[str] | None = None) -> int:
    """Run one verification gate and return a process exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "gate", choices=("licenses", "docs", "backup", "a11y", "perf", "gold", "db", "all")
    )
    parser.add_argument("--root", default=".")
    parser.add_argument("--output", default="")
    parser.add_argument("--source", default="")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    output = Path(args.output) if args.output else root / "verification"
    results: dict[str, object] = {}
    failed = False
    if args.gate in {"licenses", "all"}:
        static = root / "packages/web/src/hydroindex_web/static"
        ledger_issues: dict[str, list[str]] = {}
        for name in ("vendor", "fonts"):
            ledger = static / name / "LICENSES.md"
            if ledger.is_file():
                ledger_issues[name] = list(check_vendor_ledger(ledger))
        license_issues = list(check_licenses(root))
        web_ui_issues = list(check_web_ui_assets(root))
        results["licenses"] = license_issues
        results["license_exceptions"] = documented_exceptions(root)
        results["vendor"] = ledger_issues.get("vendor", [])
        results["fonts"] = ledger_issues.get("fonts", [])
        results["web_ui_assets"] = web_ui_issues
        results["sbom"] = str(write_sbom(root, output / "sbom.json"))
        failed |= bool(license_issues or any(ledger_issues.values()) or web_ui_issues)
    if args.gate in {"docs", "all"}:
        results["docs"] = list(check_docs(root))
        failed |= bool(results["docs"])
    if args.gate == "backup":
        if not args.source or not args.output:
            parser.error("backup requires --source and --output")
        manifest = atomic_backup(Path(args.source), Path(args.output))
        restored = verify_restore(manifest, Path(args.output) / "restore-test")
        results["backup"] = {
            "manifest": str(manifest),
            "verified": verify_backup(manifest) and restored.is_file(),
        }
        failed |= not results["backup"]["verified"]  # type: ignore[index]
    if args.gate == "db":
        database = root / "data/HydroIndex.sqlite"
        expected = "e40fc0cf40216c45b1b40a93ec6ef6912f06907e7f95eb4e7d137e6c5a0ba5db"
        if not database.is_file():
            results["db"] = {"status": "missing", "path": str(database)}
            failed = True
        else:
            hasher = hashlib.sha256()
            with database.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    hasher.update(chunk)
            digest = hasher.hexdigest()
            results["db"] = {
                "status": "ok" if digest == expected else "hash_mismatch",
                "path": str(database),
                "size_bytes": database.stat().st_size,
                "sha256": digest,
                "expected_sha256": expected,
            }
            failed |= digest != expected
    if args.gate == "gold":
        from hydroindex_verify.transfer import verify_transfer

        manifest = (
            Path(args.source)
            if args.source
            else root / "data/gold/cachy-2026-11-30/TRANSFER.manifest.json"
        )
        results["gold"] = list(verify_transfer(root, manifest))
        failed |= bool(results["gold"])
    if args.gate == "perf":
        from fastapi.testclient import TestClient
        from hydroindex_web.app import app

        from hydroindex_verify.perf import run_panel_baseline

        client = TestClient(app)
        routes = (("/", lambda: client.get("/")), ("/sular", lambda: client.get("/sular")))
        results["perf"] = run_panel_baseline(
            routes,
            output=Path(args.output) / "perf.json" if args.output else output / "perf.json",
            iterations=30,
        )
        failed |= not all(item["within_budget"] for item in results["perf"].values())  # type: ignore[union-attr]
    if args.gate == "a11y":
        vendor = root / "packages/web/src/hydroindex_web/static/vendor"
        axe_issues = verify_axe_asset(vendor)
        results["axe_asset"] = axe_issues
        failed |= bool(axe_issues)
        if not axe_issues and args.output:
            report = audit_routes(args.base_url, vendor, Path(args.output) / "a11y.json")
            results["a11y"] = report
            failed |= report["status"] == "failed"
    print(json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
