"""Gate 2 G2-8 production serving and rollback proof against the built web-ui dist."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from src.storage import init_db

_WEB_ROOT = Path(__file__).resolve().parents[1]
_WEB_SRC = _WEB_ROOT / "src"
_MINER_ROOT = _WEB_ROOT.parent / "miner"
_DIST = _WEB_ROOT.parent / "web-ui" / "dist"

_BUILT_SHELLS = {
    "/": "index.html",
    "/harita": "harita.html",
    "/atlas": "atlas.html",
    "/karsilastir": "karsilastir.html",
    "/sular/1": "sular.html",
}


@pytest.fixture(scope="module")
def built_dist() -> Path:
    """The real adapter-static build produced by ``npm run build``."""
    if not (_DIST / "index.html").is_file():
        pytest.skip("packages/web-ui/dist is not built (run `npm run build` in packages/web-ui)")
    return _DIST


@pytest.fixture
def read_db(tmp_path: Path) -> Path:
    """Minimal schema so rollback Jinja routes render without the production DB."""
    db = tmp_path / "rollback.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:test/1')"
    )
    conn.execute(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (1, 'Van Gölü', 'lake', 'Van')"
    )
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'ph', 9.8, 'pH', 9.8, '', 2, 'Van Gölü pH 9,8', 0.9, 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    return db


def _probe(dist: Path, db: Path, serve_ui: str, paths: list[str]) -> dict[str, dict]:
    """Import the FastAPI app in a fresh interpreter with the configured gate."""
    script = (
        "import json\n"
        "from fastapi.testclient import TestClient\n"
        "from hydroindex_web.app import app\n"
        "c = TestClient(app, raise_server_exceptions=False)\n"
        "paths = " + repr(paths) + "\n"
        "out = {}\n"
        "for p in paths:\n"
        "    r = c.get(p)\n"
        "    out[p] = {'status': r.status_code, 'csp': r.headers.get('content-security-policy', ''),"
        " 'body': r.text}\n"
        "print(json.dumps(out))\n"
    )
    env = {
        **os.environ,
        "PYTHONPATH": f"{_WEB_SRC}{os.pathsep}{_MINER_ROOT}",
        "HYDROINDEX_WEB_UI_DIR": str(dist),
        "HYDROINDEX_SERVE_UI": serve_ui,
        "HYDROINDEX_DB": str(db),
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
    return json.loads(proc.stdout)


def _directives(csp: str) -> dict[str, str]:
    return {
        part.strip().split(" ", 1)[0]: part.strip().split(" ", 1)[1]
        for part in csp.split(";")
        if " " in part
    }


def test_serve_ui_on_serves_built_dist_with_strict_hashed_csp(built_dist, read_db):
    """HYDROINDEX_SERVE_UI=1 serves the built dist/ shells and hashed CSP."""
    paths = list(_BUILT_SHELLS)
    results = _probe(built_dist, read_db, "1", paths)
    for path, filename in _BUILT_SHELLS.items():
        item = results[path]
        assert item["status"] == 200, path
        assert item["body"] == (built_dist / filename).read_text(encoding="utf-8"), path
        assert 'class="masthead"' not in item["body"], path
        directives = _directives(item["csp"])
        script_src = directives["script-src"]
        assert script_src.startswith("'self' 'sha256-"), (path, script_src)
        assert "unsafe-inline" not in script_src, (path, script_src)
        assert "unsafe-eval" not in script_src, (path, script_src)
        assert directives["object-src"] == "'none'", path
        assert directives["frame-ancestors"] == "'none'", path


def test_serve_ui_off_restores_jinja_and_404s_new_shells(built_dist, read_db):
    """HYDROINDEX_SERVE_UI=0 restores Jinja routes and removes /atlas + /karsilastir."""
    results = _probe(
        built_dist, read_db, "0", ["/", "/sular/1", "/harita", "/atlas", "/karsilastir"]
    )
    for path in ("/", "/sular/1", "/harita"):
        item = results[path]
        assert item["status"] == 200, path
        assert 'class="masthead"' in item["body"], path
        assert "/_app/" not in item["body"], path
        directives = _directives(item["csp"])
        assert directives["script-src"] == "'self'", (path, directives["script-src"])
        assert "unsafe-inline" not in directives["script-src"], path
        assert "unsafe-eval" not in item["csp"], path
    for path in ("/atlas", "/karsilastir"):
        assert results[path]["status"] == 404, path
