"""Deterministic habitat-feature and characteristic-trait extractor (Faz H, PH.7).

Extracts curated habitat features (microbialite, reed bed, island, spring,
river mouth) and lake characteristic traits (such as Van's ice-free soda
winter behavior) with full four-part paper evidence chains. Records enter at
``machine_checked``; only ``human_verified`` rows may affect the public scene.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from hydroindex_core.tr_fold import tr_fold

TRAIT_EXTRACTOR_VERSION = "habitat-traits-v2"
TRAIT_WINDOW_CHARS = 180
REVIEW_STATUSES = frozenset({"unverified", "machine_checked", "human_verified", "rejected"})

# Closed feature vocabulary: feature_key -> (habitat_zone, rule_scope, cues).
FEATURE_RULES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "microbialite": (
        "benthic",
        "lake_family:soda_alkaline",
        ("mikrobiyalit", "microbialite", "stromatolit"),
    ),
    "reed_bed": (
        "littoral",
        "global",
        ("sazlik", "kamislik", "phragmites", "reed bed", "reedbelt"),
    ),
    "island": (
        "shore_air",
        "global",
        ("akdamar adasi", "adalar", "carpanak", "kus adasi", "island colony"),
    ),
    "spring": (
        "littoral",
        "global",
        ("tatli su kaynag", "karstik kaynak", "submerged spring", "freshwater spring"),
    ),
    "river_mouth": (
        "littoral",
        "global",
        ("akarsu agzi", "dere agzi", "bendimahi", "zilan cayi", "river mouth"),
    ),
    # Layer 2 (issue #27): riparian cues mapped to the littoral / shore_air
    # scene zones. Cues are folded phrases; a lone generic noun never fires.
    "shore_vegetation": (
        "littoral",
        "global",
        ("kiyi bitki ortusu", "kiyi bitkisi", "kiyi florasi", "sahil bitkisi", "shore vegetation"),
    ),
    "reedbed_breeding": (
        "shore_air",
        "global",
        (
            "sazlikta ureme",
            "sazlikta yuva",
            "sazlikta kulucka",
            "kamislikta ureme",
            "reedbed nesting",
        ),
    ),
    "waterbird_breeding": (
        "shore_air",
        "global",
        (
            "kulucka alani",
            "yuvalama alani",
            "su kusu ureme",
            "kus ureme alani",
            "waterbird breeding",
            "nesting colony",
        ),
    ),
    "amphibian_breeding": (
        "littoral",
        "global",
        (
            "kurbaga yumurta",
            "kurbaga ureme",
            "amfibi ureme",
            "sig sularda yumurta",
            "amphibian breeding",
        ),
    ),
    "shore_feeding": (
        "littoral",
        "global",
        ("kiyida beslen", "sig sularda beslenmek", "kiyiya beslenmek icin", "shore foraging"),
    ),
    # Layer 3 (issue #27): catchment context.
    # Zone ``basin`` lives only in feature-queue rows; taxon mentions never
    # carry it (ecology HABITAT_ZONES stays closed) and scene publication
    # still requires human_verified review.
    "basin_terrestrial_flora": (
        "basin",
        "global",
        (
            "havza florasi",
            "havzanin bitki ortusu",
            "cevre bitki ortusu",
            "kara bitki ortusu",
            "catchment vegetation",
        ),
    ),
    "basin_terrestrial_fauna": (
        "basin",
        "global",
        (
            "havza faunasi",
            "karasal fauna",
            "cevre yaban hayati",
            "havzada yasayan kara",
            "terrestrial fauna",
        ),
    ),
    "basin_geomorphology": (
        "basin",
        "global",
        (
            "havza jeomorfolojisi",
            "havzanin jeomorfoloj",
            "havza morfolojisi",
            "aluvyal ova",
            "delta ovasi",
            "catchment geomorphology",
        ),
    ),
    "basin_hydrology": (
        "basin",
        "global",
        (
            "su toplama havzasi",
            "havzaya dokulen",
            "havzadeki akarsular",
            "yer alti suyu havza",
            "havzanin su butcesi",
            "catchment hydrology",
        ),
    ),
    "basin_seasonal_shift": (
        "basin",
        "global",
        (
            "mevsimsel degisim",
            "mevsimlere bagli degisim",
            "mevsimsel olarak degisir",
            "kurak sezonda azalan",
            "yagisli sezonda artan",
            "seasonal shift",
        ),
    ),
    "basin_pressure": (
        "basin",
        "global",
        (
            "insan baskisi",
            "havzada kirlilik",
            "havza kirliligi",
            "evsel atik",
            "asiri su cekimi",
            "iklim degisikligi baskisi",
            "catchment pollution",
        ),
    ),
}


# Closed characteristic-trait vocabulary. ``no_winter_freeze`` requires BOTH a
# non-freezing cue and a physical/chemical reason cue in the context window.
TRAIT_RULES: dict[str, dict[str, object]] = {
    "no_winter_freeze": {
        "reason_key": "high_salinity_alkalinity",
        "scene_effect": "ice_free_winter",
        "rule_scope": "lake_family:soda_saline",
        "cues": (
            "donmaz",
            "donmamakta",
            "buz tutmaz",
            "does not freeze",
            "never freezes",
            "ice-free",
        ),
        "reason_cues": ("tuzlu", "sodali", "alkali", "salinity", "soda", "alkaline", "derin"),
    },
    "soda_lake": {
        "reason_key": "high_ph_carbonate",
        "scene_effect": "alkaline_character",
        "rule_scope": "global",
        "cues": ("sodali gol", "soda lake", "yuksek alkali", "highly alkaline"),
        "reason_cues": (),
    },
    "endemic_fish": {
        "reason_key": "endemic_fauna",
        "scene_effect": None,
        "rule_scope": "global",
        "cues": ("endemik balik", "endemik bir tur", "endemic fish", "endemic species"),
        "reason_cues": (),
    },
    "microbialite_field": {
        "reason_key": "alkaline_carbonate_towers",
        "scene_effect": "benthic_microbialites",
        "rule_scope": "lake_family:soda_alkaline",
        "cues": ("mikrobiyalit", "microbialite", "stromatolit"),
        "reason_cues": (),
    },
}


def _normalize(text: str) -> str:
    """Collapse repeated whitespace while preserving original text characters."""
    return re.sub(r"[ \t\u00a0]+", " ", text or "").strip()


def _window(text: str, start: int, end: int) -> str:
    """Return a bounded context quote around a matched span."""
    lo = max(0, start - TRAIT_WINDOW_CHARS)
    hi = min(len(text), end + TRAIT_WINDOW_CHARS)
    return text[lo:hi].strip()


def _has_paper_evidence(record: Mapping[str, object]) -> bool:
    """Return True when all four required evidence-chain fields are valid."""
    paper_id = record.get("paper_id")
    quote_span = str(record.get("quote_span") or "").strip()
    method = str(record.get("extraction_method") or "").strip()
    try:
        page_no = int(record.get("page_no") or 0)  # type: ignore[arg-type]
    except TypeError, ValueError:
        page_no = 0
    return bool(
        paper_id is not None and str(paper_id).strip() and page_no > 0 and quote_span and method
    )


def extract_habitat_features(
    *,
    paper_id: str,
    page_no: int,
    page_text: str,
    water_body_id: str | None,
) -> list[dict]:
    """Extract curated habitat features with full four-part paper evidence."""
    cleaned = _normalize(page_text)
    if not cleaned or not paper_id or page_no <= 0:
        return []
    folded = tr_fold(cleaned)
    results: list[dict] = []

    for feature_key, (zone, rule_scope, cues) in sorted(FEATURE_RULES.items()):
        for cue in cues:
            pos = folded.find(cue)
            if pos == -1:
                continue
            quote = _window(cleaned, pos, pos + len(cue))
            fid = hashlib.sha256(
                f"feature:{paper_id}:{page_no}:{feature_key}:{quote}".encode()
            ).hexdigest()[:16]
            results.append(
                {
                    "feature_id": fid,
                    "feature_key": feature_key,
                    "habitat_zone": zone,
                    "rule_scope": rule_scope,
                    "water_body_id": water_body_id,
                    "paper_id": str(paper_id),
                    "page_no": int(page_no),
                    "quote_span": quote,
                    "extraction_method": TRAIT_EXTRACTOR_VERSION,
                    "review_status": "machine_checked",
                }
            )
            break
    return results


def extract_lake_traits(
    *,
    paper_id: str,
    page_no: int,
    page_text: str,
    water_body_id: str | None,
) -> list[dict]:
    """Extract characteristic lake traits requiring explicit evidence & reason cues."""
    cleaned = _normalize(page_text)
    if not cleaned or not paper_id or page_no <= 0:
        return []
    folded = tr_fold(cleaned)
    results: list[dict] = []

    for trait_key, spec in sorted(TRAIT_RULES.items()):
        cues: tuple[str, ...] = spec["cues"]  # type: ignore[assignment]
        reason_cues: tuple[str, ...] = spec["reason_cues"]  # type: ignore[assignment]
        for cue in cues:
            pos = folded.find(cue)
            if pos == -1:
                continue
            quote = _window(cleaned, pos, pos + len(cue))
            folded_quote = tr_fold(quote)
            if reason_cues and not any(rc in folded_quote for rc in reason_cues):
                continue
            tid = hashlib.sha256(
                f"trait:{paper_id}:{page_no}:{trait_key}:{quote}".encode()
            ).hexdigest()[:16]
            results.append(
                {
                    "trait_id": tid,
                    "trait_key": trait_key,
                    "reason_key": spec["reason_key"],
                    "scene_effect": spec["scene_effect"],
                    "rule_scope": spec["rule_scope"],
                    "water_body_id": water_body_id,
                    "paper_id": str(paper_id),
                    "page_no": int(page_no),
                    "quote_span": quote,
                    "extraction_method": TRAIT_EXTRACTOR_VERSION,
                    "review_status": "machine_checked",
                }
            )
            break
    return results


def is_scene_active_trait(record: Mapping[str, object]) -> bool:
    """Return True only for human-verified traits with complete 4-part evidence."""
    return (
        record.get("review_status") == "human_verified"
        and record.get("trait_key") in TRAIT_RULES
        and _has_paper_evidence(record)
    )


def is_publishable_feature(record: Mapping[str, object]) -> bool:
    """Return True only for human-verified habitat features with complete evidence."""
    return (
        record.get("review_status") == "human_verified"
        and record.get("feature_key") in FEATURE_RULES
        and _has_paper_evidence(record)
    )


def write_review_queue(
    records: Iterable[dict],
    output_jsonl: Path,
    manifest_path: Path,
) -> dict:
    """Stream feature/trait candidates atomically to JSONL with a SHA-256 manifest."""
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output_jsonl.with_name(output_jsonl.name + ".tmp")
    count = 0
    with tmp_out.open("w", encoding="utf-8") as handle:
        for row in records:
            count += 1
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    tmp_out.replace(output_jsonl)

    digest = hashlib.sha256()
    with output_jsonl.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)

    manifest = {
        "schema": "hydroindex-habitat-review-queue-v1",
        "extractor_version": TRAIT_EXTRACTOR_VERSION,
        "record_count": count,
        "output_jsonl": output_jsonl.name,
        "output_sha256": digest.hexdigest(),
    }
    tmp_m = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp_m.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp_m.replace(manifest_path)
    return manifest


__all__ = [
    "FEATURE_RULES",
    "REVIEW_STATUSES",
    "TRAIT_EXTRACTOR_VERSION",
    "TRAIT_RULES",
    "extract_habitat_features",
    "extract_lake_traits",
    "is_publishable_feature",
    "is_scene_active_trait",
    "write_review_queue",
]
