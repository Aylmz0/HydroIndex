"""Dictionary water-body matching, stage 1 of 3 (Phase 2).

Three later stages (spaCy NER, embedding similarity) only propose
candidates; dictionary approval is mandatory for acceptance, which is
what this module implements. NER/embedding stages are deferred until
their models are vendored; their lanes will feed this module's variants,
not bypass it.

Tiers: full names 0.95 (`dict-exact`), listed aliases 0.8 (`dict-alias`),
bare head-tokens 0.35 (`dict-bare`), typo-tolerant fuzzy on full names
0.5-0.7 (`dict-fuzzy`). Bare is evidence-only: it stays below the KB
cut, so "Beyşehir'de" alone never becomes a KB link — but the form IS
matched (spec's dictionary example), and the mention stream shows it.
The full name still matches with suffixes: "Beyşehir Gölü'nde".

Matching rules (all learned from live data):
- Multi-token variants match as substrings with a LEFT word boundary
  (Turkish suffixes attach on the right: "Mogan Gölü'nde" fires "mogan
  gölü"; the left boundary stops "at gölü" firing inside "Cellât Gölü").
- Single-token variants require word boundaries ("arasında" must not
  fire "Aras", "tuzlu" must not fire "tuz").
- Scale: variants compile to three alternation scans per page, not one
  scan per variant (gazetteer grew 44 -> 5000+ names).

Offset note: every tr_fold replacement is single-char to single-char,
so folded indices equal original indices. Mention text is sliced from
the original for evidence fidelity.
"""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from hydroindex_core.tr_fold import tr_fold

# Minimum folded length for fuzzy matching. Short names ("Ergen",
# "Golcuk") collide with real words on a single edit; they match by
# exact form only.
_FUZZY_MIN_LEN = 7

# partial_ratio cutoff for typo tolerance (below: reject). 93 keeps
# true near-identical typos ("Kizilrmak" 95.2, "Yesildere" 94.7) and
# rejects real-word collisions ("zamani" vs "Zamanti" 91.6).
_FUZZY_CUTOFF = 93

# Max anchor occurrences for attempting fuzzy windows. Anchors are
# 4-char substrings; a frequent anchor ("kara" in "karar/Ankara")
# means a common word, not a rare typo — scoring all its windows
# burns CPU the exact pass already rejected. Rare strings pass.
_FUZZY_MAX_ANCHOR_HITS = 3

# Bare head-tokens below this length or in this set never become
# variants ("büyük/kara" fire on every adjective use).
_BARE_MIN_LEN = 6
_BARE_STOP = frozenset({"buyuk", "kucuk", "kara", "ak", "yeni", "eski", "orta", "sultan"})

# Confidence by tier (see module docstring for the rationale).
_CONF = {"full": 0.95, "alias": 0.8, "bare": 0.35}

# Dedup rank for same-text variants across entries: a real single-token
# entity ("Sakarya" the river) beats another entry's bare headToken
# ("Sakarya Nehri" -> "sakarya"); ties keep first-seen (seed order).
_RANK = {"full": 3, "alias": 2, "bare": 1}

# Citation markers around a fuzzy hit: author surnames recur in
# reference lists ("Çınar & Ergen (1999)", "Koçal, M. (2006)") and a
# one-letter edit from a river name is unavoidable. Exact-tier matches
# ignore this gate (a bibliography can legitimately name a lake).
_CITATION_BEFORE = re.compile(r"\(\d{4}|\d{4}|&\s*$|,\s*[A-ZÇĞİÖŞÜ]\.\s*$")
_CITATION_AFTER = re.compile(r"^\s*[,;)]|^\s*\(\d{4}|^\s+et al")

# Minimum confidence written to paper_water_body. Everything at or above
# the cut is evidence-preserved, downstream filters.
ACCEPT_CONFIDENCE = 0.5


# Names that are generic common words rather than proper names: they
# match everywhere ("Gölcük > Başpınar" sample-creek ranking in a Mogan
# Lake paper) and their referent is unknowable without a region. They
# stay as bare (0.35) mentions so the evidence stream keeps them, but
# they never become KB links. Folded, exact match on the full name.
GENERIC_BODY_NAMES = frozenset(
    {
        "golcuk",
        "bataklik",
        "sazlik",
        "lagun",
        "azmak",
        "dalyan",
        "pinarbasi",
        "tuzla",
        "iskele",
        "kucuksu",
        "sarisu",
        "soguksu",
        "eksisu",
        "egrisu",
        "buyuk gol",
        "kucuk gol",
        "derin gol",
    }
)

