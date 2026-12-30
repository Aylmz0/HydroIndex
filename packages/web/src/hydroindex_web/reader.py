"""Reader-facing pages: cards, glossary, method, licences and ecology."""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Callable
from html import escape
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from hydroindex_content.fixtures import sample_claim_card, sample_lesson
from hydroindex_content.glossary import GLOSSARY_TERMS
from hydroindex_content.lesson import export_lesson
from hydroindex_offline.idb import generate_idb_script
from hydroindex_offline.service_worker import generate_service_worker
from hydroindex_temporal.series import breakpoints, mann_kendall

_MAX_TREND_ROWS = 500
_MAX_OCR_ROWS = 100


def _card(text: str, *, title: str, footnote: str = "") -> str:
    """Render one evidence card with a source footnote."""
    note = f'<p class="card__source">{escape(footnote)}</p>' if footnote else ""
    return f'<article class="card"><h3>{escape(title)}</h3><p>{escape(text)}</p>{note}</article>'


def _license_ledgers() -> str:
    """Read the local vendor and font license ledgers without network access."""
    static = Path(__file__).resolve().parent / "static"
    ledgers = ("vendor/LICENSES.md", "fonts/LICENSES.md")
    try:
        return "\n\n".join((static / name).read_text(encoding="utf-8") for name in ledgers)
    except OSError:
        return "Yerel lisans defteri bulunamadı."


