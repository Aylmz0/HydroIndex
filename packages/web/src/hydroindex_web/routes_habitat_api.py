"""Read-only habitat scene, entity evidence, and honest layer APIs (Faz H, PH.8)."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from hydroindex_extract.habitat_traits import is_publishable_feature, is_scene_active_trait
from pyarrow import parquet as pq

from hydroindex_web.deps import (
    _article_link_map,
    _attach_article_links,
    _bibliography,
    _habitat_dir,
    _observation_filter,
    _session,
    _snapshot_hash,
)
from hydroindex_web.routes_api import _depth_summary


def _enrich_dergipark_rows(conn, rows: list[dict]) -> None:
    """Attach validated DergiPark links and bibliography to evidence rows."""
    paper_ids: list[int] = []
    for row in rows:
        try:
            paper_id = int(row.get("paper_id"))
        except TypeError, ValueError:
            continue
        if paper_id > 0:
            paper_ids.append(paper_id)
    link_map = _article_link_map(conn, paper_ids)
    _attach_article_links(conn, rows, link_map=link_map)
    bib_cache: dict[int, dict | None] = {}
    for row in rows:
        try:
            paper_id = int(row.get("paper_id"))
        except TypeError, ValueError:
            row.setdefault("pdf_url", None)
            row.setdefault("pdf_present", False)
            row.setdefault("dergipark_url", None)
            row["bibliography"] = None
            continue
        if paper_id not in bib_cache:
            bib_cache[paper_id] = _bibliography(conn, paper_id)
        row["bibliography"] = bib_cache[paper_id]


HABITAT_MAX_ENTITIES = 150
# Require at least two evidenced entities before advertising full diorama readiness;
# single-entity lakes remain inspectable alongside an explicit readiness threshold notice.
HABITAT_MIN_ENTITIES = 2
HABITAT_EVIDENCE_LIMIT = 50
HABITAT_PERIOD_YEARS = 5
SPARSE_OBSERVATION_THRESHOLD = 10
HONEST_LAYER_PROPERTIES = ("temperature", "ph", "conductivity_salinity", "dissolved_oxygen")
CATALOG_SCHEMA = "hydroindex.catalog"
CATALOG_SCHEMA_VERSION = "0.1.0-draft"
CATALOG_VERSION = 1
CATALOG_CACHE_CONTROL = "private, max-age=60, stale-while-revalidate=300"
CATALOG_SLOT_ORDER = (
    "sky_atmosphere",
    "shoreline_landform",
    "water_surface_fx",
    "photic_flora",
    "fauna_entities",
    "benthic_substrate",
    "depth_optics",
)
_SKY_VARIANTS: dict[str, list[str]] = {
    "lake": ["clear_basin_sky", "highland_pale_sky"],
    "soda_lake": ["soda_alkaline_glare", "highland_pale_sky"],
    "reservoir": ["reservoir_valley_light", "highland_pale_sky"],
    "wetland": ["humid_marsh_haze", "clear_basin_sky"],
    "river": ["riparian_light", "highland_pale_sky"],
    "sea": ["sea_maritime_haze", "clear_basin_sky"],
}
_SURFACE_VARIANTS: dict[str, list[str]] = {
    "lake": ["gentle_wave_caustics", "shallow_ripple"],
    "soda_lake": ["alkaline_calm_sheen", "gentle_wave_caustics"],
    "reservoir": ["sheltered_reservoir_ripple", "gentle_wave_caustics"],
    "wetland": ["marsh_still_water", "shallow_ripple"],
    "river": ["unidirectional_flow_ribbons"],
    "sea": ["coastal_swell_caustics", "gentle_wave_caustics"],
}
_BENTHIC_VARIANTS: dict[str, list[str]] = {
    "lake": ["silt_clay_basin", "sandy_littoral_shelf"],
    "soda_lake": ["carbonate_mud_flat", "mineral_crust_bench"],
    "reservoir": ["drowned_valley_silt", "rocky_abutment"],
    "wetland": ["organic_peat_mud", "silt_clay_basin"],
    "river": ["gravel_cobble_bed", "silt_clay_basin"],
    "sea": ["sandy_shelf", "rocky_reef_bench"],
}
_ENVIRONMENT_ENTITY_KEYS = (
    "env:ph",
    "env:temperature",
    "env:conductivity_salinity",
    "env:dissolved_oxygen",
)
SEASON_MONTHS: dict[str, tuple[int, ...]] = {
    "spring": (3, 4, 5),
    "summer": (6, 7, 8),
    "autumn": (9, 10, 11),
    "winter": (12, 1, 2),
}
_ZONE_ORDER = ("shore_air", "littoral", "surface", "pelagic", "benthic", "basin", "unproven")
# Locked 2.5D layer contract (Stage 2 #29): L1 aquatic, L2 shore, L3 basin.
# `basin` comes from issue #27's ADR; code is defensive — built artifacts may
# not emit it yet, in which case L3 renders an honest empty/no-data layer.
_LAYER_ZONES: dict[str, tuple[str, ...]] = {
    "L1": ("surface", "pelagic", "benthic"),
    "L2": ("shore_air", "littoral"),
    "L3": ("basin",),
}
_ENV_META = {
    "temperature": ("Su Sıcaklığı Şamandırası", "temperature (°C)"),
    "ph": ("pH Şamandırası", "pH (boyutsuz)"),
    "conductivity_salinity": ("İletkenlik / Tuzluluk Şamandırası", "conductivity / salinity"),
    "dissolved_oxygen": ("Çözünmüş Oksijen Şamandırası", "dissolved_oxygen (g/m³)"),
}
_FEATURE_LABELS_TR = {
    "microbialite": "Mikrobiyalit kuleleri",
    "reed_bed": "Sazlık habitatı",
    "island": "Ada / Kuş kolonisi",
    "spring": "Tatlı su kaynağı",
    "river_mouth": "Akarsu ağzı",
}
_TRAIT_LABELS_TR = {
    "no_winter_freeze": "Kışın donmama olgusu",
    "soda_lake": "Sodalı / alkali göl",
    "endemic_fish": "Endemik balık",
    "microbialite_field": "Mikrobiyalit alanı",
}
_SODA_LAKE_KEYS = frozenset(
    {
        "trait:soda_lake",
        "trait:no_winter_freeze",
        "trait:microbialite_field",
        "feature:microbialite",
    }
)
_LAYER_SQL_PROPS = {
    "temperature": ("temperature",),
    "ph": ("ph",),
    "conductivity_salinity": ("conductivity", "salinity"),
    "dissolved_oxygen": ("dissolved_oxygen",),
}
_SCENE_ELIGIBLE_MENTIONS = frozenset({"presence", "historical", "introduced"})
_YEAR_PREFIX_RE = re.compile(r"^(\d{4})(?:-(\d{2}))?")
_CURSOR_VERSION = 1

router = APIRouter()


def _query_hash(descriptor: dict) -> str:
    """Return a deterministic SHA-256 hash of a normalized API query."""
    return hashlib.sha256(
        json.dumps(descriptor, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def _encode_cursor(offsets: dict[str, int]) -> str:
    """Encode per-group row offsets as an opaque, URL-safe cursor."""
    payload = json.dumps({"v": _CURSOR_VERSION, **offsets}, separators=(",", ":"), sort_keys=True)
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _decode_cursor(cursor: str | None) -> dict[str, int]:
    """Decode an opaque cursor; reject malformed payloads instead of silently restarting."""
    if not cursor:
        return {}
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Geçersiz imleç") from exc
    if not isinstance(payload, dict) or payload.get("v") != _CURSOR_VERSION:
        raise HTTPException(status_code=400, detail="Geçersiz imleç")
    offsets: dict[str, int] = {}
    for group, offset in payload.items():
        if group == "v":
            continue
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise HTTPException(status_code=400, detail="Geçersiz imleç")
        offsets[str(group)] = offset
    return offsets


def _int_or_zero(value: object) -> int:
    """Coerce artifact IDs to int for stable numeric page ordering."""
    try:
        return int(value)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return 0


def _evidence_sort_key(row: dict, id_field: str) -> tuple[str, int, str]:
    """Order evidence rows deterministically by paper, page, then artifact ID."""
    return (
        str(row.get("paper_id") or ""),
        _int_or_zero(row.get("page_no")),
        str(row.get(id_field) or ""),
    )


def _paginate_rows(
    rows: list[dict],
    offsets: dict[str, int],
    group: str,
    limit: int,
) -> tuple[list[dict], dict[str, int], int]:
    """Slice one deterministically sorted group and return its next offset and remainder."""
    offset = offsets.get(group, 0)
    window = rows[offset : offset + limit]
    next_offsets = {**offsets, group: offset + len(window)}
    return window, next_offsets, max(0, len(rows) - offset - len(window))


def _canonical_json(value: object) -> bytes:
    """Serialize a value as canonical UTF-8 JSON (sorted keys, compact separators)."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _clean_taxon_group(value: object) -> str | None:
    """Return an explicitly evidenced taxon group or None; never infer one."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _entity_evidence_link(body_id: int, key: str) -> str:
    """Build the server-side evidence endpoint URL for one habitat entity."""
    return f"/api/v1/water-bodies/{body_id}/habitat/entities/{quote(str(key), safe='')}/evidence"


def _decorate_entity(body_id: int, entity: dict) -> dict:
    """Return an entity copy with server-built evidence link and nullable taxon group."""
    item = dict(entity)
    item["evidence_link"] = _entity_evidence_link(body_id, str(item["key"]))
    item["taxon_group"] = _clean_taxon_group(item.get("taxon_group"))
    return item


def _canonical_entities(body_id: int, entities: list[dict]) -> list[dict]:
    """Deduplicate scene entities by key while preserving their evidence totals.

    Raw rows are sliced/ordered by ``(-evidence_count, key)`` for the legacy
    visible window. Canonical composition keeps one clickable node per key:
    ``visible_rows`` counts raw rows, ``evidence_count_sum`` sums their
    evidence counts, the first row supplies zone/metadata, and sparse stays
    true only when every contributing row is sparse.
    """
    grouped: dict[str, dict] = {}
    order: list[str] = []
    for raw in entities:
        item = _decorate_entity(body_id, raw)
        key = item["key"]
        if key not in grouped:
            item["visible_rows"] = 1
            item["evidence_count_sum"] = int(item.get("evidence_count") or 0)
            item["_all_sparse"] = bool(item.get("sparse", False))
            grouped[key] = item
            order.append(key)
            continue
        target = grouped[key]
        target["visible_rows"] += 1
        target["evidence_count_sum"] += int(item.get("evidence_count") or 0)
        target["_all_sparse"] = target["_all_sparse"] and bool(item.get("sparse", False))
        if target.get("scene_effect") is None and item.get("scene_effect") is not None:
            target["scene_effect"] = item["scene_effect"]
        if target.get("taxon_group") is None and item.get("taxon_group") is not None:
            target["taxon_group"] = item["taxon_group"]
    canonical: list[dict] = []
    for key in order:
        item = grouped[key]
        item["evidence_count"] = item["evidence_count_sum"]
        item["sparse"] = bool(item.pop("_all_sparse", False))
        canonical.append(item)
    canonical.sort(key=lambda item: (-int(item.get("evidence_count") or 0), str(item["key"])))
    return canonical


def _valid_entity_key(value: object) -> bool:
    """Validate a stable entity key cursor shape."""
    if not isinstance(value, str) or not value or len(value) > 300:
        return False
    if value != value.strip() or any(ord(ch) < 32 for ch in value):
        return False
    prefix, sep, suffix = value.partition(":")
    return sep == ":" and prefix in {"env", "taxon", "feature", "trait"} and bool(suffix)


def _encode_key_cursor(key: str) -> str:
    """Encode one stable entity key as an opaque v=1 base64url cursor."""
    payload = json.dumps(
        {"v": _CURSOR_VERSION, "key": key},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode().rstrip("=")


def _decode_after_key(after_key: str | None) -> str | None:
    """Decode an opaque key cursor or accept a stable entity key; invalid -> 422."""
    if after_key is None:
        return None
    if not isinstance(after_key, str) or not after_key or len(after_key) > 512:
        raise HTTPException(status_code=422, detail="Geçersiz after_key")
    if ":" in after_key:
        if _valid_entity_key(after_key):
            return after_key
        raise HTTPException(status_code=422, detail="Geçersiz after_key")
    try:
        padded = after_key + "=" * (-len(after_key) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Geçersiz after_key") from exc
    if (
        not isinstance(payload, dict)
        or payload.get("v") != _CURSOR_VERSION
        or not _valid_entity_key(payload.get("key"))
    ):
        raise HTTPException(status_code=422, detail="Geçersiz after_key")
    return str(payload["key"])


def _paginate_key_entities(
    entities: list[dict],
    after_key: str | None,
    limit: int,
) -> tuple[list[dict], str | None, bool]:
    """Slice canonical entities after a key cursor and return the next cursor."""
    cursor_key = _decode_after_key(after_key)
    start = 0
    if cursor_key is not None:
        keys = [item["key"] for item in entities]
        if cursor_key not in keys:
            raise HTTPException(status_code=422, detail="Bilinmeyen imleç")
        start = keys.index(cursor_key) + 1
    page = entities[start : start + limit]
    remaining = len(entities) > start + len(page)
    next_cursor = _encode_key_cursor(page[-1]["key"]) if remaining and page else None
    return page, next_cursor, remaining


def _entity_signature_sha256(visible: list[dict]) -> str:
    """Hash the visible raw entity window with the Gate 1 §1.2 field set."""
    canonical = [
        {
            "key": ent.get("key"),
            "kind": ent.get("kind"),
            "zone": ent.get("zone") or "unproven",
            "name_tr": ent.get("name_tr"),
            "scientific_name": ent.get("scientific_name"),
            "evidence_count": int(ent.get("evidence_count") or 0),
            "sparse": bool(ent.get("sparse", False)),
            "scene_effect": ent.get("scene_effect"),
        }
        for ent in visible
    ]
    return hashlib.sha256(_canonical_json(canonical)).hexdigest()


def _slot_variant(seed_hex: str, slot_id: str, candidates: list[str]) -> str:
    """Select one slot variant deterministically from the seed and slot id."""
    digest = hashlib.sha256(f"{seed_hex}|slot|{slot_id}".encode()).hexdigest()
    return candidates[int(digest[:8], 16) % len(candidates)]


def _fmt_num_tr(value: float) -> str:
    """Format a display-axis number with Turkish decimal comma, no trailing .0."""
    text = f"{float(value):.1f}"
    if text.endswith(".0"):
        text = text[:-2]
    return text.replace(".", ",")


def _build_catalog_slots(
    archetype: str,
    seed_hex: str,
    canonical_entities: list[dict],
    depth: dict,
) -> dict[str, dict]:
    """Build the seven resolved catalog slots deterministically from seed/entities."""
    keys = {item["key"] for item in canonical_entities}
    env_entities = [
        item["key"] for item in canonical_entities if item["key"] in _ENVIRONMENT_ENTITY_KEYS
    ]
    flora_entities: list[str] = []
    if "feature:reed_bed" in keys:
        flora_entities.append("feature:reed_bed")
    flora_entities.extend(
        item["key"]
        for item in canonical_entities
        if item["kind"] == "taxon" and item.get("taxon_group") == "flora"
    )
    fauna_entities = [item["key"] for item in canonical_entities if item["kind"] == "taxon"]
    shoreline_entities = [key for key in ("feature:island", "feature:river_mouth") if key in keys]
    benthic_entities = ["feature:microbialite"] if "feature:microbialite" in keys else []

    sky_candidates = _SKY_VARIANTS.get(archetype) or _SKY_VARIANTS["lake"]
    surface_candidates = _SURFACE_VARIANTS.get(archetype) or _SURFACE_VARIANTS["lake"]
    benthic_candidates = _BENTHIC_VARIANTS.get(archetype) or _BENTHIC_VARIANTS["lake"]

    if archetype in {"river", "wetland"}:
        axis_mode = "flow_cross_section"
    elif depth["depth_regime"] == "scaled_corroborated":
        axis_mode = "scaled_corroborated"
    else:
        axis_mode = "nominal_absent"
    max_depth_m = depth["max_depth_m"]
    bands_m: dict[str, str] | None = None
    if axis_mode == "scaled_corroborated" and max_depth_m is not None and max_depth_m > 0:
        d_text = _fmt_num_tr(max_depth_m)
        k1 = _fmt_num_tr(max_depth_m * 0.25)
        k2 = _fmt_num_tr(max_depth_m * 0.65)
        bands_m = {
            "K1": f"0–{k1} m (0.25×{d_text}; gösterim ekseni)",
            "K2": f"{k1}–{k2} m (0.25–0.65×{d_text}; gösterim ekseni)",
            "K3": f"{k2}–{d_text} m (0.65–1.0×{d_text}; gösterim ekseni)",
        }

    slots = {
        "sky_atmosphere": {
            "id": "sky_atmosphere",
            "index": 1,
            "variant": _slot_variant(seed_hex, "sky_atmosphere", sky_candidates),
            "climate_data": "absent",
            "modifiers": ["trait:no_winter_freeze"] if "trait:no_winter_freeze" in keys else [],
            "entities": [],
            "empty": False,
            "note_tr": "İklim tablosu yok; kış buzsuzluğu yalnız kanıtlı trait:no_winter_freeze ile bağlanır.",
        },
        "shoreline_landform": {
            "id": "shoreline_landform",
            "index": 2,
            "variant": archetype,
            "entities": shoreline_entities,
            "modifiers": ["trait:soda_lake"] if "trait:soda_lake" in keys else [],
            "empty": not shoreline_entities,
            "empty_state_tr": "Kanıtlı kıyı öğesi yok — yerbiçimi arketipin şematik kesitidir; ölçülmüş kıyı morfolojisi değildir.",
            "note_tr": "Ada ve akarsu ağzı yalnız kanıtlı feature satırlarıdır; kıyı morfolojisi şematiktir.",
        },
        "water_surface_fx": {
            "id": "water_surface_fx",
            "index": 3,
            "variant": _slot_variant(seed_hex, "water_surface_fx", surface_candidates),
            "modifiers": [],
            "entities": [],
            "empty": False,
            "note_tr": "Dekoratif yüzey efekti; ölçüm/olay iddiası yok.",
        },
        "photic_flora": {
            "id": "photic_flora",
            "index": 4,
            "variant": "evidenced_reedbed_fringe",
            "entities": flora_entities,
            "modifiers": [],
            "empty": not flora_entities,
            "empty_state_tr": "Bu su kütlesi için kanıtlı flora öğesi kayıtta yok — uydurma saz/bentik bitki çizilmez.",
            "note_tr": "Yalnız kanıtlı feature:reed_bed veya doğrulanmış taxon_group=flora varlıkları.",
        },
        "fauna_entities": {
            "id": "fauna_entities",
            "index": 5,
            "variant": "evidenced_only",
            "entities": fauna_entities,
            "modifiers": ["trait:endemic_fish"] if "trait:endemic_fish" in keys else [],
            "empty": not fauna_entities,
            "empty_state_tr": "Bu snapshot'ta kanıtlı takson varlığı yok — uydurma tür çizilmez; kanıtlı çevre öğeleri ve ölçüm şamandıraları görünür kalır.",
            "note_tr": "Yalnız kind=taxon scene-eligible varlıklar; trait:endemic_fish olgu placard'ıdır.",
        },
        "benthic_substrate": {
            "id": "benthic_substrate",
            "index": 6,
            "variant": _slot_variant(seed_hex, "benthic_substrate", benthic_candidates),
            "entities": benthic_entities,
            "modifiers": ["trait:microbialite_field"] if "trait:microbialite_field" in keys else [],
            "empty": not benthic_entities,
            "empty_state_tr": "Bu su kütlesi için kanıtlı bentik öğe yok — zemin yalnız şematik arketip varyantıdır.",
            "note_tr": "Mikrobiyalit ve alanı yalnız kanıtlıysa bağlanır; zemin şematiktir.",
        },
        "depth_optics": {
            "id": "depth_optics",
            "index": 7,
            "default_variant": "honest_layer_buoys",
            "axis_mode": axis_mode,
            "metrical_axis": axis_mode == "scaled_corroborated",
            "max_depth_m": max_depth_m,
            "bands_m": bands_m,
            "environment_entities": env_entities,
            "modifiers": [],
            "empty": False,
            "note_tr": "Ölçek yalnız corroborated max_depth_m'den; 'Fotik' katman adıdır, ölçülmüş fotik derinlik değildir.",
        },
    }
    return {slot_id: slots[slot_id] for slot_id in CATALOG_SLOT_ORDER}


# Habitat artifacts are corpus-wide union files, so each request must touch only
# its own water body. Cache the parsed rows per file version and index them by
# water body; a changed mtime/size (or a missing file) invalidates the entry.
_JSONL_CACHE: dict[Path, tuple[tuple[int, int], dict[str, list[dict]]]] = {}


def _jsonl_by_water_body(path: Path) -> dict[str, list[dict]]:
    """Return JSONL artifact rows indexed by ``water_body_id``, cached per file version.

    Args:
        path: Union JSONL artifact such as ``occurrences.jsonl``.

    Returns:
        Mapping of stringified water-body ID to that body's rows, in file order.
        A missing or unreadable file yields an empty mapping and drops the cache.
    """
    if not path.is_file():
        _JSONL_CACHE.pop(path, None)
        return {}
    stat = path.stat()
    version = (stat.st_mtime_ns, stat.st_size)
    cached = _JSONL_CACHE.get(path)
    if cached is not None and cached[0] == version:
        return cached[1]
    index: dict[str, list[dict]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                index.setdefault(str(row.get("water_body_id")), []).append(row)
    _JSONL_CACHE[path] = (version, index)
    return index


def _body_jsonl_rows(path: Path, body_id: int) -> list[dict]:
    """Return one water body's rows from a cached union JSONL artifact."""
    return _jsonl_by_water_body(path).get(str(body_id), [])


