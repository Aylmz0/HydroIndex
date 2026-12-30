"""Operational CLI for PH.5 taxon extraction/calibration and PH.7 trait review.

Provides streaming, atomic subcommands backed by SQLite (read-only) and
Parquet/JSONL artifacts without introducing unbounded in-memory lists:

- ``build-cache-backbone``: stream pages and GBIF Backbone TSV into ``taxon-cache.jsonl``.
- ``extract-mentions``: stream page Parquet through ``stream_parquet_mentions``.
- ``sample-calibration``: stratified constant-memory 200-row sampler for QA.
- ``score-calibration``: enforce the ``precision >= 0.95`` publication gate.
- ``extract-traits``: extract habitat features and traits into review queues.
- ``apply-review``: apply human verdicts and publish strictly verified records.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import resource
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path

import httpx
import pyarrow.parquet as pq
from hydroindex_core.match import (
    VariantIndex,
    build_variants,
    entries_with_aliases,
    find_mentions,
    is_linkable,
)
from hydroindex_core.tr_fold import tr_fold

from hydroindex_extract.habitat_traits import (
    extract_habitat_features,
    extract_lake_traits,
    is_publishable_feature,
    is_scene_active_trait,
    write_review_queue,
)
from hydroindex_extract.paper_species_backfill import (
    load_species_ids,
    stream_species_backfill,
)
from hydroindex_extract.taxon_mentions import (
    MAX_CACHE_ENTRIES,
    VERNACULAR_TAXA,
    DiskTaxonCache,
    extract_candidates,
    iter_page_parquet_files,
    resolve_page_id_column,
    stream_parquet_mentions,
)
from hydroindex_extract.taxonomy import gbif_match

CALIBRATION_PRECISION_GATE = 0.95
DEFAULT_SAMPLE_COUNT = 200
DEFAULT_SAMPLE_SEED = 20261204
MAX_BACKBONE_CANDIDATES = 500_000
MAX_QUEUE_RECORDS = 100_000


def _peak_rss_mb() -> float:
    """Return process peak resident set size in MiB."""
    # On Linux ru_maxrss is reported in KiB.
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    """Return True if a SQLite database defines the named table."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def _load_db_context(
    db_path: Path,
) -> tuple[VariantIndex, dict[str, tuple[int, ...]], dict[str, str]]:
    """Load water-body matcher index, paper links, and OAI->paper_id map from SQLite."""
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    try:
        aliases: dict[int, list[str]] = defaultdict(list)
        if _has_table(conn, "water_body_aliases"):
            for body_id, alias in conn.execute(
                "SELECT water_body_id, alias FROM water_body_aliases ORDER BY water_body_id"
            ).fetchall():
                aliases[int(body_id)].append(str(alias))

        rows = [
            (int(body_id), str(name), body_type, aliases.get(int(body_id), []))
            for body_id, name, body_type in conn.execute(
                "SELECT id, name_tr, type FROM water_bodies ORDER BY id"
            ).fetchall()
        ]
        entries = entries_with_aliases(rows)
        for entry in entries:
            entry["key"] = str(entry["key"]).removeprefix("wb:")
        body_index = build_variants(entries)

        paper_bodies: dict[str, list[int]] = defaultdict(list)
        if _has_table(conn, "paper_water_body"):
            for paper_id, body_id in conn.execute(
                "SELECT paper_id, water_body_id FROM paper_water_body"
                " ORDER BY paper_id, water_body_id"
            ):
                paper_bodies[str(paper_id)].append(int(body_id))
        frozen_links = {pid: tuple(dict.fromkeys(bids)) for pid, bids in paper_bodies.items()}

        oai_to_paper_id: dict[str, str] = {}
        if _has_table(conn, "articles"):
            for oai_id, art_id in conn.execute(
                "SELECT oai_identifier, id FROM articles WHERE oai_identifier IS NOT NULL"
            ):
                oai_to_paper_id[str(oai_id)] = str(art_id)
    finally:
        conn.close()
    return body_index, frozen_links, oai_to_paper_id