def build_reader_router(
    session_factory: Any,
    render: Any,
    snapshot_hash: Any,
    observation_filter: Callable[[str], tuple[str, list[Any]]],
) -> APIRouter:
    """Create reader routes from the web app's read-only dependencies."""
    router = APIRouter()

    @router.get("/kartlar", response_class=HTMLResponse, name="reader_cards")
    def reader_cards() -> HTMLResponse:
        """Show sourced claim cards with their review state."""
        card = sample_claim_card()
        cards = _card(
            card.explanation,
            title=card.title,
            footnote=(
                f"Kaynak: {card.evidence_links[0].label}, "
                f"sayfa {card.evidence_links[0].page_no}; "
                f"inceleme durumu: {card.review_status.value}"
            ),
        )
        return render(
            "Kanıtlı bilgi kartları",
            "<h1>Kanıtlı bilgi kartları</h1>"
            "<p>Her kartın kaynağı ve inceleme durumu görünür; taslak kart yayında değildir.</p>"
            + cards,
        )

    @router.get("/sozluk", response_class=HTMLResponse, name="reader_glossary")
    def reader_glossary() -> HTMLResponse:
        """Show the Turkish glossary with evidence requirements."""
        rows = "".join(
            "<tr>"
            f'<th scope="row">{escape(term.term)}</th>'
            f"<td>{escape(term.technical_term)}</td>"
            f"<td>{escape(term.plain_explanation)}</td>"
            f"<td>{escape(term.evidence_requirement)}</td>"
            "</tr>"
            for term in GLOSSARY_TERMS
        )
        body = (
            "<h1>Su sözlüğü</h1>"
            "<p>Terimler ölçüm, sınır, projeksiyon ve simülasyon dillerini birbirinden ayırır.</p>"
            '<div class="table-region"><table><caption>Sözlük terimleri</caption>'
            "<thead><tr><th scope='col'>Terim</th><th scope='col'>Teknik karşılık</th>"
            "<th scope='col'>Düz açıklama</th><th scope='col'>Kanıt koşulu</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></div>"
        )
        return render("Su sözlüğü", body)

    @router.get("/egitim", response_class=HTMLResponse, name="reader_lesson")
    def reader_lesson() -> HTMLResponse:
        """Show the ordered lesson and its deterministic export."""
        lesson = sample_lesson()
        items = "".join(f"<li>{escape(item_id)}</li>" for item_id in lesson.item_ids)
        return render(
            "Ders modülü",
            "<h1>Ders modülü</h1>"
            f"<p><strong>Amaç:</strong> {escape(lesson.learning_objective)}</p>"
            f"<ol>{items}</ol>"
            "<details><summary>Ders çıktısı (JSON)</summary>"
            f"<pre>{escape(export_lesson(lesson))}</pre></details>",
        )

    @router.get("/yontem", response_class=HTMLResponse, name="reader_method")
    def reader_method() -> HTMLResponse:
        """Explain evidence gates and the snapshot behind the panel."""
        return render(
            "Yöntem",
            "<h1>Yöntem</h1>"
            "<p>Kanıt zinciri: makale kimliği + sayfa + alıntı + çıkarım yöntemi. "
            "Dördünden biri eksikse ölçüm kuyruğa döner, sisteme girmez.</p>"
            "<ul>"
            "<li>Gözlem, düzenleyici sınır, projeksiyon ve simülasyon ayrı veri dilidir.</li>"
            "<li>Çelişen kaynaklar ortalanmaz; ayrı satır olarak gösterilir.</li>"
            "<li>Birim dönüşümü tek tabloda yapılır; ham birim ayrı saklanır.</li>"
            "</ul>"
            f"<p>Anlık görüntü: <code>{escape(snapshot_hash())}</code></p>",
        )

    @router.get("/lisanslar", response_class=HTMLResponse, name="reader_licenses")
    def reader_licenses() -> HTMLResponse:
        """Show the local third-party license ledger."""
        return render(
            "Lisanslar",
            "<h1>Lisanslar</h1>"
            "<p>Tüm tarayıcı varlıkları yereldir; CDN veya harici font kullanılmaz.</p>"
            f"<pre>{escape(_license_ledgers())}</pre>",
        )

    @router.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
    def robots() -> PlainTextResponse:
        """Exclude search pages and PDFs from crawling."""
        return PlainTextResponse(
            "User-agent: *\nDisallow: /tr/search\nDisallow: /api/\nDisallow: /pdf/\n"
        )

    @router.get("/sitemap.xml", response_class=Response, include_in_schema=False)
    def sitemap() -> Response:
        """List canonical reader routes for crawlers."""
        routes = (
            "/",
            "/sular",
            "/harita",
            "/kartlar",
            "/sozluk",
            "/egitim",
            "/yontem",
            "/lisanslar",
        )
        body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{escape(route)}</loc></url>" for route in routes)
            + "</urlset>"
        )
        return Response(body, media_type="application/xml")

    @router.get("/api/v1/trends", response_class=JSONResponse)
    def trends(
        body_id: int = Query(..., ge=1),
        property_key: str = Query(..., alias="property"),
        unit: str = "",
    ) -> dict:
        """Compute Mann-Kendall trend, Sen slope and breakpoints per year.

        Conflicting values in one year are reported and excluded from the test;
        no average is substituted.
        """
        with session_factory() as conn:
            predicate, params = observation_filter("m")
            sql = (
                "SELECT time_start, value_si, unit_si, quote_span, paper_id, page_no"
                " FROM measurements m WHERE m.water_body_id = ? AND m.property_key = ?"
                f" AND {predicate}"
            )
            values: list[Any] = [body_id, property_key, *params]
            if unit:
                sql += " AND m.unit_si = ?"
                values.append(unit)
            rows = conn.execute(sql + " LIMIT ?", (*values, _MAX_TREND_ROWS)).fetchall()
        by_year: dict[int, set[float]] = {}
        for row in rows:
            year_text = str(row["time_start"] or "")
            value = row["value_si"] if row["value_si"] is not None else row["value"]
            if len(year_text) < 4 or not year_text[:4].isdigit() or value is None:
                continue
            by_year.setdefault(int(year_text[:4]), set()).add(float(value))
        conflict_years = sorted(year for year, vals in by_year.items() if len(vals) > 1)
        clean = sorted((year, next(iter(vals))) for year, vals in by_year.items() if len(vals) == 1)
        if len(clean) < 3:
            return {
                "data_snapshot_hash": snapshot_hash(),
                "sufficient": False,
                "reason": "üçten az çelişkisiz yıl; eğilim hesaplanmadı",
                "n_years": len(clean),
                "conflict_years": conflict_years,
                "trend": "insufficient",
            }
        result = mann_kendall(clean)
        slopes = sorted(
            (clean[j][1] - clean[i][1]) / (clean[j][0] - clean[i][0])
            for i in range(len(clean))
            for j in range(i + 1, len(clean))
            if clean[j][0] != clean[i][0]
        )
        low = slopes[int(0.025 * (len(slopes) - 1))] if slopes else 0.0
        high = slopes[int(0.975 * (len(slopes) - 1))] if slopes else 0.0
        return {
            "data_snapshot_hash": snapshot_hash(),
            "sufficient": True,
            "n_years": len(clean),
            "conflict_years": conflict_years,
            "trend": result["trend"],
            "p_value": round(result["p_value"], 6),
            "tau": round(result["tau"], 6),
            "sens_slope_per_year": round(result["sens_slope"], 6),
            "slope_ci95": [round(low, 6), round(high, 6)],
            "breakpoints": breakpoints(clean),
            "interpretation": (
                "Keşif amaçlı zaman serisi özetidir; kısa seride p değeri güvenilmezdir."
            ),
        }

    @router.get("/sw.js", include_in_schema=False)
    def service_worker() -> Response:
        """Serve a deterministic shell-only service worker."""
        script = generate_service_worker(
            (
                "/",
                "/sular",
                "/harita",
                "/kartlar",
                "/sozluk",
                "/senaryolar",
                "/sw.js",
                "/offline/idb.js",
            ),
            (
                "/assets/panel.css",
                "/assets/fonts/SourceSans3VF-Upright.ttf.woff2",
                "/assets/vendor/htmx.min.js",
                "/assets/vendor/leaflet.js",
                "/assets/vendor/leaflet.css",
                "/assets/vendor/echarts.min.js",
            ),
            cache_name="hydroindex-shell-v2",
        )
        return Response(
            script,
            media_type="application/javascript; charset=utf-8",
            headers={
                "Cache-Control": "no-cache",
                "Service-Worker-Allowed": "/",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/offline/idb.js", include_in_schema=False)
    def offline_idb() -> Response:
        """Serve the deterministic IndexedDB helper."""
        return Response(
            generate_idb_script(),
            media_type="application/javascript; charset=utf-8",
            headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"},
        )

    @router.get("/api/v1/geometries", response_class=JSONResponse)
    def geometries(
        bbox: str | None = Query(default=None, description="west,south,east,north"),
    ) -> dict:
        """Return licensed geometry features from a read-only geometry DB.

        The centre-point markers stay separate: a geometry is not a measurement
        location. Missing DB or rows yields an explicit empty feature set.
        """
        database = os.environ.get("HYDROINDEX_GEOMETRY_DB")
        if not database:
            default = Path(__file__).resolve().parents[4] / "data/geometry.sqlite"
            database = str(default) if default.is_file() else ""
        rows: list[sqlite3.Row] = []
        if database and Path(database).is_file():
            bounds = _parse_bounds(bbox) if bbox else None
            sql = (
                "SELECT water_body_id, source_id, license_id, attribution, source_sha256,"
                " geometry_type, geometry_wkt, match_method, confidence, review_status"
                " FROM geometry_metadata WHERE review_status != 'rejected'"
            )
            params: list[float] = []
            if bounds is not None:
                west, south, east, north = bounds
                sql += (
                    " AND bbox_east >= ? AND bbox_west <= ? AND bbox_north >= ? AND bbox_south <= ?"
                )
                params.extend([west, east, south, north])
            sql += " ORDER BY water_body_id, source_id LIMIT 2000"
            try:
                connection = sqlite3.connect(f"file:{Path(database).resolve()}?mode=ro", uri=True)
                connection.row_factory = sqlite3.Row
                try:
                    rows = list(connection.execute(sql, params))
                finally:
                    connection.close()
            except sqlite3.Error:
                rows = []
        features = []
        for row in rows:
            geometry = _wkt_to_geojson(row["geometry_type"], row["geometry_wkt"])
            if geometry is None:
                continue
            features.append(
                {
                    "type": "Feature",
                    "geometry": geometry,
                    "properties": {
                        "water_body_id": row["water_body_id"],
                        "source_id": row["source_id"],
                        "license_id": row["license_id"],
                        "attribution": row["attribution"],
                        "source_sha256": row["source_sha256"],
                        "match_method": row["match_method"],
                        "confidence": row["confidence"],
                        "review_status": row["review_status"],
                    },
                }
            )
        return {
            "type": "FeatureCollection",
            "data_snapshot_hash": snapshot_hash(),
            "center_points_are_measurements": False,
            "features": features,
            "truncated": len(rows) == 2000,
        }

    @router.get("/api/v1/ocr-queue", response_class=JSONResponse)
    def ocr_queue() -> dict:
        """List OCR-backed measurements for operator review, read-only."""
        with session_factory() as conn:
            rows = conn.execute(
                "SELECT m.id, m.paper_id, m.page_no, m.quote_span, m.extraction_method,"
                " a.title AS article_title FROM measurements m"
                " JOIN articles a ON a.id = m.paper_id"
                " WHERE lower(COALESCE(m.extraction_method, '')) LIKE '%ocr%'"
                " ORDER BY m.paper_id, m.page_no LIMIT ?",
                (_MAX_OCR_ROWS,),
            ).fetchall()
        return {
            "data_snapshot_hash": snapshot_hash(),
            "count": len(rows),
            "truncated": len(rows) == _MAX_OCR_ROWS,
            "automatic_ocr": False,
            "rows": [dict(row) for row in rows],
        }

    @router.get("/ekoloji/{body_id}", response_class=HTMLResponse, name="ecology_section")
    def ecology_section(body_id: int) -> HTMLResponse:
        """Show a read-only ecology cross-section or an explicit data-gap state."""
        database = os.environ.get("HYDROINDEX_ECOLOGY_DB")
        counts: dict[str, int] = {}
        if database and Path(database).is_file():
            uri = f"file:{Path(database).resolve()}?mode=ro"
            try:
                connection = sqlite3.connect(uri, uri=True)
                try:
                    tables = {
                        row[0]
                        for row in connection.execute(
                            "SELECT name FROM sqlite_master WHERE type = 'table'"
                        )
                    }
                    for table in (
                        "occurrence_evidence",
                        "abundance_evidence",
                        "threat_assessments",
                        "value_observations",
                        "pressure_records",
                    ):
                        if table in tables:
                            counts[table] = connection.execute(
                                f"SELECT COUNT(*) FROM {table} WHERE water_body_id = ?",
                                (str(body_id),),
                            ).fetchone()[0]
                finally:
                    connection.close()
            except sqlite3.Error:
                counts = {}
        listed = "".join(
            f"<li>{escape(key)}: {value} kanıt satırı</li>" for key, value in sorted(counts.items())
        )
        gap = (
            "<p><strong>Ekoloji veri tabanı bağlı değil veya ilgili varlık için kanıt yok.</strong> "
            "Bu sayfa eksik veriyi ölçüm olarak göstermez; güncel ölçümler için "
            f'<a href="/sular/{body_id}">su varlığı sayfasına</a> bakın.</p>'
        )
        return render(
            "Ekoloji kesiti",
            "<h1>Ekoloji kesiti</h1>"
            + (f"<ul>{listed}</ul>" if listed else gap)
            + "<p>Takson anması bulunması, türün o varlıkta yaşadığını kanıtlamaz; "
            "occurrence, abundance ve value kanıtları ayrı tutulur.</p>",
        )

    return router


def _parse_bounds(value: str) -> tuple[float, float, float, float] | None:
    """Parse a bounded west,south,east,north query value."""
    try:
        parts = tuple(float(part) for part in value.split(","))
    except ValueError:
        return None
    if len(parts) != 4:
        return None
    west, south, east, north = parts
    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
        return None
    return west, south, east, north


def _wkt_to_geojson(kind: str, wkt: str) -> dict | None:
    """Convert narrow 2D WKT to GeoJSON without a geometry dependency."""
    match = re.search(r"\((.*)\)", wkt, re.DOTALL)
    if not match:
        return None
    numbers = [float(item) for item in re.findall(r"[-+]?\d+(?:\.\d+)?", match.group(1))]
    if len(numbers) % 2:
        return None
    points = [[numbers[i], numbers[i + 1]] for i in range(0, len(numbers), 2)]
    if kind == "Point":
        return {"type": "Point", "coordinates": points[0]} if points else None
    if kind == "LineString":
        return {"type": "LineString", "coordinates": points}
    if kind == "Polygon":
        return {"type": "Polygon", "coordinates": [points]}
    return None


__all__ = ["build_reader_router"]
