"""Real-browser acceptance for the embedded PDF.js evidence viewer (issue #2)."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from hydroindex_core.filenames import pdf_filename
from hydroindex_web import app as app_module
from pdf_fixture import build_pdf
from playwright.sync_api import sync_playwright
from src.storage import init_db

_WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "hydroindex_web"
_AXE_PATH = _WEB_DIR / "static" / "vendor" / "axe.min.js"


@pytest.fixture(scope="module")
def viewer_server(tmp_path_factory):
    """Serve a two-page allowlisted PDF through the real app."""
    root = tmp_path_factory.mktemp("pdfjs_viewer")
    db = root / "viewer.sqlite"
    pdf_dir = root / "pdfs"
    pdf_dir.mkdir()
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier, pdf_url) VALUES"
        " (1, 'Göl', 'oai:test/article/1', 'https://example.org/paper.pdf')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.commit()
    conn.close()
    (pdf_dir / pdf_filename("oai:test/article/1")).write_bytes(
        build_pdf(["Page One Evidence", "Page Two Evidence"])
    )

    previous_db = os.environ.get("HYDROINDEX_DB")
    previous_pdf = os.environ.get("HYDROINDEX_PDF_DIR")
    os.environ["HYDROINDEX_DB"] = str(db)
    os.environ["HYDROINDEX_PDF_DIR"] = str(pdf_dir)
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
    for name, previous in (
        ("HYDROINDEX_DB", previous_db),
        ("HYDROINDEX_PDF_DIR", previous_pdf),
    ):
        if previous is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = previous


def test_page_fragment_opens_requested_page_with_keyboard_and_text_alternative(
    viewer_server,
) -> None:
    axe_source = _AXE_PATH.read_text(encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page_errors: list[str] = []
        request_urls: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("request", lambda request: request_urls.append(request.url))

        page.goto(f"{viewer_server}/pdf/1#page=2", wait_until="domcontentloaded")
        page.wait_for_function(
            "() => window.__HYDROINDEX_PDF__"
            " && window.__HYDROINDEX_PDF__.getState().ready"
            " && window.__HYDROINDEX_PDF__.getState().page === 2"
            " && document.getElementById('pdf-text').textContent.includes('Page Two Evidence')",
            timeout=20_000,
        )
        state = page.evaluate("() => window.__HYDROINDEX_PDF__.getState()")
        assert state["numPages"] == 2
        assert state["page"] == 2
        assert page.locator("#pdf-page-count").text_content().strip() == "/ 2"
        assert page.locator("#pdf-canvas").get_attribute("aria-label") == "Sayfa 2 görüntüsü"
        assert "Page Two Evidence" in page.locator("#pdf-text").text_content()
        assert page.locator("#pdf-status").text_content().strip() == "Sayfa 2 / 2"
        assert page_errors == []
        assert [
            url
            for url in request_urls
            if not url.startswith(viewer_server) and not url.startswith(("data:", "blob:"))
        ] == []

        page.locator("#pdf-viewer").click()
        page.keyboard.press("ArrowLeft")
        page.wait_for_function(
            "() => window.__HYDROINDEX_PDF__.getState().page === 1"
            " && document.getElementById('pdf-text').textContent.includes('Page One Evidence')",
            timeout=10_000,
        )
        assert page.url.endswith("#page=1")

        page.evaluate(axe_source)
        axe_result = page.evaluate(
            "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })"
        )
        assert [
            violation
            for violation in axe_result["violations"]
            if violation["impact"] in {"critical", "serious"}
        ] == []

        context.close()
        browser.close()