# OSM/import noise that is not a water body at all: a quarry and a city
# square slipped into the gazetteer as lakes and one quarry linked 110
# papers (Nov 2026 precision audit). They never compile into variants,
# so neither the name lane nor the linker can use them.
NON_WATER_BODY_NAMES = frozenset({"tas ocagi", "5 ocak meydani"})

# English/type-form aliases generated per entity ("Mogan Lake",
# "Kayalıköy Dam Lake"): DergiPark English titles and abstracts name
# dams/lakes by head + English generic word, and Turkish keyword
# mirrors mix the generic type ("Demrek Göleti" named "Demrek Baraj
# Gölü" in its article). Only specific heads get these — a generic head
# would recreate the junk-name problem.
_ALIAS_HEAD_STOP = GENERIC_BODY_NAMES | frozenset(
    {
        "gol",
        "golu",
        "golet",
        "goleti",
        "baraj",
        "baraji",
        "dere",
        "deresi",
        "cay",
        "cayi",
        "nehir",
        "nehri",
        "irmak",
        "su",
        "suyu",
        "deniz",
        "denizi",
        "sulak",
        "alan",
        "lake",
        "river",
        "sea",
        "dam",
        "reservoir",
        "wetland",
    }
)

_TYPE_ALIAS_PATTERNS = {
    "lake": ("{h} lake", "lake {h}", "{h} sinkhole", "{h} obruğu"),
    "reservoir": (
        "{h} reservoir",
        "{h} dam",
        "{h} dam lake",
        "{h} baraj gölü",
        "{h} barajı",
        "{h} göleti",
    ),
    "river": ("{h} river", "{h} creek", "{h} stream", "{h} nehri", "{h} çayı", "{h} deresi"),
    "sea": ("{h} sea",),
    "wetland": ("{h} wetland", "{h} delta"),
}

# Sea names double as regions and climates ("Doğu Karadeniz Bölgesi",
# "Akdeniz iklimi", "Black Sea Region"): region/climate words are a
# hard reject; otherwise a sea-context word must sit in the same
# neighborhood ("deniz*" covers denizi/denizde/denizel; kiyi/sahil/
# korfez cover coast/bay phrasing; bare English sea words count).
_SEA_CTX_EXACT = frozenset({"sea", "marine", "coast", "gulf", "bay", "offshore"})
_SEA_CTX_PREFIX = ("deniz", "kiyi", "sahil", "korfez")
# Prefix-matched so "regions"/"regional"/"bolgesi" all reject.
_SEA_NEGATIVE_PREFIX = ("iklim", "bolge", "region", "climate")


def expand_entry_aliases(
    name_tr: str,
    body_type: str,
    aliases: list[str],
    *,
    skip_generated: bool = False,
) -> list[str]:
    """Listed aliases plus generated head + type-word forms.

    Args:
        name_tr: Turkish display name ("Kayalıköy Baraj Gölü").
        body_type: Entity type (lake/reservoir/river/sea/wetland).
        aliases: Hand-listed aliases.
        skip_generated: True when another entity of the same type shares
            the folded head ("Ladik Gölü" vs "Ladik Göleti"): a generated
            "lake ladik" would then be a coin flip, not evidence.

    Returns:
        Alias list safe to feed into build_variants (duplicates are
        dropped there); unchanged when the head is generic or short.
    """
    out = list(aliases)
    if skip_generated:
        return out
    folded = tr_fold(name_tr)
    head = folded.split()[0]
    if len(head) < 4 or head in _ALIAS_HEAD_STOP:
        return out
    for pattern in _TYPE_ALIAS_PATTERNS.get(body_type, ()):
        out.append(pattern.format(h=head))
    return out


def entries_with_aliases(
    rows: list[tuple[int, str, str, list[str]]],
    *,
    generated: bool = True,
) -> list[dict]:
    """Build matcher entries from KB rows with generated aliases.

    Args:
        rows: (body_id, name_tr, type, listed aliases) tuples.
        generated: When False, only the Turkish full name and hand-listed
            aliases compile. The geo gate uses this strict index: a
            generated English form ("Volta River" from "Volta Deresi")
            is inference, not evidence that the paper studies Turkey.

    Returns:
        Entry dicts with keys "wb:<id>"; generated head aliases are
        skipped for heads shared by several entities of the same type
        (see expand_entry_aliases).
    """
    folded_rows = [
        (body_id, name, body_type, tr_fold(name), aliases)
        for body_id, name, body_type, aliases in rows
    ]
    counts: dict[tuple[str, str], int] = {}
    for _, _, body_type, folded, _ in folded_rows:
        head = folded.split()[0]
        counts[(head, body_type)] = counts.get((head, body_type), 0) + 1
    out = []
    for body_id, name, body_type, folded, aliases in folded_rows:
        if folded in NON_WATER_BODY_NAMES:
            continue
        head = folded.split()[0]
        out.append(
            {
                "key": f"wb:{body_id}",
                "name_tr": name,
                "aliases": expand_entry_aliases(
                    name,
                    body_type,
                    aliases,
                    skip_generated=(not generated) or counts[(head, body_type)] > 1,
                ),
            }
        )
    return out


