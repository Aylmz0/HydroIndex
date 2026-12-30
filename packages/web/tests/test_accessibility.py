"""Tests for the accessible measurement explorer (P2.8)."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "a11y.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'area', 656, 'km²', 656000000, 'm²', '2005', 14, 'alan 656', 0.9,"
        " 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    return TestClient(app_module.app)


def test_page_shell_has_skip_link_viewport_and_main_landmark(client):
    text = client.get("/sular/1").text
    assert 'name="viewport"' in text
    assert 'class="skip-link"' in text
    assert 'href="#main"' in text
    assert '<main id="main"' in text
    assert 'aria-label="Ana gezinme"' in text


def test_water_detail_has_semantic_measurement_table(client):
    text = client.get("/sular/1").text
    assert "<table>" in text
    assert "<caption>" in text
    assert 'scope="col"' in text
    assert 'scope="row"' in text
    assert 'role="region"' in text
    assert 'tabindex="0"' in text
    assert 'aria-label="Ölçüm tablosu"' in text
    assert "ekran okuyucu özeti" in text.lower()
    assert "Yöntem" in text
    assert "pattern-v1" in text


def test_article_evidence_table_keeps_evidence_id(client):
    text = client.get("/makaleler/1").text
    assert "<table>" in text
    assert "id='olcum-1'" in text
    assert "<q>alan 656</q>" in text
    assert "scope='row'" in text