def _read_taxon_mentions(body_id: int) -> list[dict]:
    """Read taxon mentions matching a water body from taxon-mentions.parquet if present."""
    path = _habitat_dir() / "taxon-mentions.parquet"
    if not path.is_file():
        return []
    table = pq.read_table(path, filters=[("water_body_id", "=", str(body_id))])
    return table.to_pylist()


def _load_body(conn, body_id: int) -> dict:
    """Fetch a water-body row or raise 404."""
    row = conn.execute("SELECT * FROM water_bodies WHERE id = ?", (body_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Su varlığı yok")
    return dict(row)


def _env_counts(conn, body_id: int) -> dict[str, int]:
    """Return evidenced observation counts for the four habitat buoy surfaces."""
    predicate, params = _observation_filter("m")
    rows = conn.execute(
        f"SELECT m.property_key, COUNT(*) AS cnt FROM measurements m"
        f" WHERE m.water_body_id = ? AND {predicate}"
        " AND m.property_key IN ('temperature', 'ph', 'conductivity', 'salinity', 'dissolved_oxygen')"
        " GROUP BY m.property_key",
        (body_id, *params),
    ).fetchall()
    counts = {row["property_key"]: int(row["cnt"]) for row in rows}
    mapped = {
        "temperature": counts.get("temperature", 0),
        "ph": counts.get("ph", 0),
        "conductivity_salinity": counts.get("conductivity", 0) + counts.get("salinity", 0),
        "dissolved_oxygen": counts.get("dissolved_oxygen", 0),
    }
    return {k: v for k, v in mapped.items() if v > 0}


def _collect_habitat_entities(conn, body_id: int) -> list[dict]:
    """Assemble scene-eligible entities from SQLite observations and habitat artifacts."""
    entities: list[dict] = []

    # 1. Real measurement buoys
    for prop, count in _env_counts(conn, body_id).items():
        name_tr, sci = _ENV_META[prop]
        entities.append(
            {
                "key": f"env:{prop}",
                "kind": "environment",
                "zone": "surface",
                "name_tr": name_tr,
                "scientific_name": sci,
                "badge": "samandira",
                "badge_label": "Ölçüm şamandırası",
                "evidence_count": count,
                "sparse": count < SPARSE_OBSERVATION_THRESHOLD,
                "is_placeholder": False,
            }
        )

    # 2. Taxon mentions (only same_page + presence/historical/introduced enter the scene)
    mentions = _read_taxon_mentions(body_id)
    taxon_groups: dict[str, dict] = {}
    for row in mentions:
        if row.get("link_scope") != "same_page":
            continue
        if row.get("mention_type") not in _SCENE_ELIGIBLE_MENTIONS:
            continue
        taxon_id = str(row.get("taxon_id") or row.get("matched_name") or "").strip()
        if not taxon_id:
            continue
        key = f"taxon:{taxon_id}"
        entry = taxon_groups.setdefault(
            key,
            {
                "key": key,
                "kind": "taxon",
                "zone": row.get("habitat_zone") or "unproven",
                "name_tr": row.get("matched_name") or taxon_id,
                "scientific_name": row.get("matched_name") or taxon_id,
                "badge": "literatur",
                "badge_label": "Literatür",
                "source": "DergiPark",
                "source_label": "DergiPark",
                "evidence_count": 0,
                "taxon_group": _clean_taxon_group(row.get("taxon_group")),
                "is_placeholder": False,
            },
        )
        entry["evidence_count"] += 1
        if entry["taxon_group"] is None:
            entry["taxon_group"] = _clean_taxon_group(row.get("taxon_group"))
        if entry["zone"] == "unproven" and row.get("habitat_zone") not in (None, "unproven"):
            entry["zone"] = row["habitat_zone"]

    # 3. Verified GBIF CC0/CC-BY occurrences
    for occ in _body_jsonl_rows(_habitat_dir() / "occurrences.jsonl", body_id):
        if occ.get("license_id") not in {"CC0-1.0", "CC-BY-4.0"}:
            continue
        taxon_id = str(occ.get("taxon_id") or "").strip()
        if not taxon_id:
            continue
        key = f"taxon:{taxon_id}"
        if key in taxon_groups:
            taxon_groups[key]["evidence_count"] += 1
            if taxon_groups[key].get("taxon_group") is None:
                taxon_groups[key]["taxon_group"] = _clean_taxon_group(occ.get("taxon_group"))
            taxon_groups[key]["badge"] = "gozlem"
            taxon_groups[key]["badge_label"] = "Gözlem kaydı + Literatür"
            # GBIF occurrences are never relabelled DergiPark (#29): keep both.
            taxon_groups[key]["source"] = "GBIF+DergiPark"
            taxon_groups[key]["source_label"] = "GBIF + DergiPark"
        else:
            taxon_groups[key] = {
                "key": key,
                "kind": "taxon",
                "zone": "unproven",
                "name_tr": occ.get("scientific_name") or taxon_id,
                "scientific_name": occ.get("scientific_name") or taxon_id,
                "badge": "gozlem",
                "badge_label": "Gözlem kaydı",
                "source": "GBIF",
                "source_label": "GBIF",
                "evidence_count": 1,
                "taxon_group": _clean_taxon_group(occ.get("taxon_group")),
                "is_placeholder": False,
            }
    entities.extend(taxon_groups.values())

    # 4. Human-verified habitat features & characteristic traits
    for feat in _body_jsonl_rows(_habitat_dir() / "features.jsonl", body_id):
        if not is_publishable_feature(feat):
            continue
        fkey = str(feat["feature_key"])
        entities.append(
            {
                "key": f"feature:{fkey}",
                "kind": "feature",
                "zone": feat.get("habitat_zone") or "unproven",
                "name_tr": _FEATURE_LABELS_TR.get(fkey, fkey),
                "scientific_name": f"feature:{fkey}",
                "badge": "literatur",
                "badge_label": "Habitat öğesi",
                "evidence_count": 1,
                "is_placeholder": False,
            }
        )

    for trait in _body_jsonl_rows(_habitat_dir() / "traits.jsonl", body_id):
        if not is_scene_active_trait(trait):
            continue
        tkey = str(trait["trait_key"])
        entities.append(
            {
                "key": f"trait:{tkey}",
                "kind": "trait",
                "zone": "surface",
                "name_tr": _TRAIT_LABELS_TR.get(tkey, tkey),
                "scientific_name": f"trait:{tkey}",
                "scene_effect": trait.get("scene_effect"),
                "badge": "olgu",
                "badge_label": "Karakteristik olgu",
                "evidence_count": 1,
                "is_placeholder": False,
            }
        )

    entities.sort(key=lambda item: (-int(item["evidence_count"]), str(item["key"])))
    return entities


def _resolve_scene_archetype(body_type: str | None, entities: list[dict]) -> str:
    """Resolve the diorama landform archetype strictly from type and verified traits."""
    normalized = body_type or "lake"
    if normalized == "lake" and any(ent.get("key") in _SODA_LAKE_KEYS for ent in entities):
        return "soda_lake"
    return normalized


@router.get("/api/v1/water-bodies/{body_id}/habitat", response_class=JSONResponse)
def habitat_scene_v1(
    body_id: int,
    after_key: str | None = None,
    limit: int = Query(default=HABITAT_MAX_ENTITIES, ge=1, le=HABITAT_MAX_ENTITIES),
) -> dict:
    """Return bounded, evidenced habitat scene entities grouped by zone.

    Raw rows keep the legacy visible window (``entity_count``, ``zones``,
    ``layers``, ``overflow_count``). ``entities`` is the key-deduplicated
    canonical list, sorted by ``(-evidence_count, key)`` and paginated by the
    v=1 key cursor; the raw window hash/seed contract is unchanged.

    Raises:
        HTTPException: 404 unknown body, 422 invalid cursor or limit.
    """
    snapshot = _snapshot_hash()
    with _session() as conn:
        body = _load_body(conn, body_id)
        all_entities = _collect_habitat_entities(conn, body_id)

    visible_raw = all_entities[:HABITAT_MAX_ENTITIES]
    overflow = max(0, len(all_entities) - len(visible_raw))
    canonical = _canonical_entities(body_id, all_entities)
    page, next_cursor, truncated = _paginate_key_entities(canonical, after_key, limit)

    visible = [_decorate_entity(body_id, ent) for ent in visible_raw]
    zones: dict[str, list[dict]] = {zone: [] for zone in _ZONE_ORDER}
    for ent in visible:
        # Defensive: an artifact zone outside the locked order (e.g. a future
        # `basin` spelling) is surfaced under its own key, never dropped.
        zone = ent["zone"] or "unproven"
        zones.setdefault(zone, []).append(ent)
    layers = [
        {
            "layer": layer,
            "zones": [
                {
                    "zone": zone,
                    "entity_count": len(zones.get(zone, [])),
                    "has_data": len(zones.get(zone, [])) > 0,
                }
                for zone in layer_zones
            ],
            "entity_count": sum(len(zones.get(zone, [])) for zone in layer_zones),
            "has_data": sum(len(zones.get(zone, [])) for zone in layer_zones) > 0,
        }
        for layer, layer_zones in _LAYER_ZONES.items()
    ]

    return {
        "water_body": {
            "id": body["id"],
            "name_tr": body["name_tr"],
            "type": body["type"],
            "basin": body["basin"],
        },
        "schema_version": "1.0",
        "archetype_version": "1",
        # Resolve from the deduped canonical entities: the bounded raw window
        # can truncate repeated feature/trait rows behind GBIF taxa, hiding a
        # verified soda-lake trait even though the canonical list carries it.
        "scene_archetype": _resolve_scene_archetype(body["type"], canonical),
        "scene_threshold": HABITAT_MIN_ENTITIES,
        "scene_ready": len(visible) >= HABITAT_MIN_ENTITIES,
        "is_empty": len(visible) == 0,
        "lake_section_url": f"/sular/{body_id}",
        "schematic_note": "Şematik kesit — derinlik ve uzaklık ölçekli değildir",
        "entity_count": len(visible),
        "total_entity_count": len(all_entities),
        "canonical_entity_count": len(canonical),
        "returned_count": len(page),
        "truncated": truncated,
        "next_cursor": next_cursor,
        "after_key": after_key,
        "limit": limit,
        "overflow_count": overflow,
        "layers": layers,
        "entities": page,
        "zones": zones,
        "data_snapshot_hash": snapshot,
        "query_hash": _query_hash(
            {
                "route": "habitat",
                "body_id": body_id,
                "after_key": after_key,
                "limit": limit,
                "snapshot": snapshot,
            }
        ),
        "generated_at": datetime.now(UTC).isoformat(),
    }


@router.get("/api/v1/water-bodies/{body_id}/catalog", response_class=JSONResponse)
def habitat_catalog_v1(
    body_id: int,
    request: Request,
    version: int = Query(default=CATALOG_VERSION),
    include_entities: bool = Query(default=True),
    after_key: str | None = None,
    limit: int = Query(default=HABITAT_MAX_ENTITIES, ge=1, le=HABITAT_MAX_ENTITIES),
) -> Response:
    """Return the bounded deterministic visual catalog for one water body.

    The seed uses the Gate 1 §1.2 canonical subset over the raw visible
    window (unchanged reference examples); response entities use the
    canonical key-deduplicated list. ETag/If-None-Match and query descriptors
    are deterministic; no volatile field enters the seed.

    Raises:
        HTTPException: 422 invalid version/cursor/limit, 404 unknown body.
    """
    if version != CATALOG_VERSION:
        raise HTTPException(status_code=422, detail="Desteklenmeyen katalog sürümü")
    snapshot = _snapshot_hash()
    with _session() as conn:
        body = _load_body(conn, body_id)
        observation_filter, observation_params = _observation_filter("m")
        depth = _depth_summary(conn, body_id, observation_filter, observation_params)
        all_entities = _collect_habitat_entities(conn, body_id)

    visible_raw = all_entities[:HABITAT_MAX_ENTITIES]
    overflow = max(0, len(all_entities) - len(visible_raw))
    canonical = _canonical_entities(body_id, all_entities)
    page, next_cursor, truncated = _paginate_key_entities(canonical, after_key, limit)
    if not include_entities:
        page = []
        next_cursor = None
        truncated = False

    scene_archetype = _resolve_scene_archetype(body["type"], canonical)
    entity_signature = _entity_signature_sha256(visible_raw)
    canonical_subset = {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "water_body": {
            "id": body["id"],
            "name_tr": body["name_tr"],
            "type": body["type"],
            "basin": body["basin"],
            "lat": body["lat"],
            "lon": body["lon"],
            "area_km2": body["area_km2"],
        },
        "depth": {
            "max_depth_m": depth["max_depth_m"],
            "evidence": None
            if depth["max_depth_evidence"] is None
            else {
                "paper_id": depth["max_depth_evidence"]["paper_id"],
                "page_no": depth["max_depth_evidence"]["page_no"],
                "extraction_method": depth["max_depth_evidence"]["extraction_method"],
            },
        },
        "habitat": {
            "scene_archetype": scene_archetype,
            "overflow_count": overflow,
            "visible_entity_count": len(visible_raw),
            "entity_signature_sha256": entity_signature,
        },
    }
    seed_hex = hashlib.sha256(_canonical_json(canonical_subset)).hexdigest()
    slots = _build_catalog_slots(scene_archetype, seed_hex, canonical, depth)
    descriptor = {
        "route": "catalog",
        "body_id": body_id,
        "version": version,
        "include_entities": include_entities,
        "after_key": after_key,
        "limit": limit,
        "snapshot": snapshot,
    }
    query_hash = hashlib.sha256(_canonical_json(descriptor)).hexdigest()
    payload = {
        "schema": CATALOG_SCHEMA,
        "schema_version": CATALOG_SCHEMA_VERSION,
        "seed_hex": seed_hex,
        "canonical_subset": canonical_subset,
        "scene_archetype": scene_archetype,
        "depth_regime": depth["depth_regime"],
        "slots": slots,
        "entities": page,
        "total_entity_count": len(all_entities),
        "canonical_entity_count": len(canonical),
        "returned_count": len(page),
        "truncated": truncated,
        "overflow_count": overflow,
        "next_cursor": next_cursor,
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": datetime.now(UTC).isoformat(),
    }
    etag = f'"catalog-{body_id}-{snapshot[:16]}-v1"'
    headers = {
        "ETag": etag,
        "Cache-Control": CATALOG_CACHE_CONTROL,
        "Vary": "Accept-Encoding",
    }
    if_none_match = request.headers.get("if-none-match")
    if if_none_match:
        candidates = [tag.strip() for tag in if_none_match.split(",")]
        if "*" in candidates or any(
            tag == etag or tag.removeprefix("W/") == etag for tag in candidates
        ):
            return Response(status_code=304, headers=headers)
    return JSONResponse(content=payload, headers=headers)


@router.get(
    "/api/v1/water-bodies/{body_id}/habitat/entities/{entity_key:path}/evidence",
    response_class=JSONResponse,
)
def habitat_entity_evidence_v1(
    body_id: int,
    entity_key: str,
    after_id: int = Query(default=0, ge=0),
    after: str | None = Query(default=None),
    limit: int = Query(default=HABITAT_EVIDENCE_LIMIT, ge=1, le=200),
) -> dict:
    """Return cursor-paginated evidence rows and separated conflict/weak links.

    Environment rows page by integer ``after_id`` (measurement ID). Taxon, feature
    and trait rows page by the opaque ``after`` cursor returned as ``next_cursor``.
    """
    snapshot = _snapshot_hash()
    query_descriptor = {
        "route": "habitat_evidence",
        "body_id": body_id,
        "entity_key": entity_key,
        "after_id": after_id,
        "limit": limit,
        "snapshot": snapshot,
    }
    if after is not None:
        query_descriptor["after"] = after
    qhash = _query_hash(query_descriptor)

    with _session() as conn:
        _load_body(conn, body_id)
        if entity_key.startswith("env:"):
            prop = entity_key.split(":", 1)[1]
            sql_props = _LAYER_SQL_PROPS.get(prop)
            if not sql_props:
                raise HTTPException(status_code=404, detail="Bilinmeyen çevre varlığı")
            predicate, params = _observation_filter("m")
            marks = ", ".join("?" for _ in sql_props)
            rows = conn.execute(
                f"SELECT m.id, m.paper_id, m.property_key, m.value, m.unit_raw,"
                f" m.value_si, m.unit_si, m.time_start, m.page_no, m.quote_span,"
                f" m.extraction_method, a.title, j.short_name"
                f" FROM measurements m"
                f" JOIN articles a ON a.id = m.paper_id"
                f" JOIN journals j ON j.id = a.journal_id"
                f" WHERE m.water_body_id = ? AND m.property_key IN ({marks})"
                f" AND {predicate} AND m.id > ? ORDER BY m.id LIMIT ?",
                (body_id, *sql_props, *params, after_id, limit + 1),
            ).fetchall()
            truncated = len(rows) > limit
            sliced = rows[:limit]
            items = []
            for r in sliced:
                items.append(
                    {
                        **dict(r),
                        "evidence_link": f"/makaleler/{r['paper_id']}#olcum-{r['id']}",
                        "source": "DergiPark",
                        "source_label": "DergiPark",
                    }
                )
            _enrich_dergipark_rows(conn, items)
            for item in items:
                item["pdf_link"] = item.get("pdf_url")
            if not items and after_id == 0:
                raise HTTPException(status_code=404, detail="Varlık için kanıt yok")
            papers = {it["paper_id"] for it in items}
            vals = {round(float(it["value_si"]), 6) for it in items if it["value_si"] is not None}
            has_conflict = len(papers) > 1 and len(vals) > 1
            return {
                "entity_key": entity_key,
                "kind": "environment",
                "source_count": len(papers),
                "agreed_count": 0 if has_conflict else len(papers),
                "conflict_count": len(vals) if has_conflict else 0,
                "items": items,
                "truncated": truncated,
                "next_cursor": items[-1]["id"] if truncated and items else None,
                "license_id": "DergiPark / Açık kaynak",
                "attribution": "Kaynak makale alıntıları",
                "data_snapshot_hash": snapshot,
                "query_hash": qhash,
            }

    cursor_offsets = _decode_cursor(after)

    if entity_key.startswith("taxon:"):
        taxon_id = entity_key.split(":", 1)[1]
        mentions = sorted(
            (
                row
                for row in _read_taxon_mentions(body_id)
                if str(row.get("taxon_id") or row.get("matched_name")) == taxon_id
            ),
            key=lambda row: _evidence_sort_key(row, "mention_id"),
        )
        occurrences = sorted(
            (
                row
                for row in _body_jsonl_rows(_habitat_dir() / "occurrences.jsonl", body_id)
                if str(row.get("taxon_id")) == taxon_id
                and row.get("license_id") in {"CC0-1.0", "CC-BY-4.0"}
            ),
            key=lambda row: _evidence_sort_key(row, "occurrence_id"),
        )
        if not mentions and not occurrences:
            raise HTTPException(status_code=404, detail="Takson kanıtı yok")

        presence_rows = [
            r
            for r in mentions
            if r.get("link_scope") == "same_page" and r.get("mention_type") == "presence"
        ]
        other_rows = [
            r
            for r in mentions
            if r.get("link_scope") == "same_page" and r.get("mention_type") != "presence"
        ]
        weak_links = [r for r in mentions if r.get("link_scope") == "same_paper"]
        other_waters_all = sorted(
            {
                str(r.get("water_body_id"))
                for r in _read_taxon_mentions_all(taxon_id)
                if r.get("water_body_id")
                and str(r.get("water_body_id")) != str(body_id)
                # Weak same_paper links stay in the panel; absence is not an occurrence.
                and r.get("link_scope") == "same_page"
                and r.get("mention_type") in _SCENE_ELIGIBLE_MENTIONS
            }
        )
        presence_page, cursor_offsets, presence_remaining = _paginate_rows(
            presence_rows, cursor_offsets, "presence", limit
        )
        other_page, cursor_offsets, other_remaining = _paginate_rows(
            other_rows, cursor_offsets, "other", limit
        )
        weak_page, cursor_offsets, weak_remaining = _paginate_rows(
            weak_links, cursor_offsets, "weak", limit
        )
        occurrence_page, cursor_offsets, occurrence_remaining = _paginate_rows(
            occurrences, cursor_offsets, "occurrence", limit
        )
        remaining = presence_remaining + other_remaining + weak_remaining + occurrence_remaining
        truncated = remaining > 0
        # Drawer fallback (#29): mention rows carry quote_span + page_no +
        # full DergiPark bibliography and validated public PDF/article links
        # (no local-file gating on VDS). Occurrence rows are GBIF-sourced and
        # are labelled GBIF explicitly — never DergiPark.
        with _session() as conn:
            mention_rows = [*presence_page, *other_page, *weak_page]
            for row in mention_rows:
                row["source"] = "DergiPark"
                row["source_label"] = "DergiPark"
            _enrich_dergipark_rows(conn, mention_rows)
            source_labels = []
            if mention_rows:
                source_labels.append("DergiPark")
        for row in occurrence_page:
            row["source"] = "GBIF"
            row["source_label"] = "GBIF"
            row["pdf_url"] = None
            row["pdf_present"] = False
            row["dergipark_url"] = None
            row["bibliography"] = None
        if occurrence_page:
            source_labels.append("GBIF")
        return {
            "entity_key": entity_key,
            "kind": "taxon",
            "source_labels": source_labels,
            "presence_rows": presence_page,
            "other_mention_rows": other_page,
            "weak_links": weak_page,
            "occurrence_rows": occurrence_page,
            "other_waters": other_waters_all[:10],
            "other_waters_truncated": len(other_waters_all) > 10,
            "truncated": truncated,
            "next_cursor": _encode_cursor(cursor_offsets) if truncated else None,
            "remaining_count": remaining,
            "license_id": "DergiPark / GBIF CC0-CC-BY",
            "attribution": "Kaynak makale alıntıları ve lisanslı GBIF kayıtları",
            "data_snapshot_hash": snapshot,
            "query_hash": qhash,
        }

    if entity_key.startswith("feature:"):
        fkey = entity_key.split(":", 1)[1]
        rows = sorted(
            (
                r
                for r in _body_jsonl_rows(_habitat_dir() / "features.jsonl", body_id)
                if r.get("feature_key") == fkey and is_publishable_feature(r)
            ),
            key=lambda row: _evidence_sort_key(row, "feature_id"),
        )
        if not rows:
            raise HTTPException(status_code=404, detail="Habitat öğesi kanıtı yok")
        page, cursor_offsets, remaining = _paginate_rows(rows, cursor_offsets, "presence", limit)
        truncated = remaining > 0
        with _session() as conn:
            _enrich_dergipark_rows(conn, page)
        return {
            "entity_key": entity_key,
            "kind": "feature",
            "presence_rows": page,
            "other_mention_rows": [],
            "weak_links": [],
            "other_waters": [],
            "other_waters_truncated": False,
            "truncated": truncated,
            "next_cursor": _encode_cursor(cursor_offsets) if truncated else None,
            "remaining_count": remaining,
            "license_id": "DergiPark / Açık kaynak",
            "attribution": "İnsan onaylı habitat öğesi alıntıları",
            "data_snapshot_hash": snapshot,
            "query_hash": qhash,
        }

    if entity_key.startswith("trait:"):
        tkey = entity_key.split(":", 1)[1]
        rows = sorted(
            (
                r
                for r in _body_jsonl_rows(_habitat_dir() / "traits.jsonl", body_id)
                if r.get("trait_key") == tkey and is_scene_active_trait(r)
            ),
            key=lambda row: _evidence_sort_key(row, "trait_id"),
        )
        if not rows:
            raise HTTPException(status_code=404, detail="Karakteristik olgu kanıtı yok")
        page, cursor_offsets, remaining = _paginate_rows(rows, cursor_offsets, "presence", limit)
        truncated = remaining > 0
        with _session() as conn:
            _enrich_dergipark_rows(conn, page)
        return {
            "entity_key": entity_key,
            "kind": "trait",
            "presence_rows": page,
            "other_mention_rows": [],
            "weak_links": [],
            "other_waters": [],
            "other_waters_truncated": False,
            "truncated": truncated,
            "next_cursor": _encode_cursor(cursor_offsets) if truncated else None,
            "remaining_count": remaining,
            "license_id": "DergiPark / Açık kaynak",
            "attribution": "İnsan onaylı karakteristik olgu alıntıları",
            "data_snapshot_hash": snapshot,
            "query_hash": qhash,
        }

    raise HTTPException(status_code=404, detail="Bilinmeyen varlık anahtarı")


def _read_taxon_mentions_all(taxon_id: str) -> list[dict]:
    """Read cross-water-body mentions for one taxon ID if parquet exists."""
    path = _habitat_dir() / "taxon-mentions.parquet"
    if not path.is_file():
        return []
    table = pq.read_table(path, filters=[("taxon_id", "=", taxon_id)])
    return table.to_pylist()


def _parse_year_month(time_start: str | None) -> tuple[int | None, int | None]:
    """Extract optional (year, month) integers from a time_start string."""
    if not time_start:
        return None, None
    match = _YEAR_PREFIX_RE.match(str(time_start).strip())
    if not match:
        return None, None
    year = int(match.group(1))
    month = int(match.group(2)) if match.group(2) else None
    return year, month


@router.get("/api/v1/water-bodies/{body_id}/habitat/layer", response_class=JSONResponse)
def habitat_layer_v1(
    body_id: int,
    property_key: str = Query(..., alias="property"),
    period: int | None = Query(default=None, ge=1900, le=2100),
    season: str = Query(default=""),
) -> dict:
    """Return honest range/conflict metrics for the water-column color layer."""
    if property_key not in HONEST_LAYER_PROPERTIES:
        raise HTTPException(status_code=400, detail="geçersiz katman özelliği")
    if season and season not in SEASON_MONTHS:
        raise HTTPException(status_code=400, detail="geçersiz mevsim")

    snapshot = _snapshot_hash()
    qhash = _query_hash(
        {
            "route": "habitat_layer",
            "body_id": body_id,
            "property": property_key,
            "period": period,
            "season": season,
            "snapshot": snapshot,
        }
    )

    sql_props = _LAYER_SQL_PROPS[property_key]
    marks = ", ".join("?" for _ in sql_props)
    with _session() as conn:
        _load_body(conn, body_id)
        predicate, params = _observation_filter("m")
        rows = conn.execute(
            f"SELECT m.paper_id, m.value_si, m.unit_si, m.time_start, m.time_precision"
            f" FROM measurements m"
            f" WHERE m.water_body_id = ? AND m.property_key IN ({marks}) AND {predicate}",
            (body_id, *sql_props, *params),
        ).fetchall()

    matched: list[dict] = []
    unknown_season_count = 0
    target_months = SEASON_MONTHS.get(season, ())
    for row in rows:
        year, month = _parse_year_month(row["time_start"])
        if period is not None and (
            year is None or year < period or year > period + HABITAT_PERIOD_YEARS - 1
        ):
            continue
        if season:
            precision = row["time_precision"]
            if precision not in {"month", "day"} or month not in target_months:
                if precision not in {"month", "day"}:
                    unknown_season_count += 1
                continue
        matched.append(dict(row))

    # Never mix canonical units in one range: ``conductivity_salinity`` can hold
    # both mS/cm and ‰ rows, and min/max across them would be meaningless.
    # Report the unit with the most values and surface the excluded rows.
    values_by_unit: dict[str, list[float]] = {}
    papers_by_unit: dict[str, set[int]] = {}
    for row in matched:
        if row["value_si"] is None:
            continue
        unit = str(row["unit_si"] or "")
        values_by_unit.setdefault(unit, []).append(float(row["value_si"]))
        papers_by_unit.setdefault(unit, set()).add(int(row["paper_id"]))
    unit_si = (
        max(values_by_unit, key=lambda unit: (len(values_by_unit[unit]), unit))
        if values_by_unit
        else ""
    )
    vals = values_by_unit.get(unit_si, [])
    papers = papers_by_unit.get(unit_si, set())
    distinct_vals = {round(v, 6) for v in vals}
    has_conflict = len(papers) > 1 and len(distinct_vals) > 1
    mixed_units = sorted(unit for unit in values_by_unit if unit != unit_si)
    excluded_observation_count = sum(len(values_by_unit[unit]) for unit in mixed_units)

    return {
        "status": "ok" if vals else "no_data",
        "property": property_key,
        "period": period,
        "period_years": HABITAT_PERIOD_YEARS,
        "season": season or None,
        "min_value_si": min(vals) if vals else None,
        "max_value_si": max(vals) if vals else None,
        "unit_si": unit_si,
        "observation_count": len(matched),
        "excluded_observation_count": excluded_observation_count,
        "mixed_units": mixed_units,
        "source_count": len(papers),
        "conflict_count": len(distinct_vals) if has_conflict else 0,
        "has_conflict": has_conflict,
        "sparse": 0 < len(vals) < SPARSE_OBSERVATION_THRESHOLD,
        "unknown_season_count": unknown_season_count,
        "not_spatial_note": "Uzamsal dağılım değildir",
        "data_snapshot_hash": snapshot,
        "query_hash": qhash,
    }


__all__ = [
    "HABITAT_EVIDENCE_LIMIT",
    "HABITAT_MAX_ENTITIES",
    "HABITAT_MIN_ENTITIES",
    "HABITAT_PERIOD_YEARS",
    "HONEST_LAYER_PROPERTIES",
    "SEASON_MONTHS",
    "SPARSE_OBSERVATION_THRESHOLD",
    "router",
]
