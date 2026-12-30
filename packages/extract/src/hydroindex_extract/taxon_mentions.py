"""Deterministic, streaming taxon-mention extractor with evidence chains (Faz H, PH.4).

Extracts candidate binomial names and curated Turkish vernaculars from page text,
resolves them through a bounded disk cache rejecting author/place false positives
and higher-rank guesses, classifies mention types and habitat zones within a fixed
context window, and validates every record through ``taxon_mention_gate``.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from hydroindex_core.match import VariantIndex, find_mentions, is_linkable
from hydroindex_core.tr_fold import tr_fold
from hydroindex_ecology.gates import taxon_mention_gate
from hydroindex_ecology.model import TaxonMention

from hydroindex_extract.taxonomy import is_plausible_taxon_name

EXTRACTOR_VERSION = "taxon-mentions-v1"
CONTEXT_WINDOW_CHARS = 180
MAX_CACHE_ENTRIES = 100_000
POLITE_DELAY_SECONDS = 2.0
FLUSH_ROWS = 5_000

# Global rule: standard Latin binomial pattern (Genus species), excluding digits.
_BINOMIAL_RE = re.compile(r"\b([A-Z][a-z]{2,})\s+([a-z]{3,})\b")

# Global rule: common non-taxon capitalized English/title two-word pairs to skip early.
_BINOMIAL_STOP_FIRST = frozenset(
    {
        "Lake",
        "Eastern",
        "Western",
        "Northern",
        "Southern",
        "Turkey",
        "Turkish",
        "Higher",
        "Table",
        "Figure",
        "Journal",
        "Bulletin",
        "Van",
    }
)

# Taxon-family rule (Van/Turkish inland fauna): curated public-domain common names.
# Ambiguous single words require biological/aquatic context in the surrounding window.
_AQUATIC_BIOLOGY_CUES = (
    "gol",
    "golu",
    "su ",
    "suyu",
    "baligi",
    "balik",
    "tur",
    "turu",
    "endemik",
    "ureme",
    "goc",
    "pelajik",
    "kiyi",
    "habitat",
    "alburnus",
    "cyprinus",
)
_CULINARY_REJECTIONS = ("izgara", "lokanta", "restoran", "tava", "pisir", "yemek", "tarif")
VERNACULAR_TAXA: dict[str, tuple[str, bool]] = {
    "inci kefali": ("Alburnus tarichi", False),
    "van baligi": ("Alburnus tarichi", False),
    "tarek": ("Alburnus tarichi", True),
    "sazan": ("Cyprinus carpio", True),
    "kefal": ("Alburnus tarichi", True),
}

# Global rule: mention-type keywords evaluated in strict precedence so negative
# and laboratory statements never leak as live in-lake presence.
_MENTION_TYPE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "absence",
        (
            "bulunmamaktadir",
            "bulunmamistir",
            "rastlanmamistir",
            "gorulmemistir",
            "saptanmamistir",
            "not found",
            "absent",
            "no longer present",
        ),
    ),
    (
        "laboratory",
        (
            "laboratuvar",
            "in vitro",
            "akvaryum kosul",
            "deney tank",
            "laboratory condition",
        ),
    ),
    (
        "introduced",
        (
            "asilama",
            "stoklama",
            "sonradan birak",
            "istilaci",
            "introduced",
            "stocked",
        ),
    ),
    (
        "historical",
        (
            "tarihsel kayit",
            "1950 oncesi",
            "gecmiste bildiril",
            "historical record",
            "formerly recorded",
        ),
    ),
)

# Global rule: habitat-zone cues; defaults to unproven when no explicit cue matches.
_ZONE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("benthic", ("bentik", "benthic", "dip sediment", "tabaninda", "sediment")),
    ("littoral", ("littoral", "kiyi seridi", "sazlik", "sig kiyi", "kiyi habitat")),
    ("pelagic", ("pelajik", "pelagic", "acik su", "acik sular", "orta kesim")),
    ("surface", ("yuzey suy", "yuzey sular", "su yuzeyi", "surface water")),
    ("shore_air", ("adalar", "kiyi kayalik", "ureme koloni", "kus ", "marti", "shoreline")),
)


def _normalize_whitespace(text: str) -> str:
    """Collapse non-breaking and repeated whitespace without altering punctuation."""
    return re.sub(r"[ \t\u00a0]+", " ", text or "").strip()


def _window(text: str, start: int, end: int, radius: int = CONTEXT_WINDOW_CHARS) -> str:
    """Return a bounded verbatim excerpt centered around a match span."""
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    return text[lo:hi].strip()


def classify_mention_type(context_quote: str) -> str:
    """Classify mention type deterministically from the context window."""
    folded = tr_fold(context_quote)
    for mention_type, cues in _MENTION_TYPE_RULES:
        if any(cue in folded for cue in cues):
            return mention_type
    return "presence"


def classify_habitat_zone(context_quote: str) -> tuple[str, str | None]:
    """Return (habitat_zone, zone_quote) or ('unproven', None) without guessing."""
    folded = tr_fold(context_quote)
    for zone, cues in _ZONE_RULES:
        for cue in cues:
            if cue in folded:
                return zone, context_quote
    return "unproven", None


def extract_candidates(page_text: str) -> list[dict]:
    """Extract candidate scientific and curated vernacular mentions from page text."""
    normalized = _normalize_whitespace(page_text)
    if not normalized:
        return []

    candidates: list[dict] = []
    seen_spans: set[tuple[int, int, str]] = set()

    for match in _BINOMIAL_RE.finditer(normalized):
        genus, species = match.group(1), match.group(2)
        if genus in _BINOMIAL_STOP_FIRST:
            continue
        query_name = f"{genus} {species}"
        if not is_plausible_taxon_name(query_name):
            continue
        quote = _window(normalized, match.start(), match.end())
        key = (match.start(), match.end(), query_name)
        seen_spans.add(key)
        candidates.append(
            {
                "query_name": query_name,
                "surface_form": match.group(0),
                "context_quote": quote,
                "start": match.start(),
            }
        )

    folded_full = tr_fold(normalized)
    for phrase, (canonical, requires_cue) in VERNACULAR_TAXA.items():
        if phrase not in folded_full:
            continue
        for match in re.finditer(rf"(?<!\w){re.escape(phrase)}(?!\w)", folded_full):
            quote = _window(normalized, match.start(), match.end())
            folded_quote = tr_fold(quote)
            if any(bad in folded_quote for bad in _CULINARY_REJECTIONS):
                continue
            if requires_cue and not any(cue in folded_quote for cue in _AQUATIC_BIOLOGY_CUES):
                continue
            key = (match.start(), match.end(), canonical)
            if key in seen_spans:
                continue
            seen_spans.add(key)
            candidates.append(
                {
                    "query_name": canonical,
                    "surface_form": phrase,
                    "context_quote": quote,
                    "start": match.start(),
                }
            )

    candidates.sort(key=lambda item: (item["start"], item["query_name"]))
    return candidates


class DiskTaxonCache:
    """Bounded disk-backed cache for resolved taxonomic names.

    Raises ValueError if unique entries exceed ``max_entries`` rather than
    growing memory without bound.
    """

    def __init__(
        self,
        cache_path: Path,
        *,
        resolver: Callable[[str], dict | None],
        max_entries: int = MAX_CACHE_ENTRIES,
        delay_seconds: float = POLITE_DELAY_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
        read_only: bool = False,
    ) -> None:
        if delay_seconds < POLITE_DELAY_SECONDS:
            raise ValueError("delay_seconds must be at least 2.0 seconds")
        self.cache_path = cache_path
        self._resolver = resolver
        self.max_entries = max_entries
        self.delay_seconds = delay_seconds
        self._sleep = sleep
        self.read_only = read_only
        self._entries: dict[str, dict | None] = {}
        self._made_live_call = False
        self._load()

    def _load(self) -> None:
        if not self.cache_path.is_file():
            return
        for line in self.cache_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if len(self._entries) >= self.max_entries and row["key"] not in self._entries:
                raise ValueError("taxon cache capacity exceeded")
            self._entries[row["key"]] = row["record"]

    def _append(self, key: str, record: dict | None) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self.cache_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"key": key, "record": record}, ensure_ascii=False) + "\n")

    def resolve(self, name: str) -> dict | None:
        """Resolve a candidate name through filters, disk cache, and polite resolver."""
        cleaned = _normalize_whitespace(name)
        if not is_plausible_taxon_name(cleaned):
            return None
        key = tr_fold(cleaned)
        if key in self._entries:
            return self._entries[key]
        if self.read_only:
            return None
        if len(self._entries) >= self.max_entries:
            raise ValueError("taxon cache capacity exceeded")

        if self._made_live_call:
            self._sleep(self.delay_seconds)
        self._made_live_call = True

        raw = self._resolver(cleaned)
        record = self._validate_resolved(raw)
        self._entries[key] = record
        self._append(key, record)
        return record

    @staticmethod
    def _validate_resolved(record: dict | None) -> dict | None:
        if not record:
            return None
        if record.get("match_type") != "EXACT":
            return None
        rank = (record.get("rank") or "").lower()
        if not rank or rank == "kingdom":
            return None
        return record


def extract_page_mentions(
    *,
    paper_id: str,
    page_no: int,
    page_text: str,
    cache: DiskTaxonCache,
    body_index: VariantIndex | None = None,
    paper_body_ids: tuple[int, ...] = (),
) -> tuple[list[dict], list[dict]]:
    """Extract and gate taxon mentions from one page of article text.

    Args:
        paper_id: Article identifier.
        page_no: 1-based page number.
        page_text: Extracted page text.
        cache: Bounded taxonomic resolution cache.
        body_index: Optional water-body variant index for same-page linking.
        paper_body_ids: Fallback paper-level water-body IDs (lower confidence).

    Returns:
        Tuple of ``(accepted_dicts, quarantined_dicts)``.
    """
    candidates = extract_candidates(page_text)
    if not candidates:
        return [], []

    resolved_candidates: list[tuple[int, dict, dict]] = []
    for idx, cand in enumerate(candidates):
        resolved = cache.resolve(cand["query_name"])
        if resolved is not None:
            resolved_candidates.append((idx, cand, resolved))
    if not resolved_candidates:
        return [], []

    page_bodies: list[str] = []
    if body_index is not None:
        cleaned_page = _normalize_whitespace(page_text)
        folded_page = tr_fold(cleaned_page)
        hits = find_mentions(cleaned_page, body_index, fuzzy=False)
        page_bodies = sorted(
            {
                str(hit["body_key"])
                for hit in hits
                if is_linkable(hit, folded=folded_page, is_sea=False)
            }
        )

    fallback_body_id = str(paper_body_ids[0]) if paper_body_ids else None
    fallback_scope = "same_paper" if fallback_body_id else None

    accepted: list[dict] = []
    quarantined: list[dict] = []
    seen_page_taxa: set[tuple[str | None, str]] = set()
    valid_page = int(page_no) if page_no and int(page_no) > 0 else None
    for idx, cand, resolved in resolved_candidates:
        quote = cand["context_quote"]
        mention_type = classify_mention_type(quote)
        dedupe_key = (resolved.get("taxon_id"), mention_type)
        if dedupe_key in seen_page_taxa:
            continue
        seen_page_taxa.add(dedupe_key)

        if len(page_bodies) == 1:
            target_body_id = page_bodies[0]
            link_scope: str | None = "same_page"
        elif len(page_bodies) > 1 and body_index is not None:
            folded_quote = tr_fold(quote)
            local_hits = find_mentions(quote, body_index, fuzzy=False)
            local_bodies = sorted(
                {
                    str(hit["body_key"])
                    for hit in local_hits
                    if is_linkable(hit, folded=folded_quote, is_sea=False)
                }
            )
            if len(local_bodies) == 1:
                target_body_id = local_bodies[0]
                link_scope = "same_page"
            else:
                target_body_id = None
                link_scope = None
        else:
            target_body_id = fallback_body_id
            link_scope = fallback_scope

        habitat_zone, zone_quote = classify_habitat_zone(quote)
        mention_id = hashlib.sha256(
            f"{paper_id}:{page_no}:{idx}:{resolved['taxon_id']}:{quote}".encode()
        ).hexdigest()[:16]
        record = TaxonMention(
            source_id=f"paper:{paper_id}",
            method=EXTRACTOR_VERSION,
            license_id="DergiPark-OAI-harvest",
            attribution_text=f"paper:{paper_id} p.{page_no}",
            review_status="machine_checked",
            evidence_quote=quote,
            paper_id=str(paper_id),
            page_no=valid_page,
            quote_span=quote,
            extraction_method=EXTRACTOR_VERSION,
            mention_id=mention_id,
            taxon_name=cand["surface_form"],
            match_type="exact_name",
            matched_name=resolved.get("canonical_name") or resolved.get("scientific_name"),
            rank=resolved.get("rank"),
            taxonomic_status=resolved.get("taxonomic_status"),
            context_quote=quote,
            water_body_id=target_body_id,
            mention_type=mention_type,
            habitat_zone=habitat_zone,
            zone_quote=zone_quote,
            link_scope=link_scope,
            taxon_id=resolved.get("taxon_id"),
        )
        issues = taxon_mention_gate(record)
        payload = asdict(record)
        if issues:
            quarantined.append({"record": payload, "issues": list(issues)})
        else:
            accepted.append(payload)

    return accepted, quarantined


def _sha256_file(path: Path) -> str:
    """Return a streaming SHA-256 digest without loading the file into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def iter_page_parquet_files(path: Path) -> list[Path]:
    """Resolve a single page Parquet file or a sorted directory of Parquet shards."""
    if path.is_dir():
        files = sorted(path.glob("*.parquet"))
        if not files:
            raise FileNotFoundError(f"no parquet files found in directory: {path}")
        return files
    if path.is_file():
        return [path]
    raise FileNotFoundError(f"pages parquet not found: {path}")


