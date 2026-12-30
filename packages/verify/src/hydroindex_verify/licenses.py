"""FOSS licence gate and local vendor asset inventory."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from importlib import metadata
from pathlib import Path

_FORBIDDEN = re.compile(r"\b(GPL|AGPL|SSPL|RSAL|Elastic License|UNKNOWN)\b", re.IGNORECASE)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*`([0-9a-f]{64})`")


def _project_roots(root: Path) -> list[Path]:
    """Return the repository root package manifests."""
    return [root / "pyproject.toml", *sorted((root / "packages").glob("*/pyproject.toml"))]


_ALLOWED_EXCEPTIONS = {
    "scipy": "SciPy bundled runtime libraries (GCC Runtime Library Exception 3.1)",
}


def documented_exceptions(root: Path) -> dict[str, str]:
    """Return distribution names with a recorded runtime-library exception."""
    del root
    return dict(_ALLOWED_EXCEPTIONS)


_FRONTEND_ALLOWED = {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-3", "ISC"}
_FRONTEND_LICENSES = {
    "@lucide/svelte": "ISC",
    "maplibre-gl": "BSD-3-Clause",
    "three": "MIT",
    "@sveltejs/adapter-static": "MIT",
    "@sveltejs/kit": "MIT",
    "@sveltejs/vite-plugin-svelte": "MIT",
    "@types/node": "MIT",
    "@types/three": "MIT",
    "playwright": "Apache-2.0",
    "svelte": "MIT",
    "svelte-check": "MIT",
    "typescript": "Apache-2.0",
    "vite": "MIT",
}


def _frontend_issues(root: Path) -> list[str]:
    """Every web-ui direct dependency must be registered with an allowed licence.

    The registry below mirrors the direct dependencies in ``package.json``;
    unregistered names and any licence outside MIT/Apache-2.0/BSD-3/ISC are
    reported.
    """
    manifest = root / "packages" / "web-ui" / "package.json"
    if not manifest.is_file():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"web-ui: unreadable package.json: {exc}"]
    issues: list[str] = []
    for group in ("dependencies", "devDependencies"):
        for name in data.get(group, {}):
            licence = _FRONTEND_LICENSES.get(name)
            if licence is None:
                issues.append(f"web-ui: unregistered frontend dependency: {name}")
            elif licence not in _FRONTEND_ALLOWED:
                issues.append(f"web-ui: forbidden frontend licence {name}: {licence}")
    return issues


def check_web_ui_assets(root: Path) -> tuple[str, ...]:
    """Verify the vendored web-ui static tree against its SHA256SUMS ledger.

    The retired illustrated panorama corpus and its ``assets-pilot.json``
    licence manifest were removed by issue #131. The remaining static tree
    (fonts, cards, entity-workshop/design-system files and twin data) is
    locked by the top-level ``packages/web-ui/static/SHA256SUMS`` inventory;
    any missing file, unlisted sibling or hash drift is reported.
    """
    static = root / "packages/web-ui/static"
    if not static.is_dir():
        return ()
    issues: list[str] = []
    sums = static / "SHA256SUMS"
    if not sums.is_file():
        issues.append("web-ui: missing static/SHA256SUMS")
    else:
        issues.extend(f"web-ui static: {issue}" for issue in _check_bundle_manifest(sums))
    return tuple(sorted(set(issues)))


def check_licenses(root: Path) -> tuple[str, ...]:
    """Report forbidden strong-copyleft runtime dependencies.

    Scans workspace manifests, installed distribution metadata and the
    vendored web-ui static asset manifest. A distribution is exempt only when
    it is recorded in ``_ALLOWED_EXCEPTIONS``; every other GPL/AGPL signal is
    reported so a human records the decision explicitly.
    """
    issues: list[str] = [*_frontend_issues(root), *check_web_ui_assets(root)]
    exceptions = set(documented_exceptions(root))
    for manifest in _project_roots(root):
        if not manifest.is_file():
            issues.append(f"missing manifest: {manifest.name}")
            continue
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        declared = list(data.get("project", {}).get("dependencies", []))
        for group in data.get("dependency-groups", {}).values():
            declared.extend(group)
        for dependency in declared:
            if _FORBIDDEN.search(str(dependency)):
                issues.append(f"{manifest.parent.name}: {dependency}")
    for distribution in metadata.distributions():
        license_text = distribution.metadata.get("License") or ""
        classifiers = distribution.metadata.get_all("Classifier") or []
        text = "\n".join([license_text, *classifiers])
        if _FORBIDDEN.search(text):
            name = distribution.metadata.get("Name") or "unknown"
            if name.lower() not in exceptions:
                issues.append(f"installed:{name}")
    return tuple(sorted(set(issues)))


def check_vendor_ledger(ledger: Path) -> tuple[str, ...]:
    """Verify every ledger row has a licence and a matching local SHA-256.

    Bundles in a subdirectory (for example ``pdfjs/``) keep a ``SHA256SUMS``
    inventory covering every file in that directory. Each listed file and every
    unlisted sibling are checked, so a partial vendor copy cannot pass.
    """
    issues: list[str] = []
    if not ledger.is_file():
        return (f"missing ledger: {ledger}",)
    seen: set[str] = set()
    for line in ledger.read_text(encoding="utf-8").splitlines():
        match = _ROW.match(line)
        if not match:
            continue
        filename, version, _source, license_text, digest = match.groups()
        if not version.strip() or not license_text.strip():
            issues.append(f"{filename}: missing version or licence")
        if not _SHA256.fullmatch(digest):
            issues.append(f"{filename}: invalid sha256")
        seen.add(filename)
        artifact = ledger.parent / filename
        if not artifact.is_file():
            issues.append(f"{filename}: missing local file")
            continue
        actual = hashlib.sha256(artifact.read_bytes()).hexdigest()
        if actual != digest:
            issues.append(f"{filename}: hash mismatch")
    for artifact in sorted(ledger.parent.glob("*.js")):
        if artifact.name not in seen:
            issues.append(f"{artifact.name}: unlisted vendor asset")
    for manifest in sorted(ledger.parent.glob("*/SHA256SUMS")):
        issues.extend(_check_bundle_manifest(manifest))
    return tuple(sorted(set(issues)))


def _check_bundle_manifest(manifest: Path) -> list[str]:
    """Check one nested vendor bundle against its SHA256SUMS inventory."""
    directory = manifest.parent
    issues: list[str] = []
    listed: set[str] = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            issues.append(f"{manifest.name}: malformed row")
            continue
        digest, relative = parts[0], parts[1].strip()
        if not _SHA256.fullmatch(digest):
            issues.append(f"{relative}: invalid sha256")
        target = (directory / relative).resolve()
        if not target.is_relative_to(directory.resolve()):
            issues.append(f"{relative}: escapes vendor bundle")
            continue
        listed.add(relative)
        if not target.is_file():
            issues.append(f"{relative}: missing local file")
            continue
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            issues.append(f"{relative}: hash mismatch")
    for artifact in sorted(directory.rglob("*")):
        if not artifact.is_file() or artifact.name == "SHA256SUMS":
            continue
        relative = str(artifact.relative_to(directory))
        if relative not in listed:
            issues.append(f"{relative}: unlisted vendor asset")
    return issues


def write_sbom(root: Path, output: Path) -> dict:
    """Write a local software bill of materials as deterministic JSON."""
    import json

    packages = sorted(
        {
            (distribution.metadata.get("Name") or "unknown", distribution.version)
            for distribution in metadata.distributions()
        }
    )
    static = root / "packages/web/src/hydroindex_web/static"
    vendor = static / "vendor"
    fonts = static / "fonts"
    web_ui_static = root / "packages/web-ui/static"
    vendor_sha256 = {
        str(path.relative_to(vendor)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(vendor.rglob("*"))
        if path.is_file()
    }
    font_sha256 = {
        str(path.relative_to(fonts)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(fonts.rglob("*"))
        if path.is_file()
    }
    web_ui_sha256 = {
        str(path.relative_to(web_ui_static)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(web_ui_static.rglob("*"))
        if path.is_file()
    }
    payload = {
        "schema": "hydroindex-sbom-v1",
        "vendor_assets": sorted(vendor_sha256),
        "vendor_sha256": vendor_sha256,
        "font_assets": sorted(font_sha256),
        "font_sha256": font_sha256,
        "web_ui_assets": sorted(web_ui_sha256),
        "web_ui_sha256": web_ui_sha256,
        "web_ui_asset_issues": list(check_web_ui_assets(root)),
        "issues": list(check_licenses(root)),
        "documented_exceptions": documented_exceptions(root),
        "packages": [{"name": name, "version": version} for name, version in packages],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return payload


__all__ = [
    "check_licenses",
    "check_vendor_ledger",
    "check_web_ui_assets",
    "documented_exceptions",
    "write_sbom",
]
