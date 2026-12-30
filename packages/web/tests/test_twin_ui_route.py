"""Additive `/ikiz/{id}` FastAPI shell, 404 policy and static mounts (issue #83)."""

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
_CSP_PREFIX = "default-src 'self'"


@pytest.fixture()
def synthetic_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "twin").mkdir(parents=True)
    (dist / "entity-workshop").mkdir(parents=True)
    (dist / "sular.html").write_text(
        "<!doctype html><html><body><main>twin shell</main>"
        "<script>window.__hydroTwinShell = true;</script></body></html>",
        encoding="utf-8",
    )
    (dist / "twin" / "lake-1.json").write_text(
        json.dumps({"water_body_id": 1, "schema_version": "lake-twin-bundle/1"}),
        encoding="utf-8",
    )
    (dist / "entity-workshop" / "entity-workshop-v1.json").write_text(
        json.dumps({"schema": 1}), encoding="utf-8"
    )
    (dist / "ikiz").mkdir(parents=True)
    (dist / "ikiz" / "index.html").write_text(
        "<!doctype html><html><body><main>twin catalog shell</main>"
        "<script>window.__hydroTwinCatalog = true;</script></body></html>",
        encoding="utf-8",
    )
    (dist / "twin" / "manifest.json").write_text(
        json.dumps(
            {
                "schema": "hydroindex-twin-static-v1",
                "bundle_schema_version": "lake-twin-bundle/1",
                "lakes": [{"water_body_id": 1}],
            }
        ),
        encoding="utf-8",
    )
    return dist


@pytest.fixture()
def read_db(tmp_path: Path) -> Path:
    db = tmp_path / "twin-route.sqlite"
    conn = init_db(db)
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (?, ?, 'lake', 'Van')",
        [
            (1, "Van Gölü"),
            (4, "Eğirdir Gölü"),
            (17, "Salda Gölü"),
        ],
    )
    conn.commit()
    conn.close()
    return db


def _write_bundle(dist: Path, body_id: int) -> None:
    (dist / "twin" / f"lake-{body_id}.json").write_text(
        json.dumps({"water_body_id": body_id, "schema_version": "lake-twin-bundle/1"}),
        encoding="utf-8",
    )


def _write_manifest(dist: Path, ids: list[int]) -> None:
    for body_id in ids:
        _write_bundle(dist, body_id)
    (dist / "twin" / "manifest.json").write_text(
        json.dumps(
            {
                "schema": "hydroindex-twin-static-v1",
                "bundle_schema_version": "lake-twin-bundle/1",
                "lakes": [{"water_body_id": body_id} for body_id in ids],
            }
        ),
        encoding="utf-8",
    )


