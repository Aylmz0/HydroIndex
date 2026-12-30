"""Stage 1a preview gate + Stage 1b production cutover (#40, #41)."""

import os
import subprocess
import sys
from pathlib import Path

from hydroindex_web import app as app_module


def test_preview_dir_resolution(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<h1>preview</h1>", encoding="utf-8")
    monkeypatch.setenv("HYDROINDEX_PREVIEW_UI", "1")
    monkeypatch.setenv("HYDROINDEX_WEB_UI_DIR", str(dist))
    assert app_module._web_ui_preview_dir() == dist
    monkeypatch.delenv("HYDROINDEX_PREVIEW_UI")
    assert app_module._web_ui_preview_dir() is None
    monkeypatch.setenv("HYDROINDEX_PREVIEW_UI", "1")
    monkeypatch.setenv("HYDROINDEX_WEB_UI_DIR", str(tmp_path / "missing"))
    assert app_module._web_ui_preview_dir() is None


def test_preview_mount_absent_without_gate():
    # Import-time mount only happens with HYDROINDEX_PREVIEW_UI set; the
    # default test environment never sets it, so live routes stay untouched.
    paths = {getattr(r, "path", "") for r in app_module.app.routes}
    if app_module._preview_ui_dir is None:
        assert "/preview-ui" not in paths


def test_web_ui_dir_resolution_and_rollback(tmp_path, monkeypatch):
    """Cutover dir resolution: on when dist exists, off via rollback env."""
    dist = tmp_path / "dist"
    dist.mkdir()
    monkeypatch.setenv("HYDROINDEX_WEB_UI_DIR", str(dist))
    monkeypatch.delenv("HYDROINDEX_SERVE_UI", raising=False)
    assert app_module._web_ui_dir() is None  # gate off: Jinja fallback
    monkeypatch.setenv("HYDROINDEX_SERVE_UI", "1")
    assert app_module._web_ui_dir() == dist
    monkeypatch.setenv("HYDROINDEX_SERVE_UI", "0")
    assert app_module._web_ui_dir() is None
    monkeypatch.setenv("HYDROINDEX_SERVE_UI", "1")
    monkeypatch.setenv("HYDROINDEX_WEB_UI_DIR", str(tmp_path / "missing"))
    assert app_module._web_ui_dir() is None


def _run_client(tmp_path: Path, extra_env: dict[str, str]) -> str:
    """Import the app in a fresh interpreter with ``extra_env`` and probe pages."""
    src = Path(__file__).resolve().parents[1] / "src"
    script = (
        "from fastapi.testclient import TestClient\n"
        "from hydroindex_web.app import app\n"
        "c = TestClient(app, raise_server_exceptions=False)\n"
        "for p in ('/', '/harita', '/atlas', '/karsilastir', '/sular/42'):\n"
        "    r = c.get(p)\n"
        "    print(p, r.status_code, r.text[:60].replace(chr(10), ' '))\n"
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(src),
        "HYDROINDEX_WEB_UI_DIR": str(tmp_path / "dist"),
        **extra_env,
    }
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_cutover_serves_dist_pages(tmp_path):
    """Stage 1b: /, /harita, /sular/{id} serve dist; any id uses the shell."""
    dist = tmp_path / "dist"
    (dist / "harita").mkdir(parents=True)
    (dist / "sular" / "1").mkdir(parents=True)
    (dist / "index.html").write_text("<h1>ASTRO-HOME</h1>", encoding="utf-8")
    (dist / "harita" / "index.html").write_text("<h1>ASTRO-HARITA</h1>", encoding="utf-8")
    (dist / "sular" / "1" / "index.html").write_text("<h1>ASTRO-DETAIL</h1>", encoding="utf-8")
    (dist / "atlas.html").write_text("<h1>ASTRO-ATLAS</h1>", encoding="utf-8")
    (dist / "karsilastir.html").write_text("<h1>ASTRO-COMPARE</h1>", encoding="utf-8")
    out = _run_client(tmp_path, {"HYDROINDEX_SERVE_UI": "1"})
    assert "/ 200 <h1>ASTRO-HOME</h1>" in out
    assert "/harita 200 <h1>ASTRO-HARITA</h1>" in out
    assert "/sular/42 200 <h1>ASTRO-DETAIL</h1>" in out
    assert "/atlas 200 <h1>ASTRO-ATLAS</h1>" in out
    assert "/karsilastir 200 <h1>ASTRO-COMPARE</h1>" in out


def test_cutover_rollback_env_restores_jinja(tmp_path):
    """Rollback: HYDROINDEX_SERVE_UI=0 must not serve the Astro pages."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<h1>ASTRO-HOME</h1>", encoding="utf-8")
    out = _run_client(tmp_path, {"HYDROINDEX_SERVE_UI": "0"})
    assert "ASTRO-HOME" not in out


def test_web_ui_csp_hashes_inline_bootstrap_without_unsafe_inline(tmp_path):
    """Web-ui pages get strict script-src with exact inline-script hashes."""
    import base64
    import hashlib

    inline = "window.__boot = 1;"
    dist = tmp_path / "dist"
    (dist / "sular" / "1").mkdir(parents=True)
    (dist / "sular" / "1" / "index.html").write_text(
        f'<script>{inline}</script><script src="/_app/start.js"></script>',
        encoding="utf-8",
    )
    digest = base64.b64encode(hashlib.sha256(inline.encode("utf-8")).digest()).decode("ascii")
    csp = app_module._web_ui_csp(dist)
    directives = dict(part.strip().split(" ", 1) for part in csp.split(";") if part.strip())
    assert directives["script-src"] == f"'self' 'sha256-{digest}'"
    assert "unsafe-inline" not in directives["script-src"]

    src = Path(__file__).resolve().parents[1] / "src"
    script = (
        "from fastapi.testclient import TestClient\n"
        "from hydroindex_web.app import app\n"
        "c = TestClient(app, raise_server_exceptions=False)\n"
        "print(c.get('/sular/1').headers['Content-Security-Policy'])\n"
        "print(c.get('/prototip/habitat').headers['Content-Security-Policy'])\n"
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(src),
        "HYDROINDEX_WEB_UI_DIR": str(dist),
        "HYDROINDEX_SERVE_UI": "1",
    }
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    web_csp, jinja_csp = proc.stdout.splitlines()
    assert f"script-src 'self' 'sha256-{digest}';" in web_csp
    assert "unsafe-inline" not in web_csp.split("script-src", 1)[1].split(";", 1)[0]
    assert "script-src 'self';" in jinja_csp
