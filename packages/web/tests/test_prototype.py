"""Tests for the isolated Faz 6 aesthetic prototype."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROINDEX_DB", str(tmp_path / "missing.sqlite"))
    return TestClient(app_module.app)


@pytest.mark.parametrize("path", ["/prototip", "/prototip/su-detay?body=1", "/prototip/arastirma"])
def test_prototype_pages_are_local_and_semantic(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert 'lang="tr"' in response.text
    assert 'name="viewport"' in response.text
    assert "/prototip/assets/prototype.css" in response.text
    assert "unpkg.com" not in response.text
    assert "jsdelivr.net" not in response.text
    assert "fonts.googleapis.com" not in response.text
    assert "/home/" not in response.text


def test_prototype_does_not_need_database(client):
    assert client.get("/prototip").status_code == 200


def test_detail_uses_live_fixture_evidence(client):
    response = client.get("/prototip/su-detay?body=1")
    assert response.status_code == 200
    assert "Van Gölü" in response.text
    assert "e40fc0cf40216c45b1b40a93ec6ef6912f06907e7f95eb4e7d137e6c5a0ba5db" in response.text
    assert "Kanıt" in response.text
    assert "sayfa" in response.text.lower()
    assert 'href="https://' in response.text
    assert "#page=" in response.text


def test_research_filters_by_property(client):
    response = client.get("/prototip/arastirma?property=temperature")
    assert response.status_code == 200
    assert "temperature" in response.text
    assert "°C" in response.text


@pytest.mark.parametrize("state", ["loading", "empty", "conflict", "error"])
def test_research_preview_states(client, state):
    response = client.get(f"/prototip/arastirma?state={state}")
    assert response.status_code == 200
    assert f"state-{state}" in response.text


def test_unknown_preview_state_is_rejected(client):
    assert client.get("/prototip/arastirma?state=invented").status_code == 400


def test_prototype_css_is_served_locally(client):
    response = client.get("/prototip/assets/prototype.css")
    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]
    assert "prefers-reduced-motion" in response.text


def test_existing_panel_is_unchanged(client, tmp_path, monkeypatch):
    from src.storage import init_db

    path = tmp_path / "panel.sqlite"
    conn = init_db(path)
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    response = client.get("/")
    assert response.status_code == 200
    assert "KANITLI SU ATLAS" in response.text
    assert "prototip/assets/prototype.css" not in response.text