def resolve_page_id_column(pf: pq.ParquetFile, pq_file: Path) -> str:
    """Return the article identifier column name (``paper_id`` or ``article_id``)."""
    col_names = set(pf.schema_arrow.names)
    if "paper_id" in col_names:
        return "paper_id"
    if "article_id" in col_names:
        return "article_id"
    raise ValueError(f"parquet {pq_file} missing paper_id or article_id column")


def stream_parquet_mentions(
    input_parquet: Path,
    output_parquet: Path,
    quarantine_jsonl: Path,
    manifest_path: Path,
    *,
    cache: DiskTaxonCache,
    body_index: VariantIndex | None = None,
    paper_bodies_by_paper: Mapping[str, tuple[int, ...]] | None = None,
    oai_to_paper_id: Mapping[str, str] | None = None,
    batch_size: int = 1_000,
) -> dict:
    """Stream page rows from Parquet (file or directory), extract mentions, write atomic outputs."""
    body_map = paper_bodies_by_paper or {}
    oai_map = oai_to_paper_id or {}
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

    output_parquet.parent.mkdir(parents=True, exist_ok=True)
    quarantine_jsonl.parent.mkdir(parents=True, exist_ok=True)
    tmp_parquet = output_parquet.with_name(output_parquet.name + ".tmp")
    tmp_q = quarantine_jsonl.with_name(quarantine_jsonl.name + ".tmp")

    buffer: list[dict] = []
    accepted_count = 0
    quarantined_count = 0

    def _flush(writer: pq.ParquetWriter, rows_to_write: list[dict]) -> None:
        if not rows_to_write:
            return
        projected = [{field.name: r.get(field.name) for field in schema} for r in rows_to_write]
        writer.write_table(pa.Table.from_pylist(projected, schema=schema))
        rows_to_write.clear()

    writer = pq.ParquetWriter(tmp_parquet, schema)
    try:
        with tmp_q.open("w", encoding="utf-8") as q_handle:
            for pq_file in iter_page_parquet_files(input_parquet):
                pf = pq.ParquetFile(pq_file)
                id_col = resolve_page_id_column(pf, pq_file)
                for batch in pf.iter_batches(
                    batch_size=batch_size, columns=[id_col, "page_no", "text"]
                ):
                    for row in batch.to_pylist():
                        raw_id = str(row[id_col])
                        pid = oai_map.get(raw_id, raw_id) if id_col == "article_id" else raw_id
                        accepted, quarantined = extract_page_mentions(
                            paper_id=pid,
                            page_no=int(row["page_no"] or 0),
                            page_text=str(row.get("text") or ""),
                            cache=cache,
                            body_index=body_index,
                            paper_body_ids=body_map.get(pid, ()),
                        )
                        if accepted:
                            accepted_count += len(accepted)
                            buffer.extend(accepted)
                            if len(buffer) >= FLUSH_ROWS:
                                _flush(writer, buffer)
                        for q in quarantined:
                            quarantined_count += 1
                            q_handle.write(json.dumps(q, ensure_ascii=False, sort_keys=True) + "\n")
        _flush(writer, buffer)
    finally:
        writer.close()

    tmp_parquet.replace(output_parquet)
    tmp_q.replace(quarantine_jsonl)

    parquet_sha = _sha256_file(output_parquet)
    manifest = {
        "schema": "hydroindex-taxon-mentions-v1",
        "extractor_version": EXTRACTOR_VERSION,
        "accepted_count": accepted_count,
        "quarantined_count": quarantined_count,
        "output_parquet": output_parquet.name,
        "output_sha256": parquet_sha,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_m = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp_m.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp_m.replace(manifest_path)
    return manifest


__all__ = [
    "CONTEXT_WINDOW_CHARS",
    "DiskTaxonCache",
    "EXTRACTOR_VERSION",
    "MAX_CACHE_ENTRIES",
    "POLITE_DELAY_SECONDS",
    "VERNACULAR_TAXA",
    "classify_habitat_zone",
    "classify_mention_type",
    "extract_candidates",
    "extract_page_mentions",
    "iter_page_parquet_files",
    "resolve_page_id_column",
    "stream_parquet_mentions",
]
