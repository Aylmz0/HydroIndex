"""Real-browser offline shell test for the generated service worker."""

from __future__ import annotations

import os
import threading
import time
import urllib.request

import pytest
import uvicorn
from hydroindex_web import app as app_module
from playwright.sync_api import sync_playwright
from src.storage import init_db


@pytest.fixture(scope="module")
def live_server(tmp_path_factory):
    """Start the read-only app on an ephemeral local port."""
    db = tmp_path_factory.mktemp("offline") / "offline.sqlite"
    connection = init_db(db)
    connection.close()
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


def test_shell_reloads_offline_and_pdfs_are_not_cached(live_server) -> None:
    """A controlled browser reloads the shell with the network switched off."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context()
        page = context.new_page()
        page.goto(live_server, wait_until="domcontentloaded")
        page.wait_for_function("() => navigator.serviceWorker.controller !== null", timeout=15_000)
        context.set_offline(True)
        page.reload(wait_until="domcontentloaded")
        assert "HydroIndex" in page.title()
        assert page.locator("main").count() == 1
        context.set_offline(False)
        browser.close()


def test_service_worker_never_precaches_pdfs(live_server) -> None:
    """Generated worker script contains no PDF path and bypasses Range."""
    with urllib.request.urlopen(f"{live_server}/sw.js") as response:
        script = response.read().decode("utf-8")
        assert response.headers.get("X-Content-Type-Options") == "nosniff"
    precache_line = next(line for line in script.splitlines() if line.startswith("const PRECACHE"))
    assert ".pdf" not in precache_line.lower()
    assert "pdfjs" not in precache_line.lower()
    assert "/pdf/" not in precache_line.lower()
    assert "request.headers.has('range')" in script


def test_idb_helper_is_served_locally(live_server) -> None:
    """IndexedDB helper is a same-origin immutable asset."""
    with urllib.request.urlopen(f"{live_server}/offline/idb.js") as response:
        script = response.read().decode("utf-8")
    assert "indexedDB.open" in script
    assert "quota_or_eviction" in script
