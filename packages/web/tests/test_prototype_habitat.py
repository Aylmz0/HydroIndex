"""Tests for the Van Gölü 2.5D living habitat prototype (Faz H, PH.2)."""

from __future__ import annotations

import gzip
import json
import os
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from playwright.sync_api import sync_playwright
from src.storage import init_db

_WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "hydroindex_web"
_FIXTURE_PATH = _WEB_DIR / "prototype_habitat_fixture.json"
_SCENE_JS_PATH = _WEB_DIR / "static" / "prototype" / "habitat_scene.js"
_AXE_PATH = _WEB_DIR / "static" / "vendor" / "axe.min.js"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROINDEX_DB", str(tmp_path / "missing.sqlite"))
    return TestClient(app_module.app)


@pytest.fixture(scope="module")
def live_server(tmp_path_factory):
    """Start the prototype app on an ephemeral local port for Playwright tests."""
    db = tmp_path_factory.mktemp("habitat") / "habitat.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.commit()
    conn.close()
    previous = os.environ.get("HYDROINDEX_DB")
    os.environ["HYDROINDEX_DB"] = str(db)
    config = uvicorn.Config(app_module.app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("local test server did not start")
    port = server.servers[0].sockets[0].getsockname()[1]  # type: ignore[union-attr]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)
    if previous is None:
        os.environ.pop("HYDROINDEX_DB", None)
    else:
        os.environ["HYDROINDEX_DB"] = previous


def test_habitat_prototype_serves_without_db_and_uses_local_assets(client) -> None:
    response = client.get("/prototip/habitat")
    assert response.status_code == 200
    text = response.text
    assert 'lang="tr"' in text
    assert "/prototip/assets/habitat.css" in text
    assert "/prototip/assets/habitat_scene.js" in text
    assert "unpkg.com" not in text
    assert "jsdelivr.net" not in text
    assert "fonts.googleapis.com" not in text
    assert "Şematik kesit" in text
    assert "Örnek — kanıt değil" in text
    assert "Bölgesi kanıtlanmamış" in text
    assert "<noscript>" in text
    assert "e40fc0cf40216c45b1b40a93ec6ef6912f06907e7f95eb4e7d137e6c5a0ba5db" in text


def test_english_prototype_alias_redirects(client) -> None:
    response = client.get("/prototype", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/prototip/habitat"


def test_production_lake_page_never_shows_placeholder_stamp(tmp_path, monkeypatch) -> None:
    db = tmp_path / "prod.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    prod_client = TestClient(app_module.app)
    response = prod_client.get("/sular/1")
    assert response.status_code == 200
    assert "Örnek — kanıt değil" not in response.text


def test_habitat_fixture_contract_and_js_budget() -> None:
    fixture = json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert len(fixture["measurements"]) >= 16
    for row in fixture["measurements"]:
        assert row["paper_id"]
        assert int(row["page_no"]) > 0
        assert str(row["quote_span"]).strip()
        assert str(row["extraction_method"]).strip()
        assert str(row["source_url"]).startswith("https://")
    placeholders = [ent for ent in fixture["entities"] if ent.get("is_placeholder")]
    assert placeholders
    for ent in placeholders:
        assert "Örnek" in ent["stamp"]

    gzipped_size = len(gzip.compress(_SCENE_JS_PATH.read_bytes()))
    assert gzipped_size <= 60 * 1024


def test_habitat_prototype_browser_interactions_and_a11y(live_server) -> None:
    axe_source = _AXE_PATH.read_text(encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 840})
        page = context.new_page()
        console_errors: list[str] = []
        page.on("pageerror", lambda err: console_errors.append(str(err)))

        page.goto(f"{live_server}/prototip/habitat", wait_until="domcontentloaded")
        page.wait_for_function("() => Boolean(window.__HYDROINDEX_HABITAT__)")

        # Opening view: default neutral daylight, no active layer, no errors
        initial = page.evaluate("() => window.__HYDROINDEX_HABITAT__.getState()")
        assert initial["layer"] == "none"
        assert initial["season"] == "neutral"
        assert initial["periodIndex"] == 0
        assert initial["periodYears"] == 5
        assert console_errors == []

        # Default state axe WCAG 2.0/2.1 AA scan
        page.evaluate(axe_source)
        axe_default = page.evaluate(
            "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })"
        )
        serious_default = [
            v for v in axe_default["violations"] if v["impact"] in {"critical", "serious"}
        ]
        assert serious_default == []

        # Open pH buoy -> drawer opens with real quotes & #page= link, Escape closes
        page.click('button[data-entity-key="env:ph"]')
        assert not page.locator("#entity-drawer").is_hidden()
        drawer_text = page.locator("#entity-drawer").inner_text()
        assert "9.73" in drawer_text or "9,73" in drawer_text
        assert "#page=" in page.locator("#entity-drawer").inner_html()

        # Open Layers -> select pH -> verify honest label & real 2005-2009 conflict, 2000-2004 empty
        page.click("#btn-toggle-layer")
        page.click('button[data-layer="ph"]')
        status_text = page.locator("#hab-layer-status").inner_text()
        assert "Uzamsal dağılım değildir" in status_text
        assert "çelişkili" in status_text

        # Drawer + layer open axe scan
        axe_open = page.evaluate(
            "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })"
        )
        serious_open = [v for v in axe_open["violations"] if v["impact"] in {"critical", "serious"}]
        assert serious_open == []

        page.keyboard.press("Escape")
        assert page.locator("#entity-drawer").is_hidden()

        # Period slider: 2005-2009 has conflict; 2000-2004 has no data
        page.click("#btn-toggle-period")
        page.locator("#period-slider").fill("5")
        page.locator("#period-slider").dispatch_event("input")
        assert "2005–2009" in page.locator("#period-readout").inner_text()
        assert "çelişkili" in page.locator("#hab-layer-status").inner_text()

        page.locator("#period-slider").fill("4")
        page.locator("#period-slider").dispatch_event("input")
        assert "Bu dönemde ölçüm yok" in page.locator("#hab-layer-status").inner_text()

        # Season selector -> Winter -> visual season badge & Van ice-free trait
        page.click("#btn-toggle-season")
        page.click('button[data-season="winter"]')
        assert "Görsel mevsim — veri değildir" in page.locator("#panel-season").inner_text()
        assert page.locator(
            '#habitat-pins button[data-entity-key="trait:no_winter_freeze"]'
        ).is_visible()

        # Measure FPS while running, then verify Pause stops rAF
        fps = page.evaluate("() => window.__HYDROINDEX_HABITAT__.measureFps(400)")
        assert fps > 0
        print(f"Measured habitat prototype FPS: {fps}")

        page.click("#btn-pause")
        assert page.get_attribute("#btn-pause", "aria-pressed") == "true"
        assert page.evaluate("() => window.__HYDROINDEX_HABITAT__.isRunning()") is False

        # Mobile reflow at 320x640 and 390x844
        for vw, vh in ((320, 640), (390, 844)):
            page.set_viewport_size({"width": vw, "height": vh})
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth <= window.innerWidth"
            )
            assert overflow is True

        # Reduced-motion context starts paused
        rm_context = browser.new_context(reduced_motion="reduce")
        rm_page = rm_context.new_page()
        rm_page.goto(f"{live_server}/prototip/habitat", wait_until="domcontentloaded")
        rm_page.wait_for_function("() => Boolean(window.__HYDROINDEX_HABITAT__)")
        assert rm_page.evaluate("() => window.__HYDROINDEX_HABITAT__.isRunning()") is False
        rm_context.close()
        browser.close()