def sea_context_ok(folded: str, start: int, end: int) -> bool:
    """True when a sea-name match sits in a sea-context window.

    Args:
        folded: Folded text being scanned.
        start: Match start offset.
        end: Match end offset.

    Returns:
        False when a region/climate word sits in the window ("Karadeniz
        Bölgesi", "Black Sea Region") — those name the land, not the
        sea; True when a sea-context word also sits there.
    """
    window = folded[max(0, start - 48) : end + 48]
    toks = re.findall(r"[a-z0-9']+", window)
    if any(t.startswith(_SEA_NEGATIVE_PREFIX) for t in toks):
        return False
    return any(t in _SEA_CTX_EXACT or t.startswith(_SEA_CTX_PREFIX) for t in toks)


def is_linkable(mention: dict, *, folded: str, is_sea: bool) -> bool:
    """Acceptance policy shared by the metadata and page linking lanes.

    Args:
        mention: find_mentions dict (confidence, mention_text,
            char_start, char_end).
        folded: Folded text the mention came from (sea-context window).
        is_sea: Whether the matched body is a sea.

    Returns:
        True when the mention may become a paper_water_body row:
        confident tiers only for single tokens (bare 0.35 and single
        fuzzy stay mention-level evidence), and sea matches need the
        sea-context window.
    """
    if mention["confidence"] < ACCEPT_CONFIDENCE:
        return False
    if " " not in mention["mention_text"] and mention["confidence"] < 0.8:
        return False
    if not is_sea:
        return True
    return sea_context_ok(folded, mention["char_start"], mention["char_end"])


class VariantIndex:
    """Compiled variant scans (built once per gazetteer)."""

    def __init__(self, variants: list[tuple[str, str, str]]) -> None:
        """Index variants by their first token; keep fulls for fuzzy.

        The old implementation compiled one alternation of every variant
        and ran it over each field: ~8.6 ms per call with 5,000 names,
        i.e. hours over the full catalog. Indexing by first token turns
        the scan into one text tokenization plus a dict lookup; variant
        count no longer multiplies the cost.
        """
        self.by_text: dict[str, tuple[str, str]] = {}
        self._multi_by_first: dict[str, list[tuple[str, str, str]]] = {}
        self._singles: dict[str, tuple[str, str]] = {}
        for key, text, kind in variants:
            self.by_text.setdefault(text, (key, kind))
            if " " in text:
                first = text.split()[0]
                self._multi_by_first.setdefault(first, []).append((key, text, kind))
            else:
                self._singles.setdefault(text, (key, kind))
        for bucket in self._multi_by_first.values():
            # Longest first: overlapping matches at the same start keep
            # the more specific name ("Tuz Gölü" before bare "Tuz").
            bucket.sort(key=lambda item: len(item[1]), reverse=True)
        self._fulls = [(key, text) for key, text, kind in variants if kind == "full"]

    def exact_spans(self, folded: str):
        """Yield (start, end, key, kind) for multi then single lanes.

        Multi-token variants are substring matches from their first
        token, so suffixes attach on the right ("Beyşehir Gölü'nde").
        The left side must be a word boundary ("Cellât Gölü" must not
        fire "At Gölü"); indexing by the first token enforces it.
        """
        for match in re.finditer(r"[^\W_]+", folded):
            token = match.group(0)
            start = match.start()
            for key, text, kind in self._multi_by_first.get(token, ()):
                if folded.startswith(text, start):
                    yield start, start + len(text), key, kind
        for match in re.finditer(r"[^\W_]+", folded):
            hit = self._singles.get(match.group(0))
            if hit is not None:
                key, kind = hit
                yield match.start(), match.end(), key, kind


