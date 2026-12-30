"""Tests for the read-only scenario laboratory UI."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_scenario.artifact import build_manifest, write_run
from hydroindex_web import app as app_module


@pytest.fixture
def client(tmp_path, monkeypatch):
    scenario_dir = tmp_path / "runs"
    manifest = build_manifest(
        config={"volume_m3": 100, "assumptions": ["well-mixed"]},
        inputs=[{"volume_m3": 100}],
        outputs=[{"volume_m3": 105, "status": "ok"}],
        run_id="demo-run",
        scenario_id="demo",
        validation={"status": "verified"},
    )
    write_run(
        scenario_dir / "demo-run",
        manifest=manifest,
        inputs=[{"volume_m3": 100}],
        outputs=[{"volume_m3": 105, "status": "ok"}],
        metrics={},
        report="Keşif senaryosu",
    )
    monkeypatch.setenv("HYDROINDEX_SCENARIO_DIR", str(scenario_dir))
    return TestClient(app_module.app)


def test_scenario_list_is_read_only_and_shows_status(client):
    text = client.get("/senaryolar").text
    assert "demo-run" in text
    assert "verified" in text or "Keşif" in text
    assert "kalibre edilmemiş" in text


def test_scenario_detail_shows_artifact_hashes(client):
    text = client.get("/senaryolar/demo-run").text
    assert "config_hash" in text
    assert "exploratory_scenario" in text
    assert "100" in text


@pytest.mark.parametrize("run_id", ["../secret", "bad id", "a/b"])
def test_scenario_detail_rejects_unsafe_ids(client, run_id):
    response = client.get(f"/senaryolar/{run_id}")
    assert response.status_code in {400, 404, 422}
