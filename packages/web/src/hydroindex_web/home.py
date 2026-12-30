"""Scientific discovery index for the HydroIndex evidence atlas."""

from __future__ import annotations

import os
from collections.abc import Callable
from html import escape
from pathlib import Path

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

_MAX_FEATURED = 12
_TYPE_ICONS = {
    "lake": "icon-fish",
    "river": "icon-macrophyte",
    "reservoir": "icon-buoy",
    "wetland": "icon-bird",
    "sea": "icon-algae",
}


def _table_count(conn, table: str) -> int:
    """Count rows only when a legacy database actually has the table."""
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    if not exists:
        return 0
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _geometry_count() -> int:
    """Count licensed geometry rows without making geometry mandatory."""
    configured = os.environ.get("HYDROINDEX_GEOMETRY_DB")
    path = (
        Path(configured)
        if configured
        else Path(__file__).resolve().parents[4] / "data/geometry.sqlite"
    )
    if not path.is_file():
        return 0
    import sqlite3

    try:
        connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
        try:
            return int(connection.execute("SELECT COUNT(*) FROM geometry_metadata").fetchone()[0])
        finally:
            connection.close()
    except sqlite3.Error:
        return 0


def build_home_router(
    session_factory: Callable,
    observation_filter: Callable[[str], tuple[str, list]],
    snapshot_hash: Callable[[], str],
    render: Callable[[str, str], HTMLResponse],
) -> APIRouter:
    """Create the scientific homepage router."""
    router = APIRouter()

    @router.get("/", response_class=HTMLResponse, name="atlas_home")
    def atlas_home(
        q: str = Query(default="", description="Su varlığı adı"),
        water_type: str = Query(default="", description="Su türü"),
    ) -> HTMLResponse:
        """Render the evidence atlas index, not a marketing dashboard."""
        with session_factory() as conn:
            predicate, params = observation_filter("m")
            observations = conn.execute(
                f"SELECT COUNT(*) FROM measurements m WHERE {predicate}", params
            ).fetchone()[0]
            counts = {
                "Su varlığı": conn.execute("SELECT COUNT(*) FROM water_bodies").fetchone()[0],
                "Makale": conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0],
                "Kanıtlı gözlem": observations,
                "Düzenleyici sınır": conn.execute(
                    "SELECT COUNT(*) FROM measurements WHERE measurement_kind = 'regulatory_limit'"
                ).fetchone()[0],
                "Tür bağı": _table_count(conn, "paper_species"),
            }
            featured = conn.execute(
                "SELECT w.id, w.name_tr, w.type, w.basin, COUNT(m.id) AS observations,"
                " COUNT(DISTINCT m.paper_id) AS papers FROM water_bodies w"
                " JOIN measurements m ON m.water_body_id = w.id"
                f" WHERE {predicate}"
                " GROUP BY w.id ORDER BY observations DESC, w.name_tr LIMIT ?",
                (*params, _MAX_FEATURED),
            ).fetchall()
        geometry_count = _geometry_count()
        metric_items = "".join(
            f"<div><dt>{escape(label)}</dt><dd>{value:,}</dd></div>".replace(",", ".")
            for label, value in counts.items()
        )
        featured_items = "".join(
            "<li>"
            '<div class="featured-head">'
            '<svg class="atlas-icon" aria-hidden="true">'
            f'<use href="/assets/habitat/habitat-atlas.svg#{_TYPE_ICONS.get(row["type"] or "", "icon-buoy")}"/>'
            "</svg>"
            f'<a href="/sular/{row["id"]}"><strong>{escape(row["name_tr"])}</strong></a>'
            "</div>"
            f"<span>{escape(row['type'] or '')} · {escape(row['basin'] or 'havza yok')}"
            f" · {row['observations']} gözlem · {row['papers']} makale</span>"
            "</li>"
            for row in featured
        )
        body = (
            '<section class="atlas-hero atlas-hero--split" aria-labelledby="atlas-title">'
            '<p class="atlas-kicker">KANITLI SU ATLASI</p>'
            '<h2 id="atlas-title">Türkiye suları için kaynağa dönen araştırma atlası</h2>'
            "<p>Her ölçüm; makale, sayfa, birebir alıntı ve çıkarım yöntemiyle birlikte gelir. "
            "Çelişen değerler ortalanmaz; ayrı satır olarak görünür.</p>"
            '<figure class="atlas-hero-plate"><img src="/assets/habitat/plates/hero-basin-overview.webp" alt="Havza genel görünümü — şematik atlas görseli" loading="lazy" fetchpriority="low"><figcaption>Havza genel görünümü · şematik kesit plate</figcaption></figure>'
            "</section>"
            '<section aria-labelledby="kapsam-baslik">'
            '<h3 id="kapsam-baslik">Kapsam</h3>'
            f'<dl class="metric-grid">{metric_items}</dl>'
            f'<p class="atlas-note">Anlık görüntü: <code>{escape(snapshot_hash())}</code>'
            f" · Geometri kaydı: {geometry_count}</p>"
            "</section>"
            '<section aria-labelledby="ara-baslik">'
            '<h3 id="ara-baslik">Su varlığı ara</h3>'
            '<form action="/sular" method="get" class="atlas-search">'
            f'<label for="q">Ad</label><input id="q" name="q" value="{escape(q, quote=True)}"'
            " placeholder='ör. Van, Eğirdir'>"
            '<label for="water_type">Tür</label>'
            '<select id="water_type" name="water_type">'
            '<option value="">Tümü</option>'
            '<option value="lake">Göl</option><option value="river">Akarsu</option>'
            '<option value="reservoir">Rezervuar</option><option value="wetland">Sulak alan</option>'
            '<option value="sea">Deniz</option></select>'
            "<button type='submit'>Ara</button></form>"
            "</section>"
            '<section aria-labelledby="one-cikan-baslik">'
            '<h3 id="one-cikan-baslik">Öne çıkan su varlıkları</h3>'
            '<p class="atlas-note">Kanıtlı gözlem sayısına göre; bağlantı göl kesitini açar.</p>'
            f'<ol class="featured-list">{featured_items}</ol>'
            "</section>"
            '<section aria-labelledby="arac-baslik">'
            '<h3 id="arac-baslik">Araştırma araçları</h3>'
            '<div class="tool-grid">'
            '<a href="/harita"><strong>2B harita</strong><span>5.107 varlık, canvas işaretçiler</span></a>'
            '<a href="/api/v1/water-bodies"><strong>Atlas API</strong><span>bbox, tür, arama, cursor</span></a>'
            '<a href="/api/v1/exports/observations"><strong>Kanıt dışa aktarımı</strong><span>CSV, NDJSON, Parquet</span></a>'
            '<a href="/api/v1/compare"><strong>Varlık karşılaştırma</strong><span>aynı özellik ve birim</span></a>'
            '<a href="/senaryolar"><strong>Keşif senaryoları</strong><span>kalibre edilmemiş, açık varsayımlı</span></a>'
            '<a href="/yontem"><strong>Yöntem</strong><span>kanıt zinciri ve kalite kapıları</span></a>'
            "</div></section>"
            '<section aria-labelledby="kaynak-baslik">'
            '<h3 id="kaynak-baslik">Veri ve lisans</h3>'
            "<p>Ölçümler DergiPark makalelerinden çıkarılır; her satır kaynak sayfasına "
            "ve alıntıya bağlanır. OSM geometrileri © OpenStreetMap contributors, ODbL 1.0; "
            "geometri yalnızca kaynaklı ve merkez doğrulamalıysa gösterilir.</p>"
            '<p><a href="/lisanslar">Varlık lisans defteri</a> · '
            '<a href="/sozluk">Sözlük</a></p>'
            "</section>"
        )
        return render("Kanıtlı su atlası", body)

    return router


__all__ = ["build_home_router"]