def build_variants(entries: list[dict]) -> VariantIndex:
    """Compile gazetteer entries to a variant index.

    Kinds: "full" (name_tr), "alias" (listed aliases), "bare" (head
    token of multi-token names, guarded by length and stop set). Same
    folded text from several entries keeps the highest tier (a real
    entity beats another's bare head); ties keep first-seen, so callers
    order authoritative seeds before bulk imports.

    Entries whose full folded name is in GENERIC_BODY_NAMES are demoted:
    the name compiles as bare (mention-only, never a link) and listed
    aliases are skipped — a generic word links to nothing meaningful.

    Args:
        entries: Gazetteer dicts with key, name_tr, aliases keys.

    Returns:
        Compiled VariantIndex (longest-first overlap order inside).
    """
    variants: list[tuple[str, str, str]] = []
    seen: dict[str, int] = {}

    def _add(key: str, text: str, kind: str) -> None:
        folded = tr_fold(text)
        if not folded:
            return
        prev = seen.get(folded)
        if prev is None:
            seen[folded] = len(variants)
            variants.append((key, folded, kind))
        elif _RANK[kind] > _RANK[variants[prev][2]]:
            variants[prev] = (key, folded, kind)

    for entry in entries:
        folded_name = tr_fold(entry["name_tr"])
        if folded_name in GENERIC_BODY_NAMES:
            _add(entry["key"], entry["name_tr"], "bare")
            continue
        _add(entry["key"], entry["name_tr"], "full")
        for alias in entry.get("aliases", []):
            _add(entry["key"], alias, "alias")
        head = folded_name.split()[0] if " " in folded_name else ""
        if head and len(head) >= _BARE_MIN_LEN and head not in _BARE_STOP:
            _add(entry["key"], head, "bare")
    variants.sort(key=lambda v: len(v[1]), reverse=True)
    return VariantIndex(variants)


def _confidence(kind: str, fuzzy_score: float = 0.0) -> float:
    if kind == "fuzzy":
        return round(0.5 + (fuzzy_score - _FUZZY_CUTOFF) / 10 * 0.2, 3)
    return _CONF[kind]


def _citation_context(folded: str, start: int, end: int) -> bool:
    """True when a match sits inside a citation-ish neighborhood.

    Args:
        folded: Folded text being scanned.
        start: Match start offset.
        end: Match end offset.

    Returns:
        True when preceding 18 chars or following 8 chars carry
        citation markers (year, ampersand, initials, "et al").
    """
    before = folded[max(0, start - 18) : start]
    after = folded[end : end + 8]
    return bool(_CITATION_BEFORE.search(before) or _CITATION_AFTER.search(after))


def find_mentions(text: str, variants: VariantIndex, *, fuzzy: bool = True) -> list[dict]:
    """Find water-body mentions in text (deterministic).

    Args:
        text: Original (unfolded) text; folding happens inside.
        variants: Output of build_variants.
        fuzzy: Run the typo-tolerant scan. Default True for PDF text,
            where OCR and typesetting introduce edits. Metadata
            selection and metadata linking pass False: DergiPark titles
            are curated, and the fuzzy scan costs ~39 ms per article
            (7.6 h over 704k rows).

    Returns:
        Mention dicts with body_key, mention_text (original slice),
        char_start, char_end, confidence, method; ordered by position.
    """
    folded = tr_fold(text)
    taken: list[tuple[int, int]] = []
    mentions: list[dict] = []

    def _free(start: int, end: int) -> bool:
        return all(end <= s or start >= e for s, e in taken)

    def _add(key: str, start: int, end: int, conf: float, method: str) -> None:
        taken.append((start, end))
        mentions.append(
            {
                "body_key": key,
                "mention_text": text[start:end],
                "char_start": start,
                "char_end": end,
                "confidence": conf,
                "method": method,
            }
        )

    for start, end, key, kind in variants.exact_spans(folded):
        if _free(start, end):
            _add(key, start, end, _confidence(kind), f"dict-{kind}")

    if fuzzy:
        for key, variant in variants._fulls:
            if len(variant) < _FUZZY_MIN_LEN:
                continue
            if any(m["body_key"] == key and m["method"] == "dict-full" for m in mentions):
                continue
            anchor = variant[:4]
            if not 1 <= folded.count(anchor) <= _FUZZY_MAX_ANCHOR_HITS:
                continue
            start = folded.find(anchor)
            while start != -1:
                # Window = to the end of that word token; BOTH boundaries
                # must be clean, so a fragment glued into a longer word is
                # out by construction. Insertion ("Gokderee") and deletion
                # ("Kizilrmak") typos score >= 90; trim/extend collisions
                # ("Tarla" vs "Tarlak") fall below. Citations are excluded
                # (author surnames like "Ergen" survive deletion).
                prev_ok = start == 0 or not folded[start - 1].isalpha()
                end = start
                while end < len(folded) and folded[end].isalpha():
                    end += 1
                if prev_ok:
                    score = fuzz.ratio(variant, folded[start:end])
                    if (
                        score >= _FUZZY_CUTOFF
                        and _free(start, end)
                        and not _citation_context(folded, start, end)
                    ):
                        _add(key, start, end, _confidence("fuzzy", score), "dict-fuzzy")
                        break
                start = folded.find(anchor, start + 1)

    mentions.sort(key=lambda m: (m["char_start"], m["char_end"]))
    return mentions