def _sha256_file(path: Path) -> str:
    """Compute a streaming SHA-256 hex digest without buffering the whole file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def build_cache_from_backbone(
    *,
    pages_parquet: Path,
    backbone_gz: Path,
    cache_path: Path,
    batch_size: int = 1_000,
) -> dict:
    """Populate a bounded DiskTaxonCache JSONL by streaming pages and GBIF Backbone TSV."""
    candidate_keys: set[str] = {tr_fold(canonical) for canonical, _ in VERNACULAR_TAXA.values()}
    for pq_file in iter_page_parquet_files(pages_parquet):
        pf = pq.ParquetFile(pq_file)
        for batch in pf.iter_batches(batch_size=batch_size, columns=["text"]):
            for row in batch.to_pylist():
                for cand in extract_candidates(str(row.get("text") or "")):
                    key = tr_fold(cand["query_name"])
                    if key not in candidate_keys:
                        if len(candidate_keys) >= MAX_BACKBONE_CANDIDATES:
                            raise ValueError("backbone candidate capacity exceeded")
                        candidate_keys.add(key)

    candidate_count = len(candidate_keys)
    matched: dict[str, tuple[int, int, dict]] = {}
    with gzip.open(backbone_gz, "rt", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 20:
                continue
            status = cols[4]
            rank_raw = cols[5]
            if status not in {"ACCEPTED", "SYNONYM"}:
                continue
            if rank_raw not in {"SPECIES", "SUBSPECIES", "VARIETY"}:
                continue
            canonical = cols[19].strip()
            if not canonical or canonical == "\\N":
                continue
            key = tr_fold(canonical)
            if key not in candidate_keys:
                continue
            try:
                usage_key = int(cols[0])
            except ValueError:
                continue
            sci_raw = cols[18].strip()
            scientific_name = sci_raw if sci_raw and sci_raw != "\\N" else canonical
            record = {
                "taxon_id": f"gbif:{usage_key}",
                "canonical_name": canonical,
                "scientific_name": scientific_name,
                "rank": rank_raw.lower(),
                "match_type": "EXACT",
                "taxonomic_status": status,
                "source": "gbif-backbone",
            }
            priority = 0 if status == "ACCEPTED" else 1
            existing = matched.get(key)
            if existing is None:
                if len(matched) >= MAX_CACHE_ENTRIES:
                    raise ValueError("taxon cache capacity exceeded")
                matched[key] = (priority, usage_key, record)
            elif (priority, usage_key) < (existing[0], existing[1]):
                matched[key] = (priority, usage_key, record)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_name(cache_path.name + ".tmp")
    accepted_taxa_count = 0
    synonym_taxa_count = 0
    with tmp_path.open("w", encoding="utf-8") as out_f:
        for key in sorted(matched):
            _, _, record = matched[key]
            if record["taxonomic_status"] == "ACCEPTED":
                accepted_taxa_count += 1
            else:
                synonym_taxa_count += 1
            out_f.write(json.dumps({"key": key, "record": record}, ensure_ascii=False) + "\n")
    tmp_path.replace(cache_path)

    return {
        "candidate_count": candidate_count,
        "matched_taxa_count": len(matched),
        "accepted_taxa_count": accepted_taxa_count,
        "synonym_taxa_count": synonym_taxa_count,
        "peak_rss_mb": _peak_rss_mb(),
        "cache_sha256": _sha256_file(cache_path),
    }


def run_extract_mentions_cmd(
    *,
    db_path: Path,
    pages_parquet: Path,
    cache_dir: Path,
    output_dir: Path,
    offline: bool = False,
    batch_size: int = 1_000,
    resolver: Callable[[str], dict | None] | None = None,
) -> dict:
    """Stream pages Parquet to extract taxon mentions and report peak RSS."""
    body_index, paper_bodies, oai_to_paper_id = _load_db_context(db_path)
    output_parquet = output_dir / "taxon-mentions.parquet"
    quarantine_jsonl = output_dir / "taxon-mentions-quarantine.jsonl"
    manifest_path = output_dir / "taxon-mentions.manifest.json"
    cache_path = cache_dir / "taxon-cache.jsonl"
    is_read_only = offline and resolver is None

    def _run_with_resolver(fn: Callable[[str], dict | None]) -> dict:
        cache = DiskTaxonCache(cache_path, resolver=fn, read_only=is_read_only)
        return stream_parquet_mentions(
            pages_parquet,
            output_parquet,
            quarantine_jsonl,
            manifest_path,
            cache=cache,
            body_index=body_index,
            paper_bodies_by_paper=paper_bodies,
            oai_to_paper_id=oai_to_paper_id,
            batch_size=batch_size,
        )

    if resolver is not None:
        manifest = _run_with_resolver(resolver)
    elif offline:
        manifest = _run_with_resolver(lambda _name: None)
    else:
        with httpx.Client(
            timeout=15.0,
            headers={"User-Agent": "HydroIndex-taxon-mentions/1.0 (scientific research)"},
        ) as client:
            manifest = _run_with_resolver(lambda name: gbif_match(client, name))

    manifest["peak_rss_mb"] = _peak_rss_mb()
    tmp_manifest = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp_manifest.replace(manifest_path)
    return manifest


def _allocate_strata_quotas(
    counts: Counter[tuple[str, str]], target: int
) -> dict[tuple[str, str], int]:
    """Allocate integer sample quotas proportionally across strata using largest remainder."""
    total = sum(counts.values())
    if total == 0 or target <= 0:
        return {}
    capped = min(target, total)
    raw = {k: (v * capped) / total for k, v in counts.items()}
    quotas = {k: int(val) for k, val in raw.items()}
    remaining = capped - sum(quotas.values())
    if remaining > 0:
        order = sorted(
            counts.keys(),
            key=lambda k: (-(raw[k] - quotas[k]), k),
        )
        for key in order[:remaining]:
            quotas[key] += 1
    return {k: v for k, v in quotas.items() if v > 0}


def sample_calibration_rows(
    mentions_parquet: Path,
    output_jsonl: Path,
    *,
    count: int = DEFAULT_SAMPLE_COUNT,
    seed: int = DEFAULT_SAMPLE_SEED,
    batch_size: int = 1_000,
) -> dict:
    """Draw a deterministic stratified sample from taxon-mentions.parquet in O(count) RAM."""
    pf = pq.ParquetFile(mentions_parquet)
    strata_counts: Counter[tuple[str, str]] = Counter()
    for batch in pf.iter_batches(batch_size=batch_size, columns=["mention_type", "habitat_zone"]):
        for row in batch.to_pylist():
            key = (
                str(row.get("mention_type") or "unknown"),
                str(row.get("habitat_zone") or "unproven"),
            )
            strata_counts[key] += 1

    quotas = _allocate_strata_quotas(strata_counts, count)
    rng = random.Random(seed)
    reservoirs: dict[tuple[str, str], list[dict]] = {k: [] for k in quotas}
    seen_per_stratum: Counter[tuple[str, str]] = Counter()

    if quotas:
        for batch in pf.iter_batches(batch_size=batch_size):
            for row in batch.to_pylist():
                key = (
                    str(row.get("mention_type") or "unknown"),
                    str(row.get("habitat_zone") or "unproven"),
                )
                cap = quotas.get(key, 0)
                if cap <= 0:
                    continue
                seen_per_stratum[key] += 1
                idx = seen_per_stratum[key]
                buf = reservoirs[key]
                if len(buf) < cap:
                    buf.append(row)
                else:
                    swap = rng.randrange(idx)
                    if swap < cap:
                        buf[swap] = row

    selected: list[dict] = []
    for buf in reservoirs.values():
        selected.extend(buf)
    selected.sort(
        key=lambda r: (
            str(r.get("paper_id") or ""),
            int(r.get("page_no") or 0),
            str(r.get("mention_id") or ""),
        )
    )

    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_jsonl.with_name(output_jsonl.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for row in selected:
            payload = {
                "mention_id": row.get("mention_id"),
                "paper_id": row.get("paper_id"),
                "page_no": row.get("page_no"),
                "water_body_id": row.get("water_body_id"),
                "link_scope": row.get("link_scope"),
                "taxon_id": row.get("taxon_id"),
                "matched_name": row.get("matched_name"),
                "mention_type": row.get("mention_type"),
                "habitat_zone": row.get("habitat_zone"),
                "quote_span": row.get("quote_span"),
                "extraction_method": row.get("extraction_method"),
                "verdict": "",
                "reviewer_note": "",
            }
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(output_jsonl)
    return {
        "total_rows": sum(strata_counts.values()),
        "sampled_rows": len(selected),
        "strata": len(quotas),
        "seed": seed,
    }


def score_calibration_file(
    labeled_jsonl: Path,
    *,
    min_precision: float = CALIBRATION_PRECISION_GATE,
) -> dict:
    """Compute calibration precision and fail if unlabeled rows or FP rate exceed gate."""
    tp = 0
    fp = 0
    skip = 0
    unlabeled = 0
    fp_by_mention: Counter[str] = Counter()
    fp_by_zone: Counter[str] = Counter()

    for line in labeled_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        verdict = str(row.get("verdict") or "").strip().lower()
        if verdict == "tp":
            tp += 1
        elif verdict == "fp":
            fp += 1
            fp_by_mention[str(row.get("mention_type") or "unknown")] += 1
            fp_by_zone[str(row.get("habitat_zone") or "unproven")] += 1
        elif verdict == "skip":
            skip += 1
        else:
            unlabeled += 1

    evaluated = tp + fp
    precision = round(tp / evaluated, 4) if evaluated > 0 else 0.0
    passed = unlabeled == 0 and evaluated > 0 and precision >= min_precision
    return {
        "tp": tp,
        "fp": fp,
        "skip": skip,
        "unlabeled": unlabeled,
        "precision": precision,
        "min_precision": min_precision,
        "passed": passed,
        "fp_by_mention_type": dict(sorted(fp_by_mention.items())),
        "fp_by_habitat_zone": dict(sorted(fp_by_zone.items())),
    }


def _resolve_page_water_body(
    *,
    page_text: str,
    body_index: VariantIndex,
    paper_body_ids: tuple[int, ...],
) -> str | None:
    """Determine a confident single water_body_id for page-level feature/trait extraction."""
    hits = find_mentions(page_text, body_index, fuzzy=False)
    folded = tr_fold(page_text)
    page_bodies = sorted(
        {
            str(h["body_key"]).removeprefix("wb:")
            for h in hits
            if is_linkable(h, folded=folded, is_sea=False)
        }
    )
    if len(page_bodies) == 1:
        return page_bodies[0]
    if len(paper_body_ids) == 1:
        return str(paper_body_ids[0])
    return None


def run_extract_traits_cmd(
    *,
    db_path: Path,
    pages_parquet: Path,
    output_dir: Path,
    water_body_id: str | None = None,
    batch_size: int = 1_000,
) -> dict:
    """Stream page Parquet (file or directory) to populate PH.7 review queues."""
    body_index, paper_bodies, oai_to_paper_id = _load_db_context(db_path)
    seen_features: set[str] = set()
    seen_traits: set[str] = set()
    features: list[dict] = []
    traits: list[dict] = []

    for pq_file in iter_page_parquet_files(pages_parquet):
        pf = pq.ParquetFile(pq_file)
        id_col = resolve_page_id_column(pf, pq_file)
        for batch in pf.iter_batches(batch_size=batch_size, columns=[id_col, "page_no", "text"]):
            for row in batch.to_pylist():
                raw_id = str(row[id_col])
                pid = oai_to_paper_id.get(raw_id, raw_id) if id_col == "article_id" else raw_id
                page_no = int(row["page_no"] or 0)
                text = str(row.get("text") or "")
                page_feats = extract_habitat_features(
                    paper_id=pid, page_no=page_no, page_text=text, water_body_id=None
                )
                page_traits = extract_lake_traits(
                    paper_id=pid, page_no=page_no, page_text=text, water_body_id=None
                )
                if not page_feats and not page_traits:
                    continue
                p_bodies = paper_bodies.get(pid, ())
                target_id = _resolve_page_water_body(
                    page_text=text, body_index=body_index, paper_body_ids=p_bodies
                )
                if not target_id:
                    continue
                if water_body_id and str(target_id) != str(water_body_id):
                    continue
                for feat in page_feats:
                    feat["water_body_id"] = str(target_id)
                    fid = feat["feature_id"]
                    if fid not in seen_features:
                        if len(features) >= MAX_QUEUE_RECORDS:
                            raise ValueError("review queue capacity exceeded")
                        seen_features.add(fid)
                        features.append(feat)
                for trait in page_traits:
                    trait["water_body_id"] = str(target_id)
                    tid = trait["trait_id"]
                    if tid not in seen_traits:
                        if len(traits) >= MAX_QUEUE_RECORDS:
                            raise ValueError("review queue capacity exceeded")
                        seen_traits.add(tid)
                        traits.append(trait)

    features.sort(
        key=lambda r: (str(r["water_body_id"]), r["feature_key"], r["paper_id"], r["page_no"])
    )
    traits.sort(
        key=lambda r: (str(r["water_body_id"]), r["trait_key"], r["paper_id"], r["page_no"])
    )

    feat_manifest = write_review_queue(
        features,
        output_dir / "features-queue.jsonl",
        output_dir / "features-queue.manifest.json",
    )
    trait_manifest = write_review_queue(
        traits,
        output_dir / "traits-queue.jsonl",
        output_dir / "traits-queue.manifest.json",
    )
    return {
        "features_queued": feat_manifest["record_count"],
        "traits_queued": trait_manifest["record_count"],
        "peak_rss_mb": _peak_rss_mb(),
    }


def run_backfill_species_cmd(
    *,
    db_path: Path,
    pages_parquet: Path,
    cache_dir: Path,
    output_jsonl: Path,
    manifest_path: Path,
    body_ids: str = "1,4,17",
    offline: bool = False,
    resolver: Callable[[str], dict | None] | None = None,
    batch_size: int = 1_000,
) -> dict:
    """Run the Layer 1 paper-species backfill (candidates only; DB stays ro)."""
    flagship_ids = frozenset(int(part.strip()) for part in body_ids.split(",") if part.strip())
    if not flagship_ids:
        raise ValueError("at least one flagship body id is required")
    body_index, paper_bodies, oai_to_paper_id = _load_db_context(db_path)
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    try:
        species_ids = load_species_ids(conn) if _has_table(conn, "species") else {}
    finally:
        conn.close()
    cache_path = cache_dir / "taxon-cache.jsonl"
    is_read_only = offline and resolver is None

    def _run(fn: Callable[[str], dict | None]) -> dict:
        cache = DiskTaxonCache(cache_path, resolver=fn, read_only=is_read_only)
        return stream_species_backfill(
            pages_parquet,
            cache=cache,
            body_index=body_index,
            paper_bodies_by_paper=paper_bodies,
            oai_to_paper_id=oai_to_paper_id,
            flagship_body_ids=flagship_ids,
            species_id_by_key=species_ids,
            output_jsonl=output_jsonl,
            manifest_path=manifest_path,
            batch_size=batch_size,
        )

    if resolver is not None:
        manifest = _run(resolver)
    elif offline:
        manifest = _run(lambda _name: None)
    else:
        with httpx.Client(
            timeout=15.0,
            headers={"User-Agent": "HydroIndex-taxon-mentions/1.0 (scientific research)"},
        ) as client:
            manifest = _run(lambda name: gbif_match(client, name))
    manifest["peak_rss_mb"] = _peak_rss_mb()
    return manifest


def apply_human_review(
    *,
    queue_jsonl: Path,
    verdicts_jsonl: Path,
    kind: str,
    output_jsonl: Path,
    manifest_path: Path,
) -> dict:
    """Merge human verdicts and publish strictly verified features or traits."""
    id_field = "feature_id" if kind == "feature" else "trait_id"
    gate_fn = is_publishable_feature if kind == "feature" else is_scene_active_trait

    verdicts: dict[str, dict] = {}
    for line in verdicts_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        rec_id = str(row.get(id_field) or row.get("id") or "").strip()
        if rec_id:
            verdicts[rec_id] = row

    accepted: list[dict] = []
    rejected_or_unverified = 0
    for line in queue_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        rec_id = str(record.get(id_field) or "")
        if rec_id in verdicts:
            verdict = verdicts[rec_id]
            record["review_status"] = verdict.get("review_status", record.get("review_status"))
            if verdict.get("reviewer"):
                record["reviewer"] = verdict["reviewer"]
            if verdict.get("note"):
                record["reviewer_note"] = verdict["note"]
        if gate_fn(record):
            accepted.append(record)
        else:
            rejected_or_unverified += 1

    manifest = write_review_queue(accepted, output_jsonl, manifest_path)
    return {
        "kind": kind,
        "published_count": manifest["record_count"],
        "excluded_count": rejected_or_unverified,
        "output_sha256": manifest["output_sha256"],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_bb = sub.add_parser(
        "build-cache-backbone", help="Build taxon-cache.jsonl from pages Parquet and GBIF Backbone"
    )
    p_bb.add_argument("--pages-parquet", required=True, type=Path)
    p_bb.add_argument("--backbone-gz", required=True, type=Path)
    p_bb.add_argument("--cache-path", required=True, type=Path)
    p_bb.add_argument("--batch-size", type=int, default=1_000)

    p_ext = sub.add_parser(
        "extract-mentions", help="Stream pages Parquet to taxon-mentions.parquet"
    )
    p_ext.add_argument("--db", required=True, type=Path)
    p_ext.add_argument("--pages-parquet", required=True, type=Path)
    p_ext.add_argument("--cache-dir", required=True, type=Path)
    p_ext.add_argument("--output-dir", required=True, type=Path)
    p_ext.add_argument("--offline", action="store_true")
    p_ext.add_argument("--batch-size", type=int, default=1_000)

    p_smp = sub.add_parser("sample-calibration", help="Draw stratified calibration sample")
    p_smp.add_argument("--mentions-parquet", required=True, type=Path)
    p_smp.add_argument("--output-jsonl", required=True, type=Path)
    p_smp.add_argument("--count", type=int, default=DEFAULT_SAMPLE_COUNT)
    p_smp.add_argument("--seed", type=int, default=DEFAULT_SAMPLE_SEED)
    p_smp.add_argument("--batch-size", type=int, default=1_000)

    p_scr = sub.add_parser("score-calibration", help="Score labeled calibration JSONL against gate")
    p_scr.add_argument("--labeled-jsonl", required=True, type=Path)
    p_scr.add_argument("--min-precision", type=float, default=CALIBRATION_PRECISION_GATE)

    p_trt = sub.add_parser("extract-traits", help="Extract PH.7 habitat features and traits")
    p_trt.add_argument("--db", required=True, type=Path)
    p_trt.add_argument("--pages-parquet", required=True, type=Path)
    p_trt.add_argument("--output-dir", required=True, type=Path)
    p_trt.add_argument("--water-body-id", default=None)
    p_trt.add_argument("--batch-size", type=int, default=1_000)

    p_bf = sub.add_parser(
        "backfill-paper-species",
        help="Layer 1 paper-species backfill candidates for flagship bodies (DB read-only)",
    )
    p_bf.add_argument("--db", required=True, type=Path)
    p_bf.add_argument("--pages-parquet", required=True, type=Path)
    p_bf.add_argument("--cache-dir", required=True, type=Path)
    p_bf.add_argument("--output-jsonl", required=True, type=Path)
    p_bf.add_argument("--manifest", required=True, type=Path)
    p_bf.add_argument("--body-ids", default="1,4,17")
    p_bf.add_argument("--offline", action="store_true")
    p_bf.add_argument("--batch-size", type=int, default=1_000)

    p_rev = sub.add_parser(
        "apply-review", help="Publish strictly human_verified feature/trait rows"
    )
    p_rev.add_argument("--queue-jsonl", required=True, type=Path)
    p_rev.add_argument("--verdicts-jsonl", required=True, type=Path)
    p_rev.add_argument("--kind", choices=("feature", "trait"), required=True)
    p_rev.add_argument("--output-jsonl", required=True, type=Path)
    p_rev.add_argument("--manifest", required=True, type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning an integer exit code."""
    args = _build_parser().parse_args(argv)
    if args.command == "build-cache-backbone":
        res = build_cache_from_backbone(
            pages_parquet=args.pages_parquet,
            backbone_gz=args.backbone_gz,
            cache_path=args.cache_path,
            batch_size=args.batch_size,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if args.command == "extract-mentions":
        res = run_extract_mentions_cmd(
            db_path=args.db,
            pages_parquet=args.pages_parquet,
            cache_dir=args.cache_dir,
            output_dir=args.output_dir,
            offline=args.offline,
            batch_size=args.batch_size,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if args.command == "sample-calibration":
        res = sample_calibration_rows(
            args.mentions_parquet,
            args.output_jsonl,
            count=args.count,
            seed=args.seed,
            batch_size=args.batch_size,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if args.command == "score-calibration":
        res = score_calibration_file(args.labeled_jsonl, min_precision=args.min_precision)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["passed"] else 2
    if args.command == "extract-traits":
        res = run_extract_traits_cmd(
            db_path=args.db,
            pages_parquet=args.pages_parquet,
            output_dir=args.output_dir,
            water_body_id=args.water_body_id,
            batch_size=args.batch_size,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if args.command == "backfill-paper-species":
        res = run_backfill_species_cmd(
            db_path=args.db,
            pages_parquet=args.pages_parquet,
            cache_dir=args.cache_dir,
            output_jsonl=args.output_jsonl,
            manifest_path=args.manifest,
            body_ids=args.body_ids,
            offline=args.offline,
            batch_size=args.batch_size,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0
    res = apply_human_review(
        queue_jsonl=args.queue_jsonl,
        verdicts_jsonl=args.verdicts_jsonl,
        kind=args.kind,
        output_jsonl=args.output_jsonl,
        manifest_path=args.manifest,
    )
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
