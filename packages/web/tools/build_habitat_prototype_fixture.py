"""Build the frozen Faz H (PH.2) Van habitat prototype fixture read-only.

Usage:
    uv run python packages/web/tools/build_habitat_prototype_fixture.py \
        --db data/HydroIndex.sqlite \
        --geojson data/gold/geometry/osm-1.geojson \
        --snapshot-sha256 e40fc0cf40216c45b1b40a93ec6ef6912f06907e7f95eb4e7d137e6c5a0ba5db \
        --output packages/web/src/hydroindex_web/prototype_habitat_fixture.json
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

_VAN_BODY_ID = 1
_CURATED_MEASUREMENT_IDS = (
    # pH (includes real 2-paper conflict in 2005-2009: 3830901 vs 3919266)
    3960276,
    3841945,
    3841942,
    3830901,
    3919266,
    # Temperature
    4145246,
    3872834,
    3872835,
    3909688,
    3909689,
    4152563,
    4152564,
    # Dissolved oxygen (sparse single-paper dataset)
    3890680,
    3890681,
    3890682,
    3890684,
)


def _source_url(row: dict) -> str:
    """Build a direct source URL with the evidence page fragment."""
    pdf_url = str(row.get("pdf_url") or "")
    parsed = urlparse(pdf_url)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return f"{pdf_url}#page={row['page_no']}"
    oai_id = str(row.get("oai_identifier") or "")
    slug = str(row.get("short_name") or "")
    if oai_id and "/" in oai_id and slug:
        return f"https://dergipark.org.tr/tr/pub/{slug}/article/{oai_id.rsplit('/', 1)[-1]}"
    return ""


def _simplify_osm_ring(geojson_path: Path, max_points: int = 80) -> dict:
    """Extract a simplified 0..100 normalized outline from an OSM GeoJSON file."""
    data = json.loads(geojson_path.read_text(encoding="utf-8"))
    features = data.get("features") or []
    if not features:
        raise ValueError("GeoJSON contains no features")
    geometry = features[0]["geometry"]
    geom_type = geometry.get("type")
    if geom_type == "Polygon":
        ring = geometry["coordinates"][0]
    elif geom_type == "MultiPolygon":
        ring = max((poly[0] for poly in geometry["coordinates"]), key=len)
    else:
        raise ValueError(f"Unsupported geometry type: {geom_type}")

    step = max(1, len(ring) // max_points)
    sampled = ring[::step]
    if sampled[-1] != ring[-1]:
        sampled.append(ring[-1])

    lons = [pt[0] for pt in sampled]
    lats = [pt[1] for pt in sampled]
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)
    span_lon = max(max_lon - min_lon, 1e-6)
    span_lat = max(max_lat - min_lat, 1e-6)
    scale = max(span_lon, span_lat)
    pad = 8.0
    draw_span = 100.0 - 2 * pad
    offset_x = pad + (draw_span - (span_lon / scale) * draw_span) / 2.0
    offset_y = pad + (draw_span - (span_lat / scale) * draw_span) / 2.0

    points = [
        [
            round(offset_x + ((lon - min_lon) / scale) * draw_span, 2),
            round(100.0 - (offset_y + ((lat - min_lat) / scale) * draw_span), 2),
        ]
        for lon, lat in sampled
    ]
    return {
        "viewbox": "0 0 100 100",
        "points": points,
        "license_id": "ODbL-1.0",
        "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
    }


def _build_entities(measurements: list[dict]) -> list[dict]:
    """Assemble audited measurement buoys and stamped prototype placeholders."""
    by_id = {row["id"]: row for row in measurements}
    ph_papers = [
        {
            "paper_id": by_id[mid]["paper_id"],
            "title": by_id[mid]["title"],
            "page_no": by_id[mid]["page_no"],
            "quote_span": by_id[mid]["quote_span"],
            "extraction_method": by_id[mid]["extraction_method"],
            "source_url": by_id[mid]["source_url"],
            "mention_type": "presence",
        }
        for mid in (3830901, 3919266, 3841945)
    ]

    return [
        {
            "key": "env:temperature",
            "kind": "environment",
            "zone": "surface",
            "name_tr": "Su Sıcaklığı Şamandırası",
            "scientific_name": "temperature (°C)",
            "badge": "samandira",
            "badge_label": "Ölçüm şamandırası",
            "is_placeholder": False,
            "stamp": "",
            "property_key": "temperature",
            "measurement_ids": [4145246, 3872834, 3872835, 3909688, 3909689, 4152563, 4152564],
            "summary": "Van Gölü yüzey ve kıyı sıcaklık gözlemleri (2,4–26,1 °C); her nokta makale ve sayfaya gider.",
            "license_id": "DergiPark / Açık kaynak",
            "attribution": "Kaynak makalelerdeki kanıtlı ölçümler",
        },
        {
            "key": "env:ph",
            "kind": "environment",
            "zone": "surface",
            "name_tr": "pH ve Alkalinite Şamandırası",
            "scientific_name": "pH (boyutsuz)",
            "badge": "samandira",
            "badge_label": "Ölçüm şamandırası",
            "is_placeholder": False,
            "stamp": "",
            "property_key": "ph",
            "measurement_ids": [3960276, 3841945, 3841942, 3830901, 3919266],
            "summary": "Yüksek alkali sodalı yapı (9,5–9,8 pH). 2005–2009 döneminde iki kaynak (9,73 ve 9,8) çelişki olarak ayrı gösterilir.",
            "license_id": "DergiPark / Açık kaynak",
            "attribution": "Kaynak makalelerdeki kanıtlı ölçümler",
        },
        {
            "key": "env:conductivity_salinity",
            "kind": "environment",
            "zone": "surface",
            "name_tr": "İletkenlik / Tuzluluk Şamandırası",
            "scientific_name": "conductivity / salinity",
            "badge": "samandira",
            "badge_label": "Ölçüm şamandırası",
            "is_placeholder": False,
            "stamp": "",
            "property_key": "conductivity_salinity",
            "measurement_ids": [],
            "summary": "Bu anlık görüntüde birim–özellik kapısını geçen kanıtlı ölçüm yok (0 kaynak).",
            "license_id": "—",
            "attribution": "Ölçüm yok — uydurma değer gösterilmez",
        },
        {
            "key": "env:dissolved_oxygen",
            "kind": "environment",
            "zone": "surface",
            "name_tr": "Çözünmüş Oksijen Şamandırası",
            "scientific_name": "dissolved_oxygen (g/m³)",
            "badge": "samandira",
            "badge_label": "Ölçüm şamandırası",
            "is_placeholder": False,
            "stamp": "",
            "sparse": True,
            "property_key": "dissolved_oxygen",
            "measurement_ids": [3890680, 3890681, 3890682, 3890684],
            "summary": "Seyrek veri: 1 makaleden 4 mevsimsel ortalama (7,06–7,80 mg/L); yıllık zaman damgası yok.",
            "license_id": "DergiPark / Açık kaynak",
            "attribution": "Kaynak makale s.15 kanıtlı ölçümleri",
        },
        {
            "key": "taxon:larus_armenicus",
            "kind": "taxon",
            "zone": "shore_air",
            "name_tr": "Van Martısı",
            "scientific_name": "Larus armenicus",
            "rank": "species",
            "gbif_key": 2481140,
            "badge": "literatur",
            "badge_label": "Literatür (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — kanıt değil",
            "summary": "Prototip yer tutucusu. Üretimde yalnız PH.5 takson anması ve PH.6 GBIF CC0/CC-BY doğrulamasından geçen kayıtlar görünür.",
            "evidence_rows": [
                {
                    "paper_id": 0,
                    "title": "Prototip yer tutucu kaydı (PH.5 tam korpus taraması bekleniyor)",
                    "page_no": 1,
                    "quote_span": "Örnek — kanıt değil: kıyı ve hava bölgesi etkileşim prototipi.",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "presence",
                }
            ],
            "other_waters": [{"id": 4, "name_tr": "Eğirdir Gölü (örnek)"}],
            "license_id": "CC0-1.0",
            "attribution": "Prototip SVG çizimi (HydroIndex)",
        },
        {
            "key": "feature:phragmites_australis",
            "kind": "feature",
            "zone": "littoral",
            "name_tr": "Kıyı Sazlığı",
            "scientific_name": "Phragmites australis",
            "badge": "literatur",
            "badge_label": "Habitat öğesi (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — kanıt değil",
            "summary": "Littoral kıyı sığlığı ve sazlık kuşağı için prototip habitat öğesi.",
            "evidence_rows": [
                {
                    "paper_id": 0,
                    "title": "Prototip habitat yer tutucusu (PH.7 insan incelemesi bekleniyor)",
                    "page_no": 1,
                    "quote_span": "Örnek — kanıt değil: kıyı sazlığı ve sığlık kuşağı öğesi.",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "presence",
                }
            ],
            "license_id": "CC0-1.0",
            "attribution": "Prototip SVG çizimi (HydroIndex)",
        },
        {
            "key": "taxon:notonecta_viridis",
            "kind": "taxon",
            "zone": "littoral",
            "name_tr": "Sırtüstü Yüzen Böcek",
            "scientific_name": "Notonecta viridis",
            "rank": "species",
            "gbif_key": 2020312,
            "badge": "literatur",
            "badge_label": "Literatür (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — kanıt değil",
            "summary": "Van Gölü kıyı habitatları üzerine literatürdeki anma yapısını örnekleyen prototip kartı.",
            "evidence_rows": [
                {
                    "paper_id": 668233,
                    "title": "Van Gölü Kıyı Habitatlarında Notonecta viridis Delcourt, 1909",
                    "page_no": 1,
                    "quote_span": "Örnek — kanıt değil (PH.5 sayfa düzeyi çıkarım bekleniyor).",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "presence",
                }
            ],
            "license_id": "CC0-1.0",
            "attribution": "Prototip SVG çizimi (HydroIndex)",
        },
        {
            "key": "taxon:alburnus_tarichi",
            "kind": "taxon",
            "zone": "pelagic",
            "name_tr": "İnci Kefali",
            "scientific_name": "Alburnus tarichi",
            "rank": "species",
            "gbif_key": 2361843,
            "badge": "literatur",
            "badge_label": "Literatür (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — kanıt değil",
            "summary": "Varlık panelinde presence, absence ve zayıf bağ (same_paper) satırlarının nasıl ayrıldığını gösteren prototip kartı.",
            "evidence_rows": [
                {
                    "paper_id": 270,
                    "title": "Age, Growth and Length-Weight Relationship of Tarek (Alburnus tarichi)",
                    "page_no": 1,
                    "quote_span": "Örnek — kanıt değil: pelajik ortamda sürü davranışı ve göç (PH.5 sayfa kanıtı bekleniyor).",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "presence",
                },
                {
                    "paper_id": 0,
                    "title": "Örnek yokluk (absence) kaydı gösterimi",
                    "page_no": 4,
                    "quote_span": "Örnek — kanıt değil: kış göçü sırasında tatlı su ağzında bulunmamaktadır.",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "absence",
                },
            ],
            "weak_links": [
                {
                    "paper_id": 16564,
                    "title": "Van Gölünün Endemik Değeri: İnci Kefali (Alburnus tarichi)",
                    "note": "same_paper — zayıf bağ; aynı makalede geçer, sayfa/bölge kanıtı ayrı doğrulanır.",
                }
            ],
            "license_id": "CC0-1.0",
            "attribution": "Prototip SVG çizimi (HydroIndex)",
        },
        {
            "key": "trait:no_winter_freeze",
            "kind": "trait",
            "zone": "surface",
            "name_tr": "Van Gölü Kışın Neden Donmaz?",
            "scientific_name": "trait:no_winter_freeze",
            "badge": "olgu",
            "badge_label": "Karakteristik olgu (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — PH.7 insan incelemesi bekleniyor",
            "summary": "Yüksek pH (9,7–9,9) ve tuzluluk (%0,22 / 22 g/kg) nedeniyle donma noktası düşer; kış sahnesi buzsuz çizilir. Alıntılar gerçek Van pH makalelerindendir.",
            "evidence_rows": ph_papers,
            "license_id": "DergiPark / Açık kaynak",
            "attribution": "Gerçek Van pH/tuzluluk makaleleri; olgu sınıfı PH.7 incelemesi bekliyor",
        },
        {
            "key": "feature:microbialite",
            "kind": "feature",
            "zone": "benthic",
            "name_tr": "Mikrobiyalit Kuleleri",
            "scientific_name": "feature:microbialite",
            "badge": "literatur",
            "badge_label": "Habitat öğesi (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — PH.7 insan incelemesi bekleniyor",
            "summary": "Van Gölü tabanındaki yüksek alkali ortamda oluşan karbonat mikrobiyalit kuleleri için prototip imza öğesi.",
            "evidence_rows": [
                {
                    "paper_id": 697270,
                    "title": "Dalış Turizminde Yeni Bir Keşif: Van Gölü’nde Mikrobiyalit Dalış Turizmi",
                    "page_no": 1,
                    "quote_span": "Örnek — kanıt değil (PH.7 insan incelemesi bekleniyor).",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "presence",
                }
            ],
            "license_id": "CC0-1.0",
            "attribution": "Prototip SVG çizimi (HydroIndex)",
        },
        {
            "key": "taxon:arctodiaptomus_spinosus",
            "kind": "taxon",
            "zone": "benthic",
            "name_tr": "Soda Gölü Kopepodu",
            "scientific_name": "Arctodiaptomus spinosus",
            "rank": "species",
            "gbif_key": 2119518,
            "badge": "gozlem",
            "badge_label": "Gözlem kaydı (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — kanıt değil",
            "summary": "PH.6 ile gelecek GBIF CC0/CC-BY konum gözlemi (occurrence) rozetini örnekleyen prototip kartı.",
            "evidence_rows": [
                {
                    "paper_id": 0,
                    "title": "Prototip GBIF CC0/CC-BY yer tutucusu (PH.6 bekleniyor)",
                    "page_no": 1,
                    "quote_span": "Örnek — kanıt değil: konum gözlemi rozeti ve koordinat belirsizliği örneği.",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "presence",
                }
            ],
            "license_id": "CC-BY-4.0",
            "attribution": "Prototip GBIF örnek gösterimi",
        },
        {
            "key": "taxon:microchironomus_deribae",
            "kind": "taxon",
            "zone": "unproven",
            "name_tr": "Tatarcık Larvası",
            "scientific_name": "Microchironomus deribae",
            "rank": "species",
            "gbif_key": 1448302,
            "badge": "literatur",
            "badge_label": "Literatür (örnek)",
            "is_placeholder": True,
            "stamp": "Örnek — kanıt değil",
            "summary": "Bölge kanıtı olmayan canlıların rastgele su sütununa değil, kenardaki 'Bölgesi kanıtlanmamış' şeridine konduğunu örnekler.",
            "evidence_rows": [
                {
                    "paper_id": 668233,
                    "title": "Van Gölü Kıyı Habitatlarında Notonecta viridis Delcourt, 1909",
                    "page_no": 1,
                    "quote_span": "Örnek — kanıt değil: bölge ataması alıntı olmadan yapılmaz.",
                    "extraction_method": "prototype-placeholder",
                    "source_url": "",
                    "mention_type": "presence",
                }
            ],
            "license_id": "CC0-1.0",
            "attribution": "Prototip SVG çizimi (HydroIndex)",
        },
    ]


def build_habitat_fixture(
    db_path: str | Path,
    geojson_path: str | Path,
    snapshot_sha256: str,
) -> dict:
    """Read audited Van measurements and OSM coastline into a static prototype fixture."""
    source = Path(db_path)
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        body_row = conn.execute(
            "SELECT id, name_tr, type, basin, lat, lon, area_km2, source_id"
            " FROM water_bodies WHERE id = ?",
            (_VAN_BODY_ID,),
        ).fetchone()
        if body_row is None:
            raise ValueError("Van Gölü row missing")
        marks = ",".join("?" for _ in _CURATED_MEASUREMENT_IDS)
        rows = [
            dict(row)
            for row in conn.execute(
                f"""
                SELECT m.id, m.water_body_id, m.property_key, m.value, m.unit_raw,
                       m.value_si, m.unit_si, m.time_start, m.time_end,
                       m.time_precision, m.page_no, m.quote_span,
                       m.extraction_method, m.confidence, m.paper_id,
                       a.title, j.short_name, a.pdf_url, a.oai_identifier
                FROM measurements m
                JOIN articles a ON a.id = m.paper_id
                JOIN journals j ON j.id = a.journal_id
                WHERE m.id IN ({marks}) AND m.water_body_id = ?
                ORDER BY m.property_key, m.time_start, m.id
                """,
                (*_CURATED_MEASUREMENT_IDS, _VAN_BODY_ID),
            )
        ]
    finally:
        conn.close()

    if len(rows) != len(_CURATED_MEASUREMENT_IDS):
        raise ValueError(f"Expected {len(_CURATED_MEASUREMENT_IDS)} rows, got {len(rows)}")
    for row in rows:
        if not (
            row["paper_id"]
            and row["page_no"] > 0
            and row["quote_span"]
            and row["extraction_method"]
        ):
            raise ValueError(f"Measurement {row['id']} lacks complete evidence chain")
        row["source_url"] = _source_url(row)

    outline = _simplify_osm_ring(Path(geojson_path))
    entities = _build_entities(rows)
    return {
        "snapshot_sha256": snapshot_sha256,
        "source_db": "cachy:HydroIndex-production",
        "period_years": 5,
        "periods": [
            {"start": 1960, "end": 1964, "label": "1960–1964"},
            {"start": 1975, "end": 1979, "label": "1975–1979"},
            {"start": 1995, "end": 1999, "label": "1995–1999"},
            {"start": 2000, "end": 2004, "label": "2000–2004"},
            {"start": 2005, "end": 2009, "label": "2005–2009"},
            {"start": 2010, "end": 2014, "label": "2010–2014"},
            {"start": 2015, "end": 2019, "label": "2015–2019"},
            {"start": 2020, "end": 2024, "label": "2020–2024"},
        ],
        "body": dict(body_row),
        "outline": outline,
        "measurements": rows,
        "entities": entities,
    }


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--geojson", required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    fixture = build_habitat_fixture(args.db, args.geojson, args.snapshot_sha256)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    temporary.write_text(
        json.dumps(fixture, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output)
    print(
        json.dumps(
            {
                "output": str(output),
                "measurements": len(fixture["measurements"]),
                "entities": len(fixture["entities"]),
                "outline_points": len(fixture["outline"]["points"]),
            }
        )
    )


if __name__ == "__main__":
    main()
