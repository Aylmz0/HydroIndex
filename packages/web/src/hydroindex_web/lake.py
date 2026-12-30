"""Scientific water-body page: zoomable atlas view plus evidence layers."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from html import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from hydroindex_normalize.quality import PROPERTY_UNITS
from pyarrow import parquet as pq

from hydroindex_web.deps import DETAIL_MEASURE_LIMIT, MAP_ASSET_VERSION, _gold_dir

_MAX_GOLD_ROWS = 500
_GOLD_NOTE = "Anlık görüntü Parquet artifact'ından okundu; yalnız kanıtlı gözlemler."


def _has_table(conn, table: str) -> bool:
    """Return whether a legacy database has the named table."""
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone()
        is not None
    )


def _distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Return haversine distance between two latitude/longitude points."""
    lat1, lon1 = map(math.radians, first)
    lat2, lon2 = map(math.radians, second)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _gold_summary(body_id: int) -> tuple[list[dict], str]:
    """Return bounded, unit-gated aggregate facets from the distilled Parquet."""
    path = _gold_dir() / "measurements-aggregate.parquet"
    if not path.is_file():
        return [], "Damıtılmış toplulaştırma artifact'ı bulunamadı."
    try:
        table = pq.read_table(
            path,
            filters=[("water_body_id", "=", body_id)],
            columns=[
                "property_key",
                "unit_si",
                "measurement_kind",
                "year",
                "n_measurements",
                "n_papers",
                "n_values",
                "min_value_si",
                "max_value_si",
            ],
        )
    except OSError, ValueError:
        return [], "Damıtılmış toplulaştırma okunamadı; yalnızca DB görünümü kullanılıyor."
    rows: dict[tuple[str, str], dict] = {}
    for row in table.slice(0, _MAX_GOLD_ROWS).to_pylist():
        if row["measurement_kind"] != "observation":
            continue
        unit = row["unit_si"] or ""
        allowed = PROPERTY_UNITS.get(row["property_key"])
        if allowed is not None and unit not in allowed:
            continue
        key = (row["property_key"], unit)
        facet = rows.setdefault(
            key,
            {
                "property": row["property_key"],
                "unit": unit,
                "measurements": 0,
                "papers": set(),
                "values": 0,
                "years": set(),
            },
        )
        facet["measurements"] += int(row["n_measurements"] or 0)
        facet["values"] += int(row["n_values"] or 0)
        if row["year"] is not None:
            facet["years"].add(int(row["year"]))
    result = []
    for facet in sorted(rows.values(), key=lambda item: (-item["measurements"], item["property"])):
        result.append(
            {
                **facet,
                "papers": len(facet["papers"]),
                "years": len(facet["years"]),
            }
        )
    return result[:20], ""


def _facet_rows(facets: list[dict]) -> str:
    """Render the distilled-summary table with honest multi-value labels."""
    if not facets:
        return "<p>Damıtılmış özet için bu varlıkta kanıtlı ölçüm yok.</p>"
    rows = []
    for facet in facets:
        multi = facet["values"] > 1
        status = "çok değerli — ayrı satırlar" if multi else "tek değer"
        rows.append(
            "<tr>"
            f'<th scope="row">{escape(facet["property"])}</th>'
            f"<td>{escape(facet['unit'] or 'birimsiz')}</td>"
            f"<td>{facet['measurements']}</td>"
            f"<td>{facet['papers']}</td>"
            f"<td>{facet['years']}</td>"
            f"<td>{status}</td>"
            "</tr>"
        )
    return (
        '<div class="table-region" role="region" aria-label="Damıtılmış özet tablosu" tabindex="0">'
        "<table><caption>Damıtılmış özet — özellik ve birim başına</caption><thead><tr>"
        '<th scope="col">Özellik</th><th scope="col">SI birim</th><th scope="col">Ölçüm</th>'
        '<th scope="col">Makale</th><th scope="col">Yıl</th>'
        '<th scope="col">Durum</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>"
    )


