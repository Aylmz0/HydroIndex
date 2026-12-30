"""Local axe-core asset check and an honest browser-audit report."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

_AXE_SHA256 = "b511cd9dec01c76f4b2ad1723b66b6db37d4c2eb4ed199076e1829d9ee7b75e3"
_ROUTES = ("/", "/sular", "/harita", "/kartlar", "/sozluk", "/senaryolar")
_SEVERITIES = ("critical", "serious")


def verify_axe_asset(vendor_dir: Path) -> tuple[str, ...]:
    """Return issues for a missing or modified local axe-core asset."""
    asset = vendor_dir / "axe.min.js"
    if not asset.is_file():
        return ("axe.min.js missing",)
    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    if digest != _AXE_SHA256:
        return (f"axe.min.js hash mismatch: {digest}",)
    return ()


def audit_routes(
    base_url: str,
    vendor_dir: Path,
    output: Path,
    *,
    routes: tuple[str, ...] = _ROUTES,
) -> dict:
    """Run axe-core over routes when Playwright is installed.

    A missing browser is reported as ``skipped`` with a reason; it is never
    reported as a clean audit. Critical and serious findings fail the report.
    """
    issues = list(verify_axe_asset(vendor_dir))
    if issues:
        report = {"status": "blocked", "reason": "; ".join(issues), "routes": [], "findings": []}
        _write(output, report)
        return report
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError:
        report = {
            "status": "skipped",
            "reason": "playwright kurulu değil; tarayıcı denetimi yapılmadı",
            "routes": list(routes),
            "findings": [],
        }
        _write(output, report)
        return report
    axe_source = (vendor_dir / "axe.min.js").read_text(encoding="utf-8")
    findings: list[dict] = []
    checked: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        for route in routes:
            page.goto(f"{base_url.rstrip('/')}{route}", wait_until="domcontentloaded")
            page.add_script_tag(content=axe_source)
            result = page.evaluate(
                "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })"
            )
            checked.append(route)
            for violation in result.get("violations", []):
                if violation.get("impact") in _SEVERITIES:
                    findings.append(
                        {
                            "route": route,
                            "id": violation.get("id"),
                            "impact": violation.get("impact"),
                            "nodes": len(violation.get("nodes", [])),
                        }
                    )
        browser.close()
    report = {
        "status": "failed" if findings else "passed",
        "reason": "",
        "routes": checked,
        "findings": findings,
    }
    _write(output, report)
    return report


def _write(output: Path, report: dict) -> None:
    """Write an audit report atomically."""
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)


__all__ = ["audit_routes", "verify_axe_asset"]