def _probe(dist: Path, db: Path, paths: list[str]) -> dict[str, dict]:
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
        " 'ct': r.headers.get('content-type', ''), 'body': r.text}\n"
        "print(json.dumps(out))\n"
    )
    env = {
        **os.environ,
        "PYTHONPATH": f"{_WEB_SRC}{os.pathsep}{_MINER_ROOT}",
        "HYDROINDEX_WEB_UI_DIR": str(dist),
        "HYDROINDEX_SERVE_UI": "1",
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


def _script_src(csp: str) -> str:
    for part in csp.split(";"):
        trimmed = part.strip()
        if trimmed.startswith("script-src "):
            return trimmed[len("script-src ") :]
    return ""


def test_ikiz_known_id_200_unknown_404_hashed_csp_and_mounts(
    synthetic_dist: Path, read_db: Path
) -> None:
    shell = (synthetic_dist / "sular.html").read_text(encoding="utf-8")
    catalog_shell = (synthetic_dist / "ikiz" / "index.html").read_text(encoding="utf-8")
    results = _probe(
        synthetic_dist,
        read_db,
        [
            "/ikiz",
            "/ikiz/1",
            "/ikiz/2",
            "/ikiz/4",
            "/ikiz/0",
            "/ikiz/999",
            "/twin/lake-1.json",
            "/twin/manifest.json",
            "/entity-workshop/entity-workshop-v1.json",
        ],
    )

    catalog = results["/ikiz"]
    assert catalog["status"] == 200
    assert catalog["body"] == catalog_shell
    catalog_script_src = _script_src(catalog["csp"])
    assert catalog_script_src.startswith("'self' 'sha256-"), catalog_script_src
    assert "unsafe-inline" not in catalog_script_src
    assert "unsafe-eval" not in catalog["csp"]
    assert catalog["csp"].startswith(_CSP_PREFIX)

    known = results["/ikiz/1"]
    assert known["status"] == 200
    assert known["body"] == shell
    script_src = _script_src(known["csp"])
    assert script_src.startswith("'self' 'sha256-"), script_src
    assert "unsafe-inline" not in script_src
    assert "unsafe-eval" not in known["csp"]
    assert known["csp"].startswith(_CSP_PREFIX)

    # Unlisted bodies and a DB-known body without an exported twin bundle are 404.
    assert results["/ikiz/2"]["status"] == 404
    assert results["/ikiz/4"]["status"] == 404
    assert results["/ikiz/0"]["status"] == 404
    assert results["/ikiz/999"]["status"] == 404
    assert results["/ikiz/999"]["body"] == shell

    # Static twin, manifest and entity-workshop mounts are present and serve dist bytes.
    assert results["/twin/lake-1.json"]["status"] == 200
    assert '"water_body_id": 1' in results["/twin/lake-1.json"]["body"]
    assert results["/twin/manifest.json"]["status"] == 200
    assert '"hydroindex-twin-static-v1"' in results["/twin/manifest.json"]["body"]
    assert results["/entity-workshop/entity-workshop-v1.json"]["status"] == 200
    assert '"schema": 1' in results["/entity-workshop/entity-workshop-v1.json"]["body"]


def test_ikiz_manifest_gate_regression_live_vds_mismatch(
    synthetic_dist: Path, read_db: Path
) -> None:
    """SQLite has only [1, 4, 17]; static manifest + bundles have [1, 2, 5, 17]."""
    shell = (synthetic_dist / "sular.html").read_text(encoding="utf-8")
    _write_manifest(synthetic_dist, [1, 2, 5, 17])
    _write_bundle(synthetic_dist, 999)
    results = _probe(
        synthetic_dist,
        read_db,
        [
            "/ikiz/2",
            "/ikiz/5",
            "/ikiz/0",
            "/ikiz/4525",
            "/ikiz/99",
            "/ikiz/999",
        ],
    )

    for path in ("/ikiz/2", "/ikiz/5"):
        assert results[path]["status"] == 200
        assert results[path]["body"] == shell
        script_src = _script_src(results[path]["csp"])
        assert script_src.startswith("'self' 'sha256-"), script_src
        assert "unsafe-inline" not in script_src

    # Unlisted IDs and an orphan bundle not present in the manifest stay 404.
    for path in ("/ikiz/0", "/ikiz/4525", "/ikiz/99", "/ikiz/999"):
        assert results[path]["status"] == 404
        assert results[path]["body"] == shell


def test_ikiz_missing_or_corrupt_manifest_fails_closed(synthetic_dist: Path, read_db: Path) -> None:
    shell = (synthetic_dist / "sular.html").read_text(encoding="utf-8")
    manifest = synthetic_dist / "twin" / "manifest.json"
    manifest.write_text("{not json", encoding="utf-8")
    corrupt = _probe(synthetic_dist, read_db, ["/ikiz/1"])
    assert corrupt["/ikiz/1"]["status"] == 404
    assert corrupt["/ikiz/1"]["body"] == shell

    manifest.unlink()
    missing = _probe(synthetic_dist, read_db, ["/ikiz/1"])
    assert missing["/ikiz/1"]["status"] == 404
    assert missing["/ikiz/1"]["body"] == shell
