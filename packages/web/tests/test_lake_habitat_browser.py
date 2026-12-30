"""Real-browser Playwright acceptance, axe WCAG, and FPS tests for /sular/{id} (PH.13)."""

from __future__ import annotations

import gzip
import json
import os
import threading
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import uvicorn
from hydroindex_web import app as app_module
from playwright.sync_api import sync_playwright
from src.storage import init_db

_WEB_DIR = Path(__file__).resolve().parents[1] / "src" / "hydroindex_web"
_ENGINE_JS_PATH = _WEB_DIR / "static" / "habitat" / "habitat_engine.js"
_AXE_PATH = _WEB_DIR / "static" / "vendor" / "axe.min.js"


@pytest.fixture(scope="module")
def prod_server(tmp_path_factory):
    """Start the production app with seeded Van Gölü and Boş Göl SQLite + habitat artifacts."""
    root = tmp_path_factory.mktemp("prod_habitat")
    db = root / "prod.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'J1'), ('j2', 'J2')")
    conn.executemany(
        "INSERT INTO articles (id, journal_id, title, oai_identifier) VALUES (?, ?, ?, ?)",
        [
            (1, 1, "Van pH Çalışması 1", "oai:x/1"),
            (2, 2, "Van pH Çalışması 2", "oai:x/2"),
        ],
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin, area_km2, lat, lon)"
        " VALUES (?, ?, 'lake', 'Van', ?, 38.6, 42.9)",
        [(1, "Van Gölü", 3713.0), (2, "Boş Göl", 12.0)],
    )
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, time_precision, page_no, quote_span,"
        " confidence, extraction_method)"
        " VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.9, 'pattern-v1')",
        [
            (1, "ph", 9.8, "pH", 9.8, "", "2007", "year", 2, "Van Gölü pH 9,8 ölçüldü"),
            (2, "ph", 9.6, "pH", 9.6, "", "2008", "year", 4, "Van Gölü pH 9,6 bulundu"),
            (1, "temperature", 22.0, "°C", 22.0, "°C", "2016", "year", 5, "Sıcaklık 22 °C"),
            (1, "dissolved_oxygen", 7.4, "mg/L", 7.4, "g/m³", None, None, 6, "Oksijen 7,4 mg/L"),
        ],
    )
    conn.commit()
    conn.close()

    hdir = root / "habitat"
    hdir.mkdir()
    schema = pa.schema(
        [
            ("mention_id", pa.string()),
            ("paper_id", pa.string()),
            ("page_no", pa.int64()),
            ("water_body_id", pa.string()),
            ("link_scope", pa.string()),
            ("taxon_id", pa.string()),
            ("matched_name", pa.string()),
            ("taxon_name", pa.string()),
            ("rank", pa.string()),
            ("taxonomic_status", pa.string()),
            ("mention_type", pa.string()),
            ("habitat_zone", pa.string()),
            ("zone_quote", pa.string()),
            ("quote_span", pa.string()),
            ("extraction_method", pa.string()),
        ]
    )
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "mention_id": "m1",
                    "paper_id": "1",
                    "page_no": 2,
                    "water_body_id": "1",
                    "link_scope": "same_page",
                    "taxon_id": "gbif:2361843",
                    "matched_name": "Alburnus tarichi",
                    "taxon_name": "Alburnus tarichi",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "presence",
                    "habitat_zone": "pelagic",
                    "zone_quote": "pelajik",
                    "quote_span": "Alburnus tarichi pelajik sularda yaşar",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m2",
                    "paper_id": "2",
                    "page_no": 3,
                    "water_body_id": "1",
                    "link_scope": "same_page",
                    "taxon_id": "gbif:2361843",
                    "matched_name": "Alburnus tarichi",
                    "taxon_name": "Alburnus tarichi",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "absence",
                    "habitat_zone": "benthic",
                    "zone_quote": "dip",
                    "quote_span": "dipte bulunmamaktadır",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m3",
                    "paper_id": "2",
                    "page_no": 4,
                    "water_body_id": "1",
                    "link_scope": "same_paper",
                    "taxon_id": "gbif:2366596",
                    "matched_name": "Cyprinus carpio",
                    "taxon_name": "Cyprinus carpio",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "presence",
                    "habitat_zone": "littoral",
                    "zone_quote": "kıyı",
                    "quote_span": "zayıf bağ",
                    "extraction_method": "taxon-mentions-v1",
                },
            ],
            schema=schema,
        ),
        hdir / "taxon-mentions.parquet",
    )
    (hdir / "occurrences.jsonl").write_text(
        json.dumps(
            {
                "occurrence_id": "occ1",
                "taxon_id": "gbif:2119518",
                "scientific_name": "Arctodiaptomus spinosus",
                "water_body_id": "1",
                "match_method": "spatial_inside",
                "basis_of_record": "HUMAN_OBSERVATION",
                "occurrence_status": "present",
                "license_id": "CC-BY-4.0",
                "coordinates_suppressed": False,
                "source_record_url": "https://www.gbif.org/occurrence/1",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (hdir / "features.jsonl").write_text(
        json.dumps(
            {
                "feature_id": "f1",
                "feature_key": "microbialite",
                "habitat_zone": "benthic",
                "water_body_id": "1",
                "paper_id": "1",
                "page_no": 2,
                "quote_span": "Van Gölü tabanında mikrobiyalit kuleleri bulunur",
                "extraction_method": "habitat-traits-v1",
                "review_status": "human_verified",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (hdir / "traits.jsonl").write_text(
        json.dumps(
            {
                "trait_id": "t1",
                "trait_key": "no_winter_freeze",
                "scene_effect": "ice_free_winter",
                "water_body_id": "1",
                "paper_id": "1",
                "page_no": 2,
                "quote_span": "Van Gölü yüksek tuzluluk ve sodalı yapısı nedeniyle kışın donmaz",
                "extraction_method": "habitat-traits-v1",
                "review_status": "human_verified",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    prev_db = os.environ.get("HYDROINDEX_DB")
    prev_hdir = os.environ.get("HYDROINDEX_HABITAT_DIR")
    os.environ["HYDROINDEX_DB"] = str(db)
    os.environ["HYDROINDEX_HABITAT_DIR"] = str(hdir)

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
    if prev_db is None:
        os.environ.pop("HYDROINDEX_DB", None)
    else:
        os.environ["HYDROINDEX_DB"] = prev_db
    if prev_hdir is None:
        os.environ.pop("HYDROINDEX_HABITAT_DIR", None)
    else:
        os.environ["HYDROINDEX_HABITAT_DIR"] = prev_hdir


def test_habitat_engine_gzip_budget() -> None:
    size = len(gzip.compress(_ENGINE_JS_PATH.read_bytes()))
    print(f"Production habitat_engine.js gzipped bytes: {size}")
    assert size <= 60 * 1024


def test_production_habitat_browser_acceptance_axe_and_fps(prod_server) -> None:
    axe_source = _AXE_PATH.read_text(encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 840})
        page = context.new_page()
        console_errors: list[str] = []
        page.on("pageerror", lambda err: console_errors.append(str(err)))

        # Homepage axe + mobile check
        page.goto(f"{prod_server}/", wait_until="domcontentloaded")
        page.evaluate(axe_source)
        home_axe = page.evaluate(
            "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })"
        )
        assert [v for v in home_axe["violations"] if v["impact"] in {"critical", "serious"}] == []
        assert page.evaluate(
            "async () => { await document.fonts.ready;"
            " return [...document.fonts].some((face) =>"
            " face.family.includes('Source Sans 3') && face.status === 'loaded'); }"
        )

        # Production /sular/1 living habitat scene
        page.goto(f"{prod_server}/sular/1", wait_until="domcontentloaded")
        page.wait_for_function(
            "() => Boolean(window.__HYDROINDEX_PROD_HABITAT__)"
            " && window.__HYDROINDEX_PROD_HABITAT__.getState().entityCount > 0"
        )
        state = page.evaluate("() => window.__HYDROINDEX_PROD_HABITAT__.getState()")
        assert state["renderer"] == "isometric-diorama-v2"
        assert state["layer"] == "none"
        assert state["season"] == "neutral"
        assert state["periodYears"] == 5
        assert console_errors == []
        assert "Örnek — kanıt değil" not in page.content()
        assert page.locator("#hab-left-panel").is_visible()
        assert page.locator("#hab-layers-heading").text_content() == "Veri Katmanları"
        assert page.locator("#hab-sources-panel").is_visible()
        assert page.locator("#hab-sources-heading").text_content() == "Makale Kaynakları"

        # Real evidenced pins present; same_paper weak link absent from scene pins
        assert page.locator('#hab-pins button[data-entity-key="env:ph"]').is_visible()
        assert page.locator('#hab-pins button[data-entity-key="taxon:gbif:2361843"]').is_visible()
        assert page.locator(
            '#hab-pins button[data-entity-key="trait:no_winter_freeze"]'
        ).is_visible()
        assert page.locator('#hab-pins button[data-entity-key="feature:microbialite"]').is_visible()
        assert page.locator('#hab-pins button[data-entity-key="taxon:gbif:2366596"]').count() == 0

        # Default axe WCAG 2.0/2.1 AA scan
        page.evaluate(axe_source)
        axe_default = page.evaluate(
            "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })"
        )
        assert [
            v for v in axe_default["violations"] if v["impact"] in {"critical", "serious"}
        ] == []

        # Click env:ph pin -> drawer opens with verbatim quotes & direct #olcum- link
        page.click('#hab-pins button[data-entity-key="env:ph"]')
        page.wait_for_function(
            "() => document.getElementById('hab-drawer-body').innerText.includes('9,8')"
        )
        assert 'href="/makaleler/1#olcum-' in page.locator("#hab-entity-drawer").inner_html()

        # Click taxon:gbif:2361843 -> presence & absence separated
        page.click('#hab-pins button[data-entity-key="taxon:gbif:2361843"]')
        page.wait_for_function(
            "() => document.getElementById('hab-drawer-body').innerText.includes('dipte bulunmamaktadır')"
        )
        assert "ayrı gösteriliyor" in page.locator("#hab-drawer-conflicts").inner_text()
        assert page.locator("#hab-sources-panel").is_hidden()

        # Layer pH + Period 2000-2004 empty check + Winter ice-free trait
        page.click("#hab-btn-layer")
        page.click('#hab-panel-layer button[data-layer="ph"]')
        page.wait_for_function(
            "() => document.getElementById('hab-layer-status').innerText.includes('Uzamsal dağılım değildir')"
        )
        assert "çelişkili" in page.locator("#hab-layer-status").inner_text()

        # Drawer + layer open axe scan
        axe_open = page.evaluate(
            "axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa'] })"
        )
        assert [v for v in axe_open["violations"] if v["impact"] in {"critical", "serious"}] == []

        page.keyboard.press("Escape")
        assert page.locator("#hab-entity-drawer").is_hidden()
        assert page.locator("#hab-sources-panel").is_visible()

        page.click("#hab-btn-period")
        page.locator("#hab-period-slider").fill("4")
        page.locator("#hab-period-slider").dispatch_event("input")
        page.wait_for_function(
            "() => document.getElementById('hab-layer-status').innerText.includes('Bu dönemde ölçüm yok')"
        )

        page.click("#hab-btn-season")
        page.click('#hab-panel-season button[data-season="winter"]')
        assert "Görsel mevsim — veri değildir" in page.locator("#hab-panel-season").inner_text()
        assert page.locator(
            '#hab-pins button[data-entity-key="trait:no_winter_freeze"]'
        ).is_visible()

        # Measure FPS & test Pause
        fps = page.evaluate("() => window.__HYDROINDEX_PROD_HABITAT__.measureFps(400)")
        print(f"Measured production habitat FPS: {fps}")
        assert fps > 0

        page.click("#hab-btn-pause")
        assert page.get_attribute("#hab-btn-pause", "aria-pressed") == "true"
        assert page.evaluate("() => window.__HYDROINDEX_PROD_HABITAT__.isRunning()") is False

        # Mobile reflow checks on / and /sular/1
        for url in (f"{prod_server}/", f"{prod_server}/sular/1"):
            page.goto(url, wait_until="domcontentloaded")
            for vw, vh in ((320, 640), (390, 844)):
                page.set_viewport_size({"width": vw, "height": vh})
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth <= window.innerWidth"
                )
                assert overflow is True, f"Horizontal overflow on {url} at {vw}x{vh}"

        # Empty water body /sular/2 honest empty state
        page.set_viewport_size({"width": 1280, "height": 840})
        page.goto(f"{prod_server}/sular/2", wait_until="domcontentloaded")
        page.wait_for_function("() => !document.getElementById('hab-empty-banner').hidden")
        assert "kanıtlı varlık yok" in page.locator("#hab-empty-banner").inner_text()
        assert console_errors == []

        # Reduced-motion context starts static
        rm_context = browser.new_context(reduced_motion="reduce")
        rm_page = rm_context.new_page()
        rm_page.goto(f"{prod_server}/sular/1", wait_until="domcontentloaded")
        rm_page.wait_for_function("() => Boolean(window.__HYDROINDEX_PROD_HABITAT__)")
        assert rm_page.evaluate("() => window.__HYDROINDEX_PROD_HABITAT__.isRunning()") is False
        rm_context.close()
        browser.close()


def test_habitat_invisible_pins_leave_tab_order(prod_server) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 840})
        page.goto(f"{prod_server}/sular/1", wait_until="domcontentloaded")
        page.wait_for_function(
            "() => Boolean(window.__HYDROINDEX_PROD_HABITAT__)"
            " && window.__HYDROINDEX_PROD_HABITAT__.getState().entityCount > 0"
        )

        # Zoom in and pan so part of the diorama leaves the viewport.
        page.locator("#hab-viewport").focus()
        for _ in range(6):
            page.click("#hab-btn-zoom-in")
        page.locator("#hab-viewport").focus()
        for _ in range(5):
            page.keyboard.press("ArrowDown")

        pins = page.evaluate(
            """() => [...document.querySelectorAll('#hab-pins .hab-pin')].map((pin) => ({
                key: pin.dataset.entityKey,
                hidden: pin.hidden,
                opacity: getComputedStyle(pin).opacity,
            }))"""
        )
        assert pins
        assert any(pin["hidden"] for pin in pins)
        for pin in pins:
            if pin["hidden"]:
                assert pin["opacity"] == "0"

        hidden_key = next(pin["key"] for pin in pins if pin["hidden"])
        page.evaluate(
            """(key) => document
                .querySelector(`#hab-pins .hab-pin[data-entity-key="${key}"]`)
                .focus()""",
            hidden_key,
        )
        assert page.evaluate("() => document.activeElement.closest('.hab-pin') === null")

        # Every pin reached via Tab is rendered and fully opaque.
        visible_keys = {pin["key"] for pin in pins if not pin["hidden"]}
        visited: set[str] = set()
        for _ in range(200):
            page.keyboard.press("Tab")
            focused = page.evaluate(
                """() => {
                    const pin = document.activeElement.closest('#hab-pins .hab-pin');
                    if (!pin) return null;
                    return {
                        key: pin.dataset.entityKey,
                        hidden: pin.hidden,
                        opacity: getComputedStyle(pin).opacity,
                    };
                }"""
            )
            if focused is None:
                continue
            assert focused["hidden"] is False
            assert focused["opacity"] == "1"
            visited.add(focused["key"])
            if visited == visible_keys:
                break
        assert visited == visible_keys

        browser.close()


def test_habitat_arrow_keys_do_not_scroll_page(prod_server) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 600})
        page.goto(f"{prod_server}/sular/1", wait_until="domcontentloaded")
        page.wait_for_function(
            "() => Boolean(window.__HYDROINDEX_PROD_HABITAT__)"
            " && window.__HYDROINDEX_PROD_HABITAT__.getState().entityCount > 0"
        )
        page.evaluate(
            """() => {
                const filler = document.createElement('div');
                filler.style.height = '2000px';
                document.body.appendChild(filler);
            }"""
        )
        assert page.evaluate("() => document.documentElement.scrollHeight > window.innerHeight")

        page.locator("#hab-viewport").focus()
        page.evaluate("() => window.scrollTo(0, 0)")
        page.evaluate(
            """() => {
                window.__HAB_KEY_DEFAULT_PREVENTED__ = {};
                document.addEventListener('keydown', (ev) => {
                    window.__HAB_KEY_DEFAULT_PREVENTED__[ev.key] = ev.defaultPrevented;
                });
            }"""
        )
        before = page.evaluate(
            """() => ({
                panY: window.__HYDROINDEX_PROD_HABITAT__.getState().panY,
                scrollY: window.scrollY,
            })"""
        )
        page.keyboard.press("ArrowDown")
        page.keyboard.press("a")
        after = page.evaluate(
            """() => ({
                panY: window.__HYDROINDEX_PROD_HABITAT__.getState().panY,
                scrollY: window.scrollY,
                prevented: window.__HAB_KEY_DEFAULT_PREVENTED__,
            })"""
        )
        assert after["scrollY"] == before["scrollY"] == 0
        assert after["panY"] != before["panY"]
        assert after["prevented"]["ArrowDown"] is True
        assert after["prevented"]["a"] is False

        browser.close()