def build_lake_router(
    session_factory: Callable,
    observation_filter: Callable[[str], tuple[str, list]],
    snapshot_hash: Callable[[], str],
    render: Callable[[str, str], HTMLResponse],
) -> APIRouter:
    """Create the scientific water-body page router."""
    router = APIRouter()

    @router.get("/sular/{body_id}", response_class=HTMLResponse, name="lake_section")
    def lake_section(body_id: int) -> HTMLResponse:
        """Render the evidence-first, zoomable water-body section.

        Args:
            body_id: Water-body row ID.

        Returns:
            Atlas page with map, distilled summary and evidence tables.

        Raises:
            HTTPException: 404 when the water body is unknown.
        """
        with session_factory() as conn:
            body = conn.execute("SELECT * FROM water_bodies WHERE id = ?", (body_id,)).fetchone()
            if body is None:
                raise HTTPException(status_code=404, detail="Su varlığı yok")
            predicate, params = observation_filter("m")
            measures = conn.execute(
                "SELECT m.id, m.property_key, m.value, m.unit_raw, m.value_si, m.unit_si,"
                " m.time_start, m.page_no, m.quote_span, m.extraction_method, m.confidence,"
                " m.paper_id, a.title, j.short_name FROM measurements m"
                " JOIN articles a ON a.id = m.paper_id"
                " JOIN journals j ON j.id = a.journal_id"
                f" WHERE m.water_body_id = ? AND {predicate}"
                " ORDER BY m.property_key, m.time_start, m.id LIMIT ?",
                (body_id, *params, DETAIL_MEASURE_LIMIT),
            ).fetchall()
            limits = conn.execute(
                "SELECT property_key, value, unit_raw, standard_body, page_no, quote_span, paper_id"
                " FROM measurements WHERE water_body_id = ?"
                " AND measurement_kind = 'regulatory_limit' AND page_no > 0"
                " ORDER BY standard_body, property_key LIMIT ?",
                (body_id, DETAIL_MEASURE_LIMIT),
            ).fetchall()
            metadata_total = conn.execute(
                "SELECT COUNT(*) FROM (SELECT DISTINCT l.paper_id FROM paper_water_body l"
                " WHERE l.water_body_id = ? AND l.page_no IS NULL AND NOT EXISTS ("
                " SELECT 1 FROM measurements m WHERE m.paper_id = l.paper_id"
                f" AND m.water_body_id = ? AND {predicate}))",
                (body_id, body_id, *params),
            ).fetchone()[0]
            nearby_rows = []
            if body["lat"] is not None and body["lon"] is not None:
                nearby_rows = conn.execute(
                    "SELECT id, name_tr, type, lat, lon FROM water_bodies"
                    " WHERE id != ? AND lat IS NOT NULL AND lon IS NOT NULL"
                    " AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?"
                    " ORDER BY id LIMIT 100",
                    (body_id, body["lat"] - 1, body["lat"] + 1, body["lon"] - 1, body["lon"] + 1),
                ).fetchall()
            species_rows = []
            if _has_table(conn, "paper_species") and _has_table(conn, "species"):
                species_rows = conn.execute(
                    "SELECT DISTINCT s.scientific_name, ps.paper_id, a.title FROM paper_water_body l"
                    " JOIN paper_species ps ON ps.paper_id = l.paper_id"
                    " JOIN species s ON s.id = ps.species_id"
                    " JOIN articles a ON a.id = ps.paper_id"
                    " WHERE l.water_body_id = ? AND s.rank = 'species'"
                    " ORDER BY s.scientific_name, ps.paper_id LIMIT 60",
                    (body_id,),
                ).fetchall()

        facets, facet_note = _gold_summary(body_id)
        paper_counts: dict[tuple[str, str], set[int]] = {}
        for row in measures:
            paper_counts.setdefault((row["property_key"], row["unit_si"] or ""), set()).add(
                int(row["paper_id"])
            )
        for facet in facets:
            facet["papers"] = len(paper_counts.get((facet["property"], facet["unit"]), set()))
        snapshot = snapshot_hash()
        columns = set(body.keys())
        lat = body["lat"] if "lat" in columns else None
        lon = body["lon"] if "lon" in columns else None
        center = [float(lat), float(lon)] if lat is not None and lon is not None else [39.0, 35.0]
        coord_label = (
            f"{float(lat):.4f}° K, {float(lon):.4f}° D"
            if lat is not None and lon is not None
            else "—"
        )
        nearby = sorted(
            (
                (
                    _distance_km(
                        (float(lat), float(lon)),
                        (float(row["lat"]), float(row["lon"])),
                    ),
                    row,
                )
                for row in nearby_rows
            ),
            key=lambda item: item[0],
        )[:8]
        nearby_items = "".join(
            f'<li><a href="/sular/{row["id"]}">{escape(row["name_tr"])}</a>'
            f" · {escape(row['type'] or '')} · {distance:.1f} km</li>"
            for distance, row in nearby
        )
        species_groups: dict[str, list[tuple[int, str]]] = {}
        for row in species_rows:
            species_groups.setdefault(row["scientific_name"], []).append(
                (int(row["paper_id"]), row["title"])
            )
        species_items = "".join(
            "<li><em>"
            + escape(name)
            + "</em> — "
            + ", ".join(
                f'<a href="/makaleler/{paper_id}">{escape(title)}</a>'
                for paper_id, title in papers_for_name[:3]
            )
            + "</li>"
            for name, papers_for_name in sorted(species_groups.items())
        )
        measure_rows = "".join(
            "<tr>"
            f'<th scope="row">{escape(m["property_key"])}</th>'
            f'<td><a href="/makaleler/{m["paper_id"]}#olcum-{m["id"]}">{m["value"]}'
            f" {escape(m['unit_raw'] or '')}</a></td>"
            f"<td>{m['value_si']} {escape(m['unit_si'] or '')}</td>"
            f"<td>{escape(str(m['time_start'] or 'tarihsiz'))}</td>"
            f"<td>s.{m['page_no']} · <q>{escape(m['quote_span'] or '')}</q></td>"
            f"<td>{escape(m['extraction_method'] or '-')}</td>"
            f"<td>{escape(m['title'])}</td>"
            "</tr>"
            for m in measures
        )
        by_prop: dict[str, set[float]] = {}
        series: dict[tuple[str, str], list[list]] = {}
        for m in measures:
            if m["value_si"] is not None:
                by_prop.setdefault(m["property_key"], set()).add(round(float(m["value_si"]), 6))
            if m["time_start"] and m["value_si"] is not None:
                key = (m["property_key"], m["unit_si"] or "")
                series.setdefault(key, []).append([m["time_start"], float(m["value_si"])])
        conflict_count = sum(1 for values in by_prop.values() if len(values) > 1)
        group_items = "".join(
            "<li>"
            f"{escape(prop)}: {len(values)} farklı değer"
            + (
                ' <span class="conflict-badge">çelişki — ortalanmaz</span>'
                if len(values) > 1
                else " · uyumlu"
            )
            + "</li>"
            for prop, values in sorted(by_prop.items())
        )
        chart_panels: list[str] = []
        chart_data: list[dict] = []
        for index, ((property_key, unit), points) in enumerate(sorted(series.items())):
            chart_id = f"lake-chart-{index}"
            label = f"{property_key} ({unit or 'birimsiz'})"
            description = (
                f"{label} için {len(points)} ham gözlem; noktalar yıllara göre sıralanır. "
                "Çelişen yıllar ortalanmaz, tabloda ayrı satır olarak durur."
            )
            chart_panels.append(
                '<figure class="measure-chart" role="group">'
                f"<figcaption>{escape(label)} — ham gözlemler</figcaption>"
                f"<p>{escape(description)}</p>"
                f'<div id="{chart_id}" role="img" aria-label="{escape(description, quote=True)}"'
                " style='height:260px'></div></figure>"
            )
            chart_data.append(
                {
                    "id": chart_id,
                    "name": label,
                    "type": "scatter",
                    "points": sorted(points),
                }
            )
        charts = (
            (
                "<script src='/assets/vendor/echarts.min.js' defer></script>"
                + "".join(chart_panels)
                + "<div id='lake-chart-data' data-charts='"
                + escape(json.dumps(chart_data, ensure_ascii=False), quote=True)
                + "' hidden></div>"
                + "<script src='/assets/lake-charts.js' defer></script>"
            )
            if chart_panels
            else "<p>Bu varlık için zamanlı ölçüm yok; grafik üretilmedi.</p>"
        )
        limit_items = "".join(
            "<li>"
            f'<a href="/makaleler/{m["paper_id"]}">{escape(m["standard_body"] or "Kurum")}</a>: '
            f"{escape(m['property_key'] or '')} {m['value']} {escape(m['unit_raw'] or '')}"
            f" · s.{m['page_no']} · <q>{escape(m['quote_span'] or '')}</q></li>"
            for m in limits
        )
        evidence_papers: dict[int, dict] = {}
        for m in measures:
            entry = evidence_papers.setdefault(
                int(m["paper_id"]), {"title": m["title"], "count": 0}
            )
            entry["count"] += 1
        evidence_paper_items = "".join(
            f'<li><a href="/makaleler/{paper_id}">{escape(entry["title"])}</a>'
            f" · {entry['count']} kanıtlı ölçüm</li>"
            for paper_id, entry in sorted(
                evidence_papers.items(), key=lambda item: (-item[1]["count"], item[0])
            )[:10]
        )
        empty_source_item = (
            '<li class="lake-note">Bu su varlığı için kanıtlı ölçüm makalesi yok.</li>'
        )
        source_panel_items = "".join(
            '<li class="hab-source-item">'
            f'<a href="/makaleler/{paper_id}">{escape(entry["title"])}</a>'
            f'<span class="hab-source-meta">{entry["count"]} kanıtlı ölçüm</span>'
            "</li>"
            for paper_id, entry in sorted(
                evidence_papers.items(), key=lambda item: (-item[1]["count"], item[0])
            )[:8]
        )
        metadata_note = (
            "Bu bağlar başlık/anahtar kelime/özet eşleşmesidir; ölçüm kanıtı değildir. "
            "Yanlış eşleşmeleri kullanıcıya makale olarak sunmamak için örnek liste "
            "gösterilmiyor; ayrı bağ denetimi gerekir."
        )
        safe_name = escape(body["name_tr"], quote=True)
        safe_type = escape(body["type"] or "lake", quote=True)
        habitat_section = (
            '<link rel="stylesheet" href="/assets/habitat/habitat.css?v=4">'
            f'<section id="habitat-sahnesi" class="hab-prod-section"'
            f' data-body-id="{body_id}" data-body-name="{safe_name}"'
            f' data-water-type="{safe_type}" aria-labelledby="habitat-baslik">'
            '<div id="habitat-prod-root"'
            f' data-body-id="{body_id}" data-body-name="{safe_name}"'
            f' data-water-type="{safe_type}">'
            '<div class="hab-header-row">'
            '<div class="hab-header-copy">'
            '<h3 id="habitat-baslik">Yaşayan habitat sahnesi</h3>'
            '<p class="hab-notice">'
            '<span class="hab-badge hab-badge-schematic">'
            "Şematik kesit — derinlik ve uzaklık ölçekli değildir</span>"
            "</p></div>"
            '<div class="hab-header-actions" role="toolbar" aria-label="Sahne görünüm ve kamera araçları">'
            '<button type="button" class="hab-btn" id="hab-btn-list"'
            ' aria-expanded="false" aria-controls="hab-list-view">Liste görünümü</button>'
            '<button type="button" class="hab-btn" id="hab-btn-pause"'
            ' aria-pressed="false">Duraklat</button>'
            '<button type="button" class="hab-btn" id="hab-btn-center">Sahneyi ortala</button>'
            '<div class="hab-zoom-group" role="group" aria-label="Yakınlaştırma">'
            '<button type="button" class="hab-btn hab-btn-icon" id="hab-btn-zoom-in"'
            ' aria-label="Yakınlaştır">+</button>'
            '<button type="button" class="hab-btn hab-btn-icon" id="hab-btn-zoom-out"'
            ' aria-label="Uzaklaştır">−</button>'
            "</div></div></div>"
            '<div id="hab-stage-layout" class="hab-stage-layout">'
            '<aside id="hab-left-panel" class="hab-side-panel hab-left-panel"'
            ' aria-labelledby="hab-layers-heading">'
            '<h4 id="hab-atlas-heading" class="hab-panel-title">2.5B Atlas Katmanları</h4>'
            '<div class="hab-chip-row" role="group" aria-label="2.5B atlas katmanı seçimi">'
            '<button type="button" class="hab-chip hab-atlas-chip" data-atlas-layer="L1"'
            ' aria-pressed="true">L1 · Su kolonu</button>'
            '<button type="button" class="hab-chip hab-atlas-chip" data-atlas-layer="L2"'
            ' aria-pressed="false">L2 · Kıyı kuşağı</button>'
            '<button type="button" class="hab-chip hab-atlas-chip" data-atlas-layer="L3"'
            ' aria-pressed="false">L3 · Havza</button>'
            "</div>"
            '<figure class="hab-atlas-plate">'
            '<img id="hab-atlas-plate-img" loading="lazy" alt="Göl kesiti atlas görseli" '
            'src="/assets/habitat/plates/layer-1-aquatic-depth.webp">'
            '<figcaption id="hab-atlas-plate-note" role="status">'
            "L1 · Yüzey / pelajik / bentik — su kolonu"
            "</figcaption></figure>"
            '<p id="hab-atlas-nodata" class="lake-note" role="status" hidden></p>'
            '<h4 id="hab-layers-heading" class="hab-panel-title">Veri Katmanları</h4>'
            '<div class="hab-toolbar-primary" role="group" aria-label="Katman, dönem ve mevsim seçicileri">'
            '<button type="button" class="hab-btn" id="hab-btn-layer"'
            ' aria-expanded="false" aria-controls="hab-panel-layer">Katmanlar</button>'
            '<button type="button" class="hab-btn" id="hab-btn-period"'
            ' aria-expanded="false" aria-controls="hab-panel-period">Dönem</button>'
            '<button type="button" class="hab-btn" id="hab-btn-season"'
            ' aria-expanded="false" aria-controls="hab-panel-season">Mevsim</button>'
            "</div>"
            '<div class="hab-panels">'
            '<div id="hab-panel-layer" class="hab-subpanel" hidden>'
            '<span class="hab-subpanel-title">Dürüst ölçüm katmanı:</span>'
            '<div class="hab-chip-row" role="group" aria-label="Ölçüm katmanı seçimi">'
            '<button type="button" class="hab-chip" data-layer="none" aria-pressed="true">'
            "Kapalı</button>"
            '<button type="button" class="hab-chip" data-layer="temperature" aria-pressed="false">'
            "Sıcaklık (°C)</button>"
            '<button type="button" class="hab-chip" data-layer="ph" aria-pressed="false">'
            "pH</button>"
            '<button type="button" class="hab-chip" data-layer="conductivity_salinity"'
            ' aria-pressed="false">İletkenlik / Tuzluluk</button>'
            '<button type="button" class="hab-chip" data-layer="dissolved_oxygen"'
            ' aria-pressed="false">Çözünmüş Oksijen</button>'
            "</div></div>"
            '<div id="hab-panel-period" class="hab-subpanel" hidden>'
            '<label class="hab-period-label" for="hab-period-slider">'
            'Dönem (5 yıllık): <strong id="hab-period-readout">Tüm yıllar</strong></label>'
            '<input id="hab-period-slider" type="range" min="0" max="8" step="1" value="0">'
            "</div>"
            '<div id="hab-panel-season" class="hab-subpanel" hidden>'
            '<span class="hab-subpanel-title">Mevsim:</span>'
            '<div class="hab-chip-row" role="group" aria-label="Mevsim seçimi">'
            '<button type="button" class="hab-chip" data-season="neutral" aria-pressed="true">'
            "Nötr</button>"
            '<button type="button" class="hab-chip" data-season="spring" aria-pressed="false">'
            "İlkbahar</button>"
            '<button type="button" class="hab-chip" data-season="summer" aria-pressed="false">'
            "Yaz</button>"
            '<button type="button" class="hab-chip" data-season="autumn" aria-pressed="false">'
            "Sonbahar</button>"
            '<button type="button" class="hab-chip" data-season="winter" aria-pressed="false">'
            "Kış</button>"
            "</div>"
            '<span class="hab-badge hab-badge-season">Görsel mevsim — veri değildir</span>'
            "</div></div>"
            '<div id="hab-layer-status" class="hab-layer-status" role="status"'
            ' aria-live="polite" hidden></div>'
            '<div class="hab-zone-stops" role="group" aria-label="Bölge durakları">'
            '<span class="hab-stops-label">Bölgeye git:</span>'
            '<button type="button" class="hab-stop-btn" data-stop="shore">Kıyı</button>'
            '<button type="button" class="hab-stop-btn" data-stop="surface">Yüzey</button>'
            '<button type="button" class="hab-stop-btn" data-stop="pelagic">Açık su</button>'
            '<button type="button" class="hab-stop-btn" data-stop="benthic">Dip</button>'
            '<button type="button" class="hab-stop-btn" data-stop="unproven">'
            "Bölgesi kanıtlanmamış</button></div></aside>"
            '<div id="hab-viewport" class="hab-viewport" tabindex="0"'
            ' aria-label="2.5B habitat dioraması; fareyle sürükleyin veya ok tuşlarıyla kaydırın">'
            '<canvas id="hab-canvas" aria-hidden="true"></canvas>'
            '<div id="hab-pins" class="hab-pins" role="group"'
            ' aria-label="Etkileşimli sahne varlıkları"></div>'
            '<aside id="hab-unproven" class="hab-unproven-strip"'
            ' aria-labelledby="hab-unproven-title" hidden>'
            '<p id="hab-unproven-title" class="hab-unproven-title">Bölgesi kanıtlanmamış</p>'
            '<div id="hab-unproven-items" class="hab-unproven-items"></div></aside>'
            '<div id="hab-empty-banner" class="hab-empty-banner" hidden>'
            "<p>Bu su varlığı için sahnede gösterilecek kanıtlı varlık yok.</p>"
            '<p><a href="#ozet">Damıtılmış özet ve ölçümlere geç</a></p></div>'
            '<div id="hab-threshold-banner" class="hab-empty-banner hab-threshold-banner" hidden>'
            "</div>"
            '<noscript><div class="hab-empty-banner">'
            "<p>JavaScript kapalı olduğu için statik şematik kesit dioraması gösteriliyor.</p>"
            '<svg viewBox="0 0 600 180" width="100%" role="img"'
            ' aria-label="Beş bölgeli şematik diorama kesiti">'
            '<rect width="600" height="180" fill="#f4f6f4"/>'
            '<polygon points="60,82 300,26 540,82 300,138" fill="#93a873"/>'
            '<polygon points="150,82 300,48 450,82 300,116" fill="#368794"/>'
            '<polygon points="60,82 300,138 300,164 60,108" fill="#826246"/>'
            '<polygon points="300,138 540,82 540,108 300,164" fill="#4c3626"/>'
            "</svg>"
            '<p><a href="#olcumler">Kanıtlı ölçüm tablosuna geç</a></p></div></noscript>'
            "</div>"
            '<div class="hab-right-col">'
            '<aside id="hab-sources-panel" class="hab-side-panel hab-sources-panel"'
            ' aria-labelledby="hab-sources-heading">'
            '<h4 id="hab-sources-heading" class="hab-panel-title">Makale Kaynakları</h4>'
            '<p class="hab-sources-sub">Sahnedeki bir varlığa tıklayarak birebir alıntı ve kanıtları açın.</p>'
            f'<ul class="hab-sources-list">{source_panel_items or empty_source_item}</ul>'
            '<p class="hab-sources-foot"><a href="#kaynaklar">Tüm kaynak listesine git</a></p>'
            "</aside>"
            '<aside id="hab-entity-drawer" class="hab-drawer" role="dialog"'
            ' aria-modal="false" aria-labelledby="hab-drawer-title" hidden>'
            '<div class="hab-drawer-head"><div>'
            '<p id="hab-drawer-eyebrow" class="hab-drawer-eyebrow"></p>'
            '<h3 id="hab-drawer-title"></h3>'
            '<p id="hab-drawer-sci" class="hab-drawer-sci"></p>'
            "</div>"
            '<button type="button" id="hab-drawer-close" class="hab-btn hab-btn-icon"'
            ' aria-label="Paneli kapat">✕</button></div>'
            '<div id="hab-drawer-stamps" class="hab-drawer-stamps"></div>'
            '<div id="hab-drawer-conflicts" class="hab-drawer-conflicts" hidden></div>'
            '<div id="hab-drawer-body" class="hab-drawer-body"></div>'
            '<footer id="hab-drawer-license" class="hab-drawer-license"></footer>'
            "</aside></div></div>"
            '<p class="hab-legend-note">'
            "Konum notu: X/Y konumu görsel yerleşimdir; derinlik ve uzaklık ölçekli değildir. "
            "Tıklanan her varlık kanıt makale ve sayfasına götürür.</p>"
            '<section id="hab-list-view" class="hab-list-section"'
            ' aria-labelledby="hab-list-title" hidden>'
            '<h4 id="hab-list-title">Erişilebilir liste görünümü — bölgelere göre varlıklar</h4>'
            '<p id="hab-overflow-note" class="lake-note" hidden></p>'
            '<div id="hab-list-groups" class="hab-list-groups"></div></section>'
            '</div><script type="module" src="/assets/habitat/habitat_engine.js?v=3"></script></section>'
        )
        habitat_showcase = (
            '<section class="habitat-showcase" aria-labelledby="kesit-baslik">'
            '<h2 id="kesit-baslik">2.5D kesit katmanları ve ekolojik loncalar</h2>'
            "<p>Katman kartını seçin; yukarıdaki sahne seçili katmana geçer. Lonca görselleri şematiktir ve bu su varlığına özgü tür kaydı değildir.</p>"
            '<div class="cutaway-strip" role="group" aria-label="Kesit katmanları">'
            '<button type="button" class="cutaway-card" data-atlas-layer="L1" aria-pressed="true">'
            '<img class="cutaway-card__thumb" src="/assets/habitat/plates/layer-1-aquatic-depth.webp" alt="L1 Su Kolonu" loading="lazy">'
            '<span class="cutaway-card__body"><span class="cutaway-card__tag">L1 · Su kolonu</span>'
            '<span class="cutaway-card__title">Derinlik &amp; Bentik Sediman</span>'
            '<span class="cutaway-card__desc">Epilimniyon, metalimniyon, hipolimniyon ve sediman profili.</span></span></button>'
            '<button type="button" class="cutaway-card" data-atlas-layer="L2" aria-pressed="false">'
            '<img class="cutaway-card__thumb" src="/assets/habitat/plates/layer-2-riparian-reedbed.webp" alt="L2 Kıyı Kuşağı" loading="lazy">'
            '<span class="cutaway-card__body"><span class="cutaway-card__tag">L2 · Kıyı kuşağı</span>'
            '<span class="cutaway-card__title">Sazlık &amp; Kıyı Geçiş Zonu</span>'
            '<span class="cutaway-card__desc">Phragmites kuşakları, üreme alanları ve kıyı ekotonu.</span></span></button>'
            '<button type="button" class="cutaway-card" data-atlas-layer="L3" aria-pressed="false">'
            '<img class="cutaway-card__thumb" src="/assets/habitat/plates/layer-3-terrestrial-basin.webp" alt="L3 Havza" loading="lazy">'
            '<span class="cutaway-card__body"><span class="cutaway-card__tag">L3 · Havza</span>'
            '<span class="cutaway-card__title">Karasal Havza &amp; Baskılar</span>'
            '<span class="cutaway-card__desc">Akarsu beslenmesi, jeomorfoloji ve iklimsel seviye değişimi.</span></span></button>'
            "</div>"
            '<div class="guild-grid">'
            '<article class="guild-card"><img class="guild-card__img" src="/assets/habitat/plates/card-phytoplankton-macrophytes.webp" alt="Fitoplankton ve Makrofitler" loading="lazy"><div class="guild-card__body"><h3 class="guild-card__title">Fitoplankton &amp; Makrofitler</h3><p class="guild-card__desc">Su kolonu birincil üretimi ve kıyı bitki örtüsü.</p></div></article>'
            '<article class="guild-card"><img class="guild-card__img" src="/assets/habitat/plates/card-fish-zooplankton-benthos.webp" alt="Balık, Zooplankton ve Bentoz" loading="lazy"><div class="guild-card__body"><h3 class="guild-card__title">Balık, Zooplankton &amp; Bentoz</h3><p class="guild-card__desc">Pelajik ve bentik fauna toplulukları.</p></div></article>'
            '<article class="guild-card"><img class="guild-card__img" src="/assets/habitat/plates/card-riparian-amphibians-birds.webp" alt="Kıyı Amfibileri ve Kuşlar" loading="lazy"><div class="guild-card__body"><h3 class="guild-card__title">Kıyı Amfibileri &amp; Kuşlar</h3><p class="guild-card__desc">Sazlık ve kıyı kuşağını kullanan türler.</p></div></article>'
            '<article class="guild-card"><img class="guild-card__img" src="/assets/habitat/plates/card-basin-geomorphology-pressures.webp" alt="Havza Jeomorfolojisi ve Baskılar" loading="lazy"><div class="guild-card__body"><h3 class="guild-card__title">Havza Jeomorfolojisi &amp; Baskılar</h3><p class="guild-card__desc">Havza yapısı, su rejimi ve çevresel baskılar.</p></div></article>'
            "</div>"
            f'<details class="citation-drawer"><summary>Kaynakça — DergiPark ({len(evidence_papers)} makale)</summary>'
            f"<ul>{evidence_paper_items}</ul></details>"
            "</section>"
        )
        body_html = (
            '<nav aria-label="Göl kesiti bölümleri"><a href="#habitat-sahnesi">Habitat sahnesi</a> · '
            '<a href="#harita">Harita</a> · '
            '<a href="#ozet">Damıtılmış özet</a> · <a href="#olcumler">Ölçümler</a> · '
            '<a href="#sinirlar">Sınırlar</a> · <a href="#cevre">Çevre</a> · '
            '<a href="#yasam">Yaşam</a> · <a href="#kaynaklar">Kaynaklar</a></nav>'
            '<section class="lake-hero" aria-labelledby="lake-baslik">'
            '<nav class="breadcrumb" aria-label="Sayfa yolu"><a href="/">Atlas</a><span aria-hidden="true">/</span><a href="/sular">Sular</a><span aria-hidden="true">/</span><span aria-current="page">'
            f"{escape(body['name_tr'])}</span></nav>"
            f'<p class="kicker-tracked">{escape(body["basin"] or "havza belirtilmedi")} · {escape(body["type"] or "su varlığı")}</p>'
            f'<h2 id="lake-baslik" class="lake-hero__title">{escape(body["name_tr"])}</h2>'
            f'<p class="lake-hero__meta">{escape(body["type"] or "")} · {escape(body["basin"] or "havza belirtilmedi")} · alan {escape(str(body["area_km2"] or "-"))} km² · varlık kimliği {body_id}</p>'
            '<div class="lake-hero__actions"><a class="btn btn--primary" href="#olcumler">Kanıt tablosunu gör</a><a class="btn btn--secondary" href="#habitat-sahnesi">2.5D kesiti incele</a></div>'
            '<dl class="telemetry-strip">'
            f"<div><dt>Koordinat</dt><dd>{coord_label}</dd></div>"
            f"<div><dt>Kanıtlı ölçüm</dt><dd>{len(measures)}</dd></div>"
            f"<div><dt>Kaynak makale</dt><dd>{len(evidence_papers)}</dd></div>"
            f"<div><dt>Çelişkili özellik</dt><dd>{conflict_count}</dd></div>"
            "</dl></section>"
            + habitat_section
            + habitat_showcase
            + '<figure class="lake-figure" role="group" aria-labelledby="lake-map-title">'
            '<figcaption id="lake-map-title">Coğrafi bağlam ve su varlığı</figcaption>'
            f'<div id="lake-map" tabindex="0" role="application" data-body-id="{body_id}"'
            f" data-center='{escape(json.dumps(center), quote=True)}'"
            ' aria-label="Etkileşimli harita: ok tuşlarıyla kaydırın, artı/eksi ile yakınlaştırın"></div>'
            '<p id="map-status" role="status">Harita yükleniyor…</p>'
            '<p class="lake-note">Açık/koyu su tonu su varlığını, koyu nokta temsilî merkezi, '
            "çerçeveli alan kaynaklı geometriyi gösterir. Temsilî merkez noktası ölçüm yeri "
            "değildir. Harita altlığı: Tiles © Esri — Esri, USGS, NOAA.</p>"
            "</figure>"
            '<link rel="stylesheet" href="/assets/vendor/leaflet.css">'
            '<script src="/assets/vendor/leaflet.js" defer></script>'
            f'<script src="/assets/lake-map.js?v={MAP_ASSET_VERSION}" defer></script>'
            '<section id="ozet" aria-labelledby="ozet-baslik">'
            '<h3 id="ozet-baslik">Damıtılmış özet</h3>'
            f"<p>{escape(facet_note) if facet_note else _GOLD_NOTE}</p>"
            + _facet_rows(facets)
            + "<h4>Ölçüm grupları</h4><ul>"
            + group_items
            + "</ul></section>"
            '<section id="grafikler" aria-labelledby="grafik-baslik">'
            '<h3 id="grafik-baslik">Zamansal görünüm</h3>' + charts + "</section>"
            '<section id="olcumler" aria-labelledby="olcum-baslik">'
            f'<h3 id="olcum-baslik">Ölçümler ({len(measures)})</h3>'
            "<p>Her değer bağlantısı makale, sayfa, alıntı ve yöntemi açar.</p>"
            '<p class="sr-only" id="measurements-summary">Ekran okuyucu özeti: '
            f"{len(measures)} kanıtlı ölçüm, {len(by_prop)} özellik grubu. "
            "Her satırda makale, sayfa, alıntı ve çıkarım yöntemi vardır.</p>"
            '<div class="table-region" role="region" aria-label="Ölçüm tablosu"'
            ' aria-describedby="measurements-summary" tabindex="0">'
            "<table><caption>Kanıtlı ölçümler</caption><thead><tr>"
            '<th scope="col">Özellik</th><th scope="col">Değer</th><th scope="col">SI</th>'
            '<th scope="col">Zaman</th><th scope="col">Sayfa ve alıntı</th>'
            '<th scope="col">Yöntem</th><th scope="col">Makale</th></tr></thead><tbody>'
            + measure_rows
            + "</tbody></table></div></section>"
            '<section id="sinirlar" aria-labelledby="sinir-baslik">'
            f'<h3 id="sinir-baslik">Düzenleyici sınırlar ({len(limits)})</h3>'
            f"<ul>{limit_items or '<li>Kayıtlı düzenleyici sınır yok.</li>'}</ul></section>"
            '<section id="cevre" aria-labelledby="cevre-baslik">'
            f'<h3 id="cevre-baslik">Yakın su varlıkları ({len(nearby)})</h3>'
            f"<ul>{nearby_items or '<li>Yakın çevrede koordinatlı su varlığı yok.</li>'}</ul>"
            "</section>"
            '<section id="yasam" aria-labelledby="yasam-baslik">'
            f'<h3 id="yasam-baslik">Yaşam — makale bağlamında tür anmaları ({len(species_groups)})</h3>'
            "<p><strong>Bu liste gölde kaydedilmiş occurrence değildir.</strong> "
            "Yalnız bu su varlığına bağlı makalelerde geçen tür adlarını gösterir; "
            "gölde bulunma iddiası için ayrı occurrence kanıtı gerekir.</p>"
            f"<ul>{species_items or '<li>Bağlı makalelerde tür anması yok.</li>'}</ul>"
            "</section>"
            '<section id="kaynaklar" aria-labelledby="kaynak-baslik">'
            f'<h3 id="kaynak-baslik">Kanıtlı ölçüm makaleleri ({len(evidence_papers)})</h3>'
            "<p>Bu makalelerdeki ölçümler yukarıdaki tabloda sayfa ve alıntıyla "
            "doğrudan bu su varlığına bağlıdır.</p>"
            f"<ul>{evidence_paper_items or '<li>Kanıtlı ölçüm makalesi yok.</li>'}</ul>"
            f"<h3>Yalnız üstveri eşleşmesi ({metadata_total})</h3>"
            f'<p class="atlas-note">{escape(metadata_note)}</p>'
            f"<p>Anlık görüntü: <code>{escape(snapshot)}</code></p></section>"
        )
        return render(body["name_tr"], body_html)

    return router


__all__ = ["build_lake_router"]
