"""Water-topic scoring and selection gates (Phase 1, Layers 1+2).

Journal level: scores every journal from its folded name plus a bounded
sample of its OAI-PMH abstracts/keywords. Only journals passing
TOPIC_SCORE_THRESHOLD become a prior for the article lane (~600k
articles down to ~30-60k).

Article level: score_articles() decides is_water_candidate per article
from the article's own evidence (strong lexicon terms, confident
body-name mentions) or a water-journal prior plus strong evidence, then
applies the scope gates (Türkiye anchor, conflict titles) and writes
selection_reason, relation_categories and water_relevance.

Method: BM25 over the journal corpus (one document per journal) with the
water lexicon as the query, plus a name-hit bonus. Deterministic: the
same texts always yield the same score. The journal threshold is a
global constant until a hand-labeled sample recalibrates it — see
calibrate_threshold().
"""

from __future__ import annotations

import math
import re
import sqlite3

from src.storage import set_topic_score
from src.tr_fold import tr_fold

# Water lexicon (Layer 1). Raw Turkish forms plus the
# English forms DergiPark journal names frequently use: a Turkish-only
# list missed 2 of 3 water journals in the 200-journal sample
# ("Anatolian Journal of Botany", "Journal of Agricultural Faculty").
# Folded once at import; scoring compares folded against folded.
WATER_LEXICON = (
    "göl",
    "limnoloji",
    "hidroloji",
    "akarsu",
    "deniz",
    "rezervuar",
    "balıkçılık",
    "ekoloji",
    "çevre",
    "jeodezi",
    "uzay",
    "meteoroloji",
    "tarım",
    "zooloji",
    "botanik",
    "lake",
    "river",
    "sea",
    "marine",
    "ocean",
    "wetland",
    "hydrology",
    "limnology",
    "fisheries",
    "fishery",
    "aquatic",
    "botany",
    "botanical",
    "agriculture",
    "agricultural",
    "irrigation",
    "water",
)

# Terms absent from the base list but common in genuine water titles;
# the zero-signal audit (18 Oct) showed "Flood Flows in Rivers",
# "Water Resources Management" and Turkish flood articles scoring zero.
# "sel" stays a whole token: as a prefix it collides with "selam".
# "balık" stays whole: as a prefix it collides with "Balıkesir".
# Multi-word entries go to _WATER_PHRASES, not here.
WATER_LEXICON = WATER_LEXICON + (
    "flood",
    "flooding",
    "rivers",
    "lakes",
    "taşkın",
    "sulama",
    # Freshwater-science vocabulary from the FN audit (18 Oct):
    # "Hereke Deresi Alg Florası", "Pseudopediastrum algae", trout
    # immunology, "planktonik" all scored zero without these.
    "alg",
    "algler",
    "algae",
    "algal",
    "plankton",
    "planktonic",
    "planktonik",
    "fitoplankton",
    "phytoplankton",
    "zooplankton",
    "fish",
    "fishes",
    "trout",
    "alabalık",
    "balık",
    "aquaculture",
    "benthic",
    "bentik",
    "diatom",
    "diatoms",
    "klorofil",
    "chlorophyll",
    "macrophyte",
    "makrofit",
    "tuzluluk",
    "salinity",
    "freshwater",
    "tatlisu",
    "eutrophication",
    "otrofikasyon",
    # Metadata audit (18 Oct): body-word and hazard gaps. "baraj" and
    # "gölet" are the Turkish dam/pond words DergiPark titles use;
    # "golu" catches the bare suffixed form "Gölü" (the 3-char "gol"
    # has no prefix tolerance). "karst" carries the recession-analysis
    # papers; "dam/pond/ponds" appear in English abstracts of fish
    # surveys; "mikroalg" covers culture papers. "nehir/nehri/ırmak"
    # were tried and REMOVED: they admitted Ottoman naval-history and
    # city-history papers (2299/2346) while named rivers already reach
    # the name lane. "hidrobiyoloji/hydrobiology" was REMOVED in the
    # Nov 2026 precision audit: DergiPark uses it as a section tag on
    # unrelated zoology/museum papers, so it selected 649 articles on
    # its own. "yetiştiricilik" was removed too: it means plant
    # cultivation as often as fish farming.
    "baraj",
    "golet",
    "golu",
    "goller",
    "kuraklik",
    "drought",
    "wastewater",
    "macroinvertebrate",
    "makroomurgasiz",
    "karst",
    "dam",
    "pond",
    "ponds",
    "mikroalg",
    "microalgae",
    # Legacy-PDF audit (18 Oct, ikinci tur): groundwater and stormwater
    # were lexicon holes — 263 (Predicting ... Groundwater Depletion,
    # 47 measurements) and 243 (stormwater networks) had been extracted
    # yet not selected. "yeraltisu" prefix-covers yeraltısuyu/yeraltısuları.
    "groundwater",
    "yeraltisu",
    "akifer",
    "stormwater",
    # Nov 2026 precision audit: water subjects that were only reachable
    # through an abstract mention and are now declared in the title or
    # keywords by the same articles. "wave/dalga" is oceanography, not
    # the sea token; "coast/kiyi/sahil/korfez" is the coastal zone;
    # "akuatik" is the Turkish adjective DergiPark titles use;
    # "icsular" is "inland waters"; "catfish" covers Clarias papers.
    # "kanal" and "dalga/wave" were tried and REMOVED: they are medical
    # canals, physics/elastography waves and "second wave" prose as often
    # as water. They work only in phrases ("wave height") or as irrigation
    # context for "sulama". "catfish" was removed too (the 2010 film);
    # "clarias" is the genus the aquaculture papers actually name.
    # "coast/coastal" stay with a water/ecology context (guard);
    # "kiyi/sahil/körfez" do not: in the fresh sample they re-admitted
    # tourism, law, literature and Gulf-politics papers. Their genuine
    # uses reach the name lane ("Göksu Deltası", "Erdek Körfezi") or the
    # phrases below.
    "coast",
    "coastal",
    "hidrografi",
    "hidrografik",
    "hydrography",
    "akuatik",
    "icsular",
    "clarias",
    "mercan",
    "coral",
    # Aquatic organisms whose papers the prior lane missed because the
    # only mention was a species/common name: duckweed is the aquatic
    # plant used in nutrient removal; IPNV is the infectious pancreatic
    # necrosis virus of farmed salmonids.
    "duckweed",
    "ipnv",
)

# Prefix matching is forbidden for these (long enough but collide with
# unrelated words when used as stems). FOLDED forms — the matcher
# compares folded tokens (unfolded "balık" here silently disabled the
# guard and let "Balıkesir" through; regression test locks it). "dam"
# is Turkish for roof/stable as well as English for dam. "water" is
# exact-only: prefix tolerance let "waterproofing", "waterlogging" and
# "waters" (aromatic plant waters) read as the water subject.
_EXACT_ONLY = frozenset({"balik", "dam", "water", "sahil"})

# Multi-word entries match as phrases only. Their fragments never score
# alone: "alan" (field/domain) is one of the most common Turkish words
# and, split from "sulak alan", drowned the article lane in false
# positives (live data: "bu alanda", "dersi alan", "kamusal alan").
# "kalitesi"/"quality" are excluded the same way: "yaşam kalitesinde"
# (quality of life) must never read as a water signal; "sıcaklık/
# temperature" the same ("hava sıcaklığı" is meteorology); "yağmur/yer/
# altı" keep rain and "yer altı suyu" fragments from firing alone.
_FOLD_EXCLUDED_FRAGMENTS = (
    "alan",
    "kalitesi",
    "quality",
    "sicaklik",
    "sicakligi",
    "temperature",
    "yagmur",
    "yer",
    "alti",
    # "sulak" is the adjective "moist"; only the phrase "sulak alan"
    # names a wetland. Leaving the fragment live selected a remote-sensing
    # paper whose land-use legend contained "sulak alan".
    "sulak",
)
_WATER_PHRASES = (
    "sulak alan",
    "su kaynağı",
    "içme suyu",
    "atık su",
    "su kalitesi",
    "water quality",
    "water temperature",
    "su sıcaklığı",
    "yağmur suyu",
    "yer altı suyu",
    # Nov 2026 precision audit: subjects that were previously only
    # reachable from an abstract sentence. Phrases match as substrings,
    # so Turkish suffixes attach ("su ürünlerinin").
    "su ürünleri",
    "water hardness",
    "su sertliği",
    "deniz kirliliği",
    "marine pollution",
    "inland waters",
    "iç sular",
    "sea cucumber",
    "deniz hıyarı",
    "sediment transport",
    "katı madde taşınımı",
    "water resources",
    "su kaynakları",
    # Wave and coastal subjects need the water phrase, not the bare word
    # (medical elastography "shear wave", physics "solitary wave", a
    # political "Gulf", a "coastal town" tourism paper).
    "wave height",
    "wave energy",
    "sea wave",
    "ocean wave",
    "dalga yüksekliği",
    "dalga enerjisi",
    "deniz dalgası",
    "coastal water",
    "coastal waters",
    "coastal zone",
    "coastal ecosystem",
    "coastal erosion",
    "coastal pollution",
    "coastal wetland",
    "coastal lagoon",
    "kıyı erozyonu",
    "kıyı ekosistemi",
    "kıyı kirliliği",
    "kıyı lagünü",
    "kıyı suları",
    "kıyı akıntısı",
    "kıyı balıkçılığı",
    "körfez kirliliği",
    "körfez ekosistemi",
    "körfez balıkçılığı",
    "körfez suyu",
)

# Global selection threshold. Favors recall (cheap to re-score,
# expensive to re-download). Calibrated on the 200-journal hand-labeled
# sample: precision 1.0, recall 0.75, F1 0.86 at 1.0. The single miss is
# an atmosphere journal with no lexicon term in its name.
TOPIC_SCORE_THRESHOLD = 1.0

# BM25 parameters (standard Okapi defaults; corpus here is tiny so k1/b
# barely matter, but fixed values keep scores comparable across runs).
_BM25_K1 = 1.2
_BM25_B = 0.75

# Bonus per lexicon term hit in the folded journal name. Names are short
# and deliberate ("Su Ürünleri Dergisi"), so one hit outweighs several
# passing abstract mentions without drowning the BM25 signal entirely.
_NAME_HIT_WEIGHT = 2.0

# Upper bound on sampled articles per journal. ~50 abstracts+keywords at
# ~2 KB each ≈ 100 KB per journal — chunked, never the full catalog.
MAX_SAMPLE_ARTICLES_PER_JOURNAL = 50


# Folded lexicon views, computed once at import: scans run per article
# and must not re-fold the lexicon every call.
_TERMS_FOLDED = tuple(
    t
    for entry in WATER_LEXICON
    for t in tr_fold(entry).split()
    if t not in _FOLD_EXCLUDED_FRAGMENTS
)
_PHRASES_FOLDED = tuple(tr_fold(p) for p in _WATER_PHRASES)


def _terms() -> tuple[str, ...]:
    """Folded single-token lexicon terms (phrase fragments excluded)."""
    return _TERMS_FOLDED


def _phrases() -> tuple[str, ...]:
    """Folded multi-word lexicon entries (phrase match only)."""
    return _PHRASES_FOLDED


def _idf(n_docs: int, doc_freq: int) -> float:
    """Robertson-Spärck Jones IDF with +1 smoothing (never negative)."""
    return math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))


def _corpus_stats(texts) -> tuple[dict[str, float], float]:
    """IDF + mean length over an iterable of folded document strings.

    Single pass, O(lexicon) memory: per-document tokens are discarded
    after updating document frequencies (singles by token set, phrases
    by substring presence).

    Args:
        texts: Iterable of folded document strings.

    Returns:
        Tuple of (idf mapping, mean document length in tokens).
    """
    singles = set(_terms())
    phrases = _phrases()
    df: dict[str, int] = {}
    n_docs = 0
    total_len = 0
    for folded in texts:
        toks = folded.split()
        n_docs += 1
        total_len += len(toks)
        for term in set(toks) & singles:
            df[term] = df.get(term, 0) + 1
        for phrase in phrases:
            if phrase in folded:
                df[phrase] = df.get(phrase, 0) + 1
    n_docs = n_docs or 1
    idf = {t: _idf(n_docs, df.get(t, 0)) for t in singles | set(phrases)}
    return idf, total_len / n_docs or 1.0


def journal_score(
    name: str,
    sample_texts: list[str],
    idf: dict[str, float],
    avg_len: float = 100.0,
) -> float:
    """Score one journal from its name and sampled article texts.

    Args:
        name: Journal display name (unfolded; folded inside).
        sample_texts: Folded-or-not abstract/keyword samples.
        idf: Precomputed per-term IDF over the journal corpus.
        avg_len: Mean document length (tokens) of the journal corpus,
            for BM25 length normalization.

    Returns:
        Non-negative topic score (BM25 + name bonus).
    """
    query = _terms()
    folded = tr_fold(" ".join(sample_texts))
    doc = folded.split()
    doc_len = len(doc) or 1
    norm = max(avg_len, 1.0)
    score = 0.0
    for term in query:
        tf = doc.count(term)
        if tf:
            score += (
                idf.get(term, 0.0)
                * tf
                * (_BM25_K1 + 1)
                / (tf + _BM25_K1 * (1 - _BM25_B + _BM25_B * doc_len / norm))
            )
    for phrase in _phrases():
        tf = folded.count(phrase)
        if tf:
            score += (
                idf.get(phrase, 0.0)
                * tf
                * (_BM25_K1 + 1)
                / (tf + _BM25_K1 * (1 - _BM25_B + _BM25_B * doc_len / norm))
            )
    folded_name = tr_fold(name)
    # Token match on purpose: substring counting misfires on names like
    # "Bingöl" (contains "göl"), "Akdeniz" and "Denizli" (contain "deniz").
    name_toks = set(folded_name.split())
    score += len(name_toks & set(query)) * _NAME_HIT_WEIGHT
    score += sum(1 for p in _phrases() if p in folded_name) * _NAME_HIT_WEIGHT
    return score


def build_idf(corpus: list[str]) -> dict[str, float]:
    """Compute per-term IDF over folded journal document strings.

    Args:
        corpus: One folded text per journal.

    Returns:
        Mapping term-or-phrase -> IDF.
    """
    idf, _ = _corpus_stats(corpus)
    return idf


def score_journals(
    conn: sqlite3.Connection,
    *,
    threshold: float = TOPIC_SCORE_THRESHOLD,
    sample_limit: int = MAX_SAMPLE_ARTICLES_PER_JOURNAL,
) -> dict:
    """Score all journals and persist topic_score/is_water_journal.

    Reads at most sample_limit abstracts+keywords per journal (bounded).
    Two streaming passes: the first gathers document frequencies, the
    second scores and writes. O(lexicon) memory regardless of catalog size.

    Args:
        conn: SQLite connection.
        threshold: Selection cutoff (score >= threshold is selected).
        sample_limit: Max sampled articles per journal.

    Returns:
        Dict with scored/selected counts and the applied threshold.
    """

    def _aggregate(journal_id: int) -> str:
        rows = conn.execute(
            "SELECT abstract, keywords FROM articles WHERE journal_id = ? "
            "ORDER BY publication_date DESC LIMIT ?",
            (journal_id, sample_limit),
        ).fetchall()
        return tr_fold(" ".join(f"{a or ''} {k or ''}" for a, k in rows))

    journal_rows = conn.execute("SELECT id, name FROM journals").fetchall()
    idf, avg_len = _corpus_stats(_aggregate(jid) for jid, _ in journal_rows)
    selected = 0
    for jid, name in journal_rows:
        score = journal_score(name or "", [_aggregate(jid)], idf, avg_len)
        is_water = score >= threshold
        selected += is_water
        set_topic_score(conn, jid, score, is_water)
    conn.commit()
    return {"scored": len(journal_rows), "selected": selected, "threshold": threshold}


def calibrate_threshold(scores: list[float], labels: list[bool]) -> dict:
    """Pick the threshold maximizing F1 on hand-labeled scores.

    Used with the ~200-journal validation sample (1 = water-related).
    Candidate cutoffs are midpoints between distinct sorted scores.

    Args:
        scores: Model scores, one per labeled journal.
        labels: Ground-truth flags aligned with scores.

    Returns:
        Dict with threshold, precision, recall, f1. Empty input yields
        the current global threshold with zeroed metrics.

    Raises:
        ValueError: When scores and labels differ in length.
    """
    if len(scores) != len(labels):
        raise ValueError("scores and labels must align")
    if not scores:
        return {
            "threshold": TOPIC_SCORE_THRESHOLD,
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
        }
    candidates = sorted(set(scores))
    cuts = [candidates[0] - 1e-9]
    cuts += [(a + b) / 2 for a, b in zip(candidates, candidates[1:], strict=False)]
    best = {"threshold": cuts[0], "precision": 0.0, "recall": 0.0, "f1": -1.0}
    for cut in cuts:
        tp = sum(1 for s, y in zip(scores, labels, strict=True) if s >= cut and y)
        fp = sum(1 for s, y in zip(scores, labels, strict=True) if s >= cut and not y)
        fn = sum(1 for s, y in zip(scores, labels, strict=True) if s < cut and y)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if f1 > best["f1"]:
            best = {"threshold": cut, "precision": precision, "recall": recall, "f1": f1}
    return best


def validation_sample(conn: sqlite3.Connection, n: int = 200, seed: int = 7) -> list[dict]:
    """Draw a reproducible random journal sample for hand labeling.

    Labels (water-related or not) feed calibrate_threshold(). Seeded so
    the sample is stable across runs and reviewers see the same journals.

    Args:
        conn: SQLite connection.
        n: Sample size (fewer when the DB holds fewer journals).
        seed: Random seed for reproducibility.

    Returns:
        List of dicts with short_name, name, topic_score.
    """
    import random

    rows = conn.execute(
        "SELECT short_name, name, topic_score FROM journals ORDER BY short_name"
    ).fetchall()
    picked = random.Random(seed).sample(rows, min(n, len(rows)))
    return [{"short_name": r[0], "name": r[1], "topic_score": r[2]} for r in picked]


# Weak terms that legitimately appear in unrelated Turkish prose
# (agriculture, environment, water in economics/finance papers);
# they lift BM25 scores but carry no aquatic signal alone.
WEAK_TERMS = frozenset(
    {
        "tarim",
        "cevre",
        "uzay",
        "jeodezi",
        "meteoroloji",
        "ekoloji",
        "zooloji",
        "botanik",
        "agriculture",
        "agricultural",
        "irrigation",
        "water",
        "botany",
        "botanical",
    }
)

# "deniz"/"sea" carry both aquatic-science and naval-history readings
# ("Deniz Savaşı", "deniz güvenliği"); the article lane excludes them
# rather than guess (evidence: 6 of 11 live non-water candidates were
# naval history/law). The journal lane keeps them: water journals
# remain selected by their other signals anyway.
MARITIME_AMBIGUOUS = frozenset({"deniz", "sea"})

# Terms that may never carry an acceptance by themselves in the
# journal-prior lane (any weak term or maritime word appearing anywhere
# in title/abstract used to let an article through: the 18 Oct
# per-article audit showed 4 Eylül Akademi ("çevre/ekoloji" prose in a
# social-science journal) and aai ("agriculture", "transport by sea")
# riding this lane; 550/551/564/571/572 and 956/963/970/1002 were all
# weak-only).
_PRIOR_REJECTED = WEAK_TERMS | MARITIME_AMBIGUOUS

# Weak terms that still name water as the subject when they sit in the
# TITLE ("Permanent Solution to Water Conservation"); in abstracts they
# stay rejected — that is where "çevre/ekoloji" prose lives.
_PRIOR_TITLE_ONLY_WEAK = frozenset({"water", "irrigation"})

# Precomputed lexicon views: every scan uses these instead of re-folding
# the tuple per article.
_ALL_TERMS = frozenset(_terms())
_STRONG_TERMS = _ALL_TERMS - _PRIOR_REJECTED

# --- Context guards (Nov 2026 precision audit) --------------------------
# A strong term is not the same as a water subject. The fresh 300-article
# sample showed ~46 false positives per 100 selected, almost all from
# one ambiguous word read outside its water sense: "gol" in football,
# "diatom" in diatomite, "marine" in ship machinery, "salinity" in soil
# salinity, "drought" in crop stress, "sulama" in agronomy, fish in food
# and art. These guards remove a term only when the surrounding field
# carries the competing sense and no water sense. They are deliberately
# local to selection; relation categories and link evidence stay raw.
_FOOTBALL_CONTEXT = frozenset(
    {
        "futbol",
        "football",
        "soccer",
        "lig",
        "league",
        "takim",
        "team",
        "mac",
        "match",
        "sut",
        "shot",
        "penalti",
        "penalty",
        "skor",
        "score",
        "kaleci",
        "goalkeeper",
        "golcu",
        "striker",
        "defans",
        "defense",
        "ofsayt",
        "offside",
    }
)

# Soil/plant stress vocabulary: the competing sense of salinity and
# drought. A water body, groundwater, wetland or water-quality phrase in
# the same metadata keeps the term.
_SOIL_PLANT_CONTEXT = frozenset(
    {
        "toprak",
        "soil",
        "bitki",
        "plant",
        "bitkisel",
        "tarim",
        "agriculture",
        "agricultural",
        "crop",
        "verim",
        "yield",
        "cimlenme",
        "germination",
        "fide",
        "seedling",
        "root",
        "kok",
        "yaprak",
        "leaf",
        "maize",
        "misir",
        "cotton",
        "pamuk",
        "sorghum",
        "sorgum",
        "barley",
        "arpa",
        "strawberry",
        "cilek",
        "tomato",
        "domates",
        "sunflower",
        "aycicegi",
        "grape",
        "vine",
        "uzum",
        "bag",
        "rootstock",
        "anac",
        "quinoa",
        "kinoa",
        "stress",
        "stres",
        "nacl",
        "alkali",
        "alkalilik",
        "gubre",
        "fertilizer",
        "guano",
    }
)

# Specific water senses that defeat the soil/plant reading. Bare "su" and
# "water" are intentionally absent: they occur in every irrigation paper.
_WATER_CONTEXT = frozenset(
    {
        "gol",
        "goller",
        "golu",
        "lake",
        "lakes",
        "river",
        "rivers",
        "nehir",
        "nehri",
        "akarsu",
        "irmak",
        "cay",
        "cayi",
        "dere",
        "deresi",
        "deniz",
        "denizi",
        "sea",
        "marine",
        "ocean",
        "baraj",
        "baraji",
        "dam",
        "golet",
        "goleti",
        "pond",
        "ponds",
        "rezervuar",
        "reservoir",
        "wetland",
        "sulak",
        "bataklik",
        "lagun",
        "kiyi",
        "coast",
        "coastal",
        "sahil",
        "korfez",
        "kanal",
        "canal",
        "delta",
        "yeraltisu",
        "groundwater",
        "akifer",
        "aquifer",
        "wastewater",
        "stormwater",
        "freshwater",
        "tatlisu",
        "hidroloji",
        "hydrology",
        "limnoloji",
        "limnology",
        "hidrografi",
        "hydrography",
        "akuatik",
        "aquatic",
        "plankton",
        "algae",
        "alg",
        "balik",
        "fish",
        "mercan",
        "coral",
        "bentik",
        "benthic",
    }
)
_WATER_CONTEXT_PHRASES = (
    "su kalitesi",
    "water quality",
    "water resources",
    "su kaynaklari",
    "water hardness",
    "su sertligi",
    "atik su",
    "yagmur suyu",
    "sulak alan",
    "su urunleri",
    "deniz kirliligi",
    "marine pollution",
    "ic sular",
    "inland waters",
)

# Fish terms that double as food/art subjects. The guard fires only when
# a food/art marker is present and no aquatic-ecology marker is.
_FISH_TERMS = frozenset(
    {
        "fish",
        "fishes",
        "balik",
        "trout",
        "alabalik",
        "fisheries",
        "fishery",
        "balikcilik",
        "aquaculture",
        # The phrase, not just the token: "su ürünleri işleme" is fish
        # processing and the food guard must see it. "seafood" covers
        # English consumer/processing titles.
        "su urunleri",
        "seafood",
    }
)
# Fish processing and shelf-life studies are fisheries, not false
# positives (fixture 356 is smoked trout). The guard is narrow on
# purpose: art, culinary writing and human-health supplement framing.
_FOOD_ART_CONTEXT = frozenset(
    {
        "human",
        "insan",
        "art",
        "sanat",
        "painting",
        "resim",
        "naturmort",
        "gastronomy",
        "gastronomi",
        "recipe",
        "tarif",
        "cooking",
        "pisirme",
        "consumer",
        "tuketici",
        "tuketim",
    }
)
_FOOD_ART_PHRASES = (
    "fish oil",
    "balik yagi",
    "human health",
    "insan sagligi",
    # "Fish Bone" is an Ishikawa quality diagram, not an aquatic subject.
    "fish bone",
    "fishbone",
    "balik kilcigi",
)
_AQUATIC_ECOLOGY_CONTEXT = frozenset(
    {
        "lake",
        "lakes",
        "river",
        "rivers",
        "sea",
        "stream",
        "parasite",
        "parazit",
        "ecology",
        "ekoloji",
        "biology",
        "biyoloji",
        "aquaculture",
        # "fisheries"/"balikcilik" are DergiPark category tags on food
        # consumption surveys; they must not defeat the food guard.
        "habitat",
        "population",
        "populasyon",
        "species",
        "genetic",
        "genetik",
        "toxicology",
        "toksikoloji",
        # "freshwater"/"marine"/"deniz" are deliberately absent: they
        # are DergiPark section tags as often as ecology evidence
        # ("Maritime Engineering" defeated the fish-food guard).
        # Generic Turkish words ("tür", "yaş", "büyüme") are absent too:
        # "tür çeşitliliği" in a fish-farming abstract is not an ecology
        # marker and let a shelf-life paper through.
        "zooplankton",
        "plankton",
        "benthic",
        "bentik",
        "migration",
        "goc",
        "reproduction",
        "ureme",
        "aquatic",
        "akuatik",
    }
)

# Marine/ocean read as engineering, mining, materials or history rather
# than the sea. The accept set must contain a water/marine-life term
# other than "marine"/"ocean" itself.
_MARINE_REJECT_CONTEXT = frozenset(
    {
        "ore",
        "cevher",
        "bioleaching",
        "biyolic",
        "metallurgy",
        "metalurji",
        "steel",
        "celik",
        "tempering",
        "ship",
        "gemi",
        "engine",
        "makine",
        "machinery",
        "transport",
        "tasima",
        "concrete",
        "beton",
        "adsorption",
        "adsorpsiyon",
        "fuel",
        "yakit",
        "combustion",
        "yanma",
        "boiler",
        "kazan",
        "turbine",
        "turbin",
        "heat",
        "isi",
        "thermal",
        "termal",
        "history",
        "tarih",
        "ottoman",
        "osmanli",
        "century",
        "yuzyil",
        "arabia",
        "portuguese",
        "geology",
        "jeoloji",
        "tectonic",
        "tektonik",
        "tectono",
        "sedimentary",
        "sedimanter",
        "stratigraphy",
        "stratigrafi",
        "paleontology",
        "paleontoloji",
        # Marine shells/beads in archaeology and shipwreck surveys are
        # cultural heritage, not water ecosystems.
        "archaeology",
        "arkeoloji",
        "paleolithic",
        "epipaleolithic",
        "neolithic",
        "bead",
        "boncuk",
        "ornament",
        "shipwreck",
        "shipwrecks",
    }
)
_MARINE_ACCEPT_CONTEXT = frozenset(
    {
        "sea",
        "deniz",
        "coast",
        "kiyi",
        "sahil",
        "korfez",
        "ocean",
        "fish",
        "balik",
        "plankton",
        "algae",
        "alg",
        "coral",
        "mercan",
        "benthic",
        "bentik",
        "sediment",
        "pollution",
        "kirlilik",
        "habitat",
        "ecosystem",
        "ekosistem",
        "aquaculture",
        "fisheries",
        "balikcilik",
        "wetland",
        "delta",
        "water",
        "su",
        "salinity",
        "tuzluluk",
    }
)
_EXERCISE_CONTEXT = frozenset(
    {
        "exercise",
        "egzersiz",
        "sport",
        "spor",
        "therapy",
        "terapi",
        "rehabilitation",
        "rehabilitasyon",
        "pool",
        "havuz",
        "swimming",
        "yuzme",
        "fitness",
        "training",
        "antrenman",
    }
)
# Mining/materials vocabulary: "freshwater"/"marine" in a bioleaching
# paper are the solvent, not the study subject.
_MINING_CONTEXT = frozenset(
    {
        "ore",
        "cevher",
        "bioleaching",
        "biyolic",
        "chalcopyrite",
        "kalkopirit",
        "metallurgy",
        "metalurji",
        "mining",
        "maden",
    }
)
# Religious/commentary writing about Noah's flood is not water history.
_FLOOD_REJECT_CONTEXT = frozenset(
    {
        "quran",
        "qur'an",
        "kuran",
        "tefsir",
        "tafsir",
        "noah",
        "nuh",
        "prophet",
        "peygamber",
        "religion",
        "din",
        "dini",
        "ilahiyat",
        "theological",
    }
)
# Coast guard/security is a border force, not the coastal zone.
_COAST_REJECT_CONTEXT = frozenset(
    {
        "guard",
        "guvenlik",
        "security",
        "police",
        "polis",
        "military",
        "asker",
        "border",
        "sinir",
        "smuggling",
        "kacakcilik",
        "archaeology",
        "arkeoloji",
        "shipwreck",
        "shipwrecks",
        # A field-crop trial or a freight/logistics study mentions the
        # coastal area as a location, not as the water subject.
        "forage",
        "ryegrass",
        "lolium",
        "cultivar",
        "breeding",
        "agronomy",
        "hay",
        "logistics",
        "lojistik",
        "cargo",
        "terminal",
        "terminals",
        "freight",
        "navlun",
        "shipping",
        "carrier",
        "coaster",
        "coasters",
        "finance",
        "finans",
        "financial",
        "finansal",
        "market",
        "business",
        "stakeholder",
        # History/religion papers use "Karadeniz kıyıları" as a setting.
        "tarih",
        "history",
        "ottoman",
        "osmanli",
        "din",
        "dini",
        "islam",
        "mogol",
        "iskan",
        "century",
        "yuzyil",
        "religion",
    }
)
# A coast word needs a water/ecology neighbour; otherwise it is tourism,
# law, literature or a "coastal town" land-use paper.
_COAST_ACCEPT_CONTEXT = frozenset(
    {
        "sea",
        "deniz",
        "marine",
        "ocean",
        "beach",
        "plaj",
        "shore",
        "erosion",
        "erozyon",
        "delta",
        "lagun",
        "wetland",
        "sulak",
        "korfez",
        "lake",
        "lakes",
        "river",
        "rivers",
        "gol",
        "goller",
        "golu",
        "baraj",
        "reservoir",
        "bay",
        "gulf",
        "balik",
        "fish",
        "plankton",
        "benthic",
        "bentik",
        "sediment",
        "pollution",
        "kirlilik",
        "habitat",
        "ecosystem",
        "ekosistem",
        "aquaculture",
        "fisheries",
        "balikcilik",
        "coral",
        "mercan",
        "akinti",
        "current",
        "rip",
        "kumul",
        "dune",
        "groundwater",
        "yeraltisu",
        "akifer",
    }
)
_LITERATURE_CONTEXT = frozenset(
    {
        "siir",
        "roman",
        "edebiyat",
        "edebi",
        "hikaye",
        "divan",
        "tezkire",
        "sair",
        "yazar",
        "poem",
        "novel",
        "literature",
        "fiction",
        "story",
    }
)
_CORAL_ACCEPT_CONTEXT = frozenset(
    {
        "sea",
        "deniz",
        "marine",
        "ocean",
        "reef",
        "resif",
        "korfez",
        "coast",
        "kiyi",
        "sahil",
        "plankton",
        "balik",
        "fish",
        "benthic",
        "bentik",
        "sediment",
        "pollution",
        "kirlilik",
        "habitat",
        "ecosystem",
        "ekosistem",
        "aquatic",
        "akuatik",
    }
)
_CULTURAL_MARINE_CONTEXT = frozenset(
    {
        "archaeology",
        "arkeoloji",
        "shipwreck",
        "paleolithic",
        "epipaleolithic",
        "neolithic",
        "bead",
        "boncuk",
        "ornament",
        "shipwrecks",
    }
)
_PARK_CONTEXT = frozenset(
    {
        "park",
        "peyzaj",
        "landscape",
        "rekreasyon",
        "recreation",
        "tasarim",
        "design",
    }
)
_MARINE_TECH_CONTEXT = frozenset(
    {
        "radar",
        "autonomous",
        "vehicle",
        "vehicles",
        "robot",
        "robotic",
        "unmanned",
        "drone",
        "usv",
    }
)
# Fisheries products are water-related; consumer surveys, faculty social
# life and preschool awareness projects are not.
_SURUN_REJECT_CONTEXT = frozenset(
    {
        "tuketim",
        "tuketici",
        "consumer",
        "sosyal",
        "social",
        "ogrenci",
        "student",
        "fakulte",
        "faculty",
        "egitim",
        "education",
        "pazarlama",
        "marketing",
        "kariyer",
    }
)

# "Göller Yöresi"/"Lakes District" is a place name; it is not a lake
# study. Remove the lake words unless another water term carries the
# article (e.g. "Göller Bölgesi İçsuları" keeps "içsular").
_REGION_LAKE_PHRASES = (
    "goller yoresi",
    "goller bolgesi",
    "lakes district",
    "lakes region",
    "lake district",
    "lake region",
)

# A journal name that itself declares a water discipline is the only
# prior allowed to accept abstract-only evidence. The BM25 prior alone
# flagged 1,906/2,591 journals, including food, law and engineering
# titles, and that breadth produced most of the sample's false
# positives. Name stems are folded; short Turkish words match tokens.
_JOURNAL_NAME_SUBSTRINGS = (
    "limno",
    "hydrobio",
    "fisher",
    "aqua",
    "ichthyo",
    "water",
    "wetland",
    "reservoir",
)
_JOURNAL_NAME_TOKENS = frozenset(
    {
        "gol",
        "goller",
        "lake",
        "lakes",
        "river",
        "rivers",
        "deniz",
        "marine",
        "ocean",
        "su",
        "baraj",
        "golet",
        "sulak",
        "akarsu",
        "nehir",
        "hidroloji",
        "hydrology",
        "limnoloji",
        "limnology",
    }
)


def _strong_journal(name: str) -> bool:
    """True when a journal's own name declares a water discipline.

    Args:
        name: Journal display name.

    Returns:
        True for "Journal of Limnology and Freshwater Fisheries",
        "Turkish Journal of Water Science and Management", "Aquatic
        Research"; False for food, law, engineering and social-science
        titles whose BM25 prior only reflects occasional water papers.
    """
    folded = tr_fold(name or "")
    if any(stem in folded for stem in _JOURNAL_NAME_SUBSTRINGS):
        return True
    return any(tok in _JOURNAL_NAME_TOKENS for tok in folded.split())


# --- Scope gates (user decisions, 18 Oct) -------------------------------
# The platform serves water WITHIN Turkey's borders: foreign-water
# studies (Wales marina, Michigan streams, Hanoi network) are out, while
# foreign journals' Turkey studies stay — the anchor is geography, not
# publisher. Folded; province names anchor, "Ağrı" excluded (ağrı =
# pain is common prose), "Ordu"/"Aydın" kept with that noted.
_TR_PROVINCES = frozenset(
    {
        "adana",
        "adiyaman",
        "afyonkarahisar",
        "amasya",
        "ankara",
        "antalya",
        "artvin",
        "aydin",
        "balikesir",
        "bilecik",
        "bingol",
        "bitlis",
        "bolu",
        "burdur",
        "bursa",
        "canakkale",
        "cankiri",
        "corum",
        "denizli",
        "diyarbakir",
        "edirne",
        "elazig",
        "erzincan",
        "erzurum",
        "eskisehir",
        "gaziantep",
        "giresun",
        "gumushane",
        "hakkari",
        "hatay",
        "isparta",
        "mersin",
        "istanbul",
        "izmir",
        "kars",
        "kastamonu",
        "kayseri",
        "kirklareli",
        "kirsehir",
        "kocaeli",
        "konya",
        "kutahya",
        "malatya",
        "manisa",
        "kahramanmaras",
        "mardin",
        "mugla",
        "mus",
        "nevsehir",
        "nigde",
        "ordu",
        "rize",
        "sakarya",
        "samsun",
        "siirt",
        "sinop",
        "sivas",
        "tekirdag",
        "tokat",
        "trabzon",
        "tunceli",
        "sanliurfa",
        "usak",
        "van",
        "yozgat",
        "zonguldak",
        "aksaray",
        "bayburt",
        "karaman",
        "kirikkale",
        "batman",
        "sirnak",
        "bartin",
        "ardahan",
        "igdir",
        "yalova",
        "karabuk",
        "kilis",
        "osmaniye",
        "duzce",
    }
)
_TR_EXTRA_TOKENS = frozenset(
    {
        "turkiye",
        "turkey",
        # "turk"/"turkish" are people/language words, not study areas:
        # an Ottoman-history paper on the Indian Ocean used "Turkish
        # sources" to pass the foreign-water gate. Provinces, Türkiye,
        # Anatolia and Turkish seas remain the anchors.
        "anadolu",
        "anatolia",
        # Turkish seas and Thrace: coast studies anchor even without a
        # province ("Black Sea salmon", "Ege kıyıları").
        "karadeniz",
        "ege",
        "marmara",
        "akdeniz",
        "trakya",
    }
)
_TR_PHRASE_ANCHORS = ("black sea", "aegean sea", "mediterranean sea")

# Foreign study areas (dropped unless a Turkish anchor is also present —
# a Turkey/foreign comparison study keeps its Turkish side). Two
# spellings per country plus the common adjectivals; Turkish text uses
# curly apostrophes ("Nigeria’da"), so matching runs on base tokens.
# Deliberately excluded collisions: "sudan" (sudan = from water),
# "mali" (mali = financial), "fas" (fas = chapter), "sili" (sili =
# wipes), "misir" (mısır = corn, the feed ingredient, in every
# aquaculture paper), "russian" (Russian sturgeon species name, farmed
# in Turkey), "african" (African catfish/cichlid species names),
# "karadag" (surname/place in Turkey), "kibris", "hazar" (Hazar Gölü is
# in Elazığ), "english"/"polish" (language/polish). "africa" (English)
# still catches "South Africa" studies.
_FOREIGN_TOKENS = frozenset(
    {
        # Americas
        "amerika",
        "abd",
        "usa",
        "kanada",
        "canada",
        "meksika",
        "mexico",
        "brezilya",
        "brazil",
        "arjantin",
        "argentina",
        "peru",
        "kolombiya",
        "colombia",
        "venezuela",
        "ekvador",
        "bolivya",
        "paraguay",
        "uruguay",
        "kuba",
        "cuba",
        "york",
        "delaware",
        "alabama",
        "texas",
        "florida",
        "michigan",
        "kaliforniya",
        "philadelphia",
        # Europe
        "almanya",
        "germany",
        "fransa",
        "france",
        "ispanya",
        "spain",
        "italya",
        "italy",
        "yunanistan",
        "greece",
        "bulgaristan",
        "bulgaria",
        "romanya",
        "romania",
        "macaristan",
        "hungary",
        "polonya",
        "poland",
        "ukrayna",
        "ukraine",
        "kiev",
        "dnipro",
        "dnieper",
        "rusya",
        "russia",
        "belarus",
        "litvanya",
        "letonya",
        "estonya",
        "finlandiya",
        "finland",
        "isvec",
        "sweden",
        "norvec",
        "norway",
        "danimarka",
        "denmark",
        "hollanda",
        "netherlands",
        "belcika",
        "belgium",
        "isvicre",
        "switzerland",
        "avusturya",
        "austria",
        "cekya",
        "czech",
        "slovakya",
        "slovakia",
        "slovenya",
        "slovenia",
        "hirvatistan",
        "croatia",
        "sirbistan",
        "serbia",
        "bosna",
        "bosnia",
        "arnavutluk",
        "albania",
        "makedonya",
        "macedonia",
        "kosova",
        "kosovo",
        "moldova",
        "portekiz",
        "portugal",
        "izlanda",
        "iceland",
        "luksemburg",
        "malta",
        "ingiltere",
        "england",
        "britanya",
        "britain",
        "uk",
        "wales",
        "iskocya",
        "scotland",
        "irlanda",
        "ireland",
        "greenland",
        "gronland",
        # Asia and Middle East
        "gurcistan",
        "georgia",
        "ermenistan",
        "armenia",
        "azerbaycan",
        "azerbaijan",
        "kazakistan",
        "kazakhstan",
        "ozbekistan",
        "uzbekistan",
        "turkmenistan",
        "kirgizistan",
        "kyrgyzstan",
        "tacikistan",
        "tajikistan",
        "afganistan",
        "afghanistan",
        "iran",
        "irak",
        "iraq",
        "suriye",
        "syria",
        "lubnan",
        "lebanon",
        "israil",
        "israel",
        "filistin",
        "palestine",
        "urdun",
        "jordan",
        "suudi",
        "kuveyt",
        "kuwait",
        "katar",
        "qatar",
        "bahreyn",
        "bahrain",
        "umman",
        "oman",
        "yemen",
        "egypt",
        "hindistan",
        "india",
        "indian",
        "pakistan",
        "banglades",
        "bangladesh",
        "nepal",
        "myanmar",
        "tayland",
        "thailand",
        "vietnam",
        "laos",
        "kambocya",
        "cambodia",
        "malezya",
        "malaysia",
        "endonezya",
        "indonesia",
        "filipinler",
        "philippines",
        "cin",
        "china",
        "chinese",
        "japonya",
        "japan",
        "japanese",
        "kore",
        "korea",
        "korean",
        "mogolistan",
        "mongolia",
        # Africa
        "libya",
        "tunus",
        "tunisia",
        "cezayir",
        "algeria",
        "kenya",
        "tanzanya",
        "tanzania",
        "uganda",
        "nijerya",
        "nigeria",
        "nigerian",
        "gana",
        "ghana",
        "kamerun",
        "cameroon",
        "senegal",
        "gine",
        "liberya",
        "fildisi",
        "zimbabve",
        "zimbabwe",
        "zambiya",
        "zambia",
        "malavi",
        "malawi",
        "mozambik",
        "mozambique",
        "angola",
        "namibya",
        "namibia",
        "botsvana",
        "botswana",
        "madagaskar",
        "madagascar",
        "etiyopya",
        "ethiopia",
        "somali",
        "somalia",
        "ruanda",
        "rwanda",
        "burundi",
        "kongo",
        "congo",
        "afrika",
        "africa",
        "cibuti",
        "eritre",
        # Oceania and other markers
        "avustralya",
        "australia",
        "zealand",
        "sibirya",
        "amazon",
        "hanoi",
        # French/Turkish spellings of Lake Chad and the Pacific/Mariana
        # study area (foreign-water papers that slipped the gate).
        "chad",
        "tchad",
        "pacific",
        "pasifik",
        "mariana",
        "arctic",
        "arktik",
        "irish",
        "scottish",
        "british",
        "german",
        "french",
        "spanish",
        "italian",
        "greek",
        "bulgarian",
        "romanian",
        "hungarian",
        "ukrainian",
        "dutch",
        "swiss",
        "austrian",
        "danish",
        "swedish",
        "norwegian",
        "finnish",
        "portuguese",
        "brazilian",
        "mexican",
        "canadian",
        "australian",
        "egyptian",
        "syrian",
        "iranian",
        "iraqi",
    }
)

# War/castle topics are out of scope (user, 18 Oct: "kale savaş falan
# anlam dışı") while water HISTORY stays valuable ("100 yıl önceki...
# bir su makalesi işimizi görür"): 2275 (Edirne floods, 18th c.) passes,
# 1719 (Sakarya battle) and 2343 (Akkirman fortress) do not. Checked on
# the TITLE only; all terms are token-matched ("kale" is 4 chars, so it
# never prefix-fires "Kalecik").
_CONFLICT_TERMS = (
    "savas",
    "muharebe",
    "kusatma",
    "kusatil",
    "donanma",
    "harp",
    "kale",
    "kalesi",
    "kaleleri",
    "kaleyi",
    "fetih",
    "fethi",
    "battle",
    "war",
    "castle",
    "fortress",
    "fortification",
    "siege",
)

# DergiPark keyword strings glue items without spaces; split on commas
# and semicolons as well as whitespace.
_TOKEN_SPLIT = re.compile(r"[\s,;|]+")

# Punctuation trimmed from token edges (JSON/array decoration and prose).
_TOKEN_STRIP = "\"'[](),.;:()’‘"


def _tokens(folded: str) -> set[str]:
    """Lexicon-match tokens: split on whitespace/comma/semicolon.

    DergiPark keyword lists glue items without spaces
    ("Cyprinus carpio,cyanide,histology" -> one token): splitting on
    commas recovers "fish" from "endemic fish,von Bertalanffy" and the
    other evidence the 18 Oct audit saw swallowed.
    """
    out = set()
    for tok in _TOKEN_SPLIT.split(folded):
        tok = tok.strip(_TOKEN_STRIP)
        if tok:
            out.add(tok)
    return out


def _base_tokens(folded: str) -> set[str]:
    """Tokens with Turkish apostrophe suffixes stripped.

    DergiPark text uses the curly apostrophe ("Türkiye’de"), so both
    forms are split: the 18 Oct live run silently failed every anchor on
    "Türkiye’de" before this.
    """
    out = set()
    for tok in _tokens(folded):
        base = re.split(r"['’‘]", tok)[0]
        if base:
            out.add(base)
    return out


def _term_hits(terms, folded: str, *, substring: bool = False) -> set[str]:
    """Folded terms that hit the text.

    Token match is the default. ``substring=True`` additionally accepts
    an in-text occurrence, needed by the relation categories: their
    terms occur as compounds ("alg" inside "algler") and as multi-word
    entries ("su kalitesi"). Lexicon callers never pass it — a substring
    hit there would let "sel" fire inside "selam".

    Args:
        terms: Folded terms (or multi-word entries).
        folded: Folded text being scanned.
        substring: Allow plain in-text occurrence, not only tokens.

    Returns:
        Set of hitting terms.
    """
    toks = _tokens(folded)
    if substring:
        return {t for t in terms if _token_hit(t, toks) or t in folded}
    return {t for t in terms if _token_hit(t, toks)}


def _conflict_title(title: str) -> bool:
    """True when the title names war/castle topics (out of scope)."""
    toks = _base_tokens(tr_fold(title or ""))
    return any(_token_hit(t, toks) for t in _CONFLICT_TERMS)


# Manufacturer addresses ("BioMérieux, France", "Sigma-Aldrich, USA")
# appear in abstracts; a country token whose every occurrence sits near
# one of these markers is a supplier, not a study area.
_FOREIGN_MANUFACTURER_MARKERS = frozenset(
    {
        "ltd",
        "inc",
        "gmbh",
        "sigma",
        "merck",
        "oxoid",
        "biomerieux",
        "biomérieux",
        "thermo",
        "shimadzu",
        "wako",
        "roche",
        "himedia",
        "sakura",
        "difco",
        "zeiss",
        "abcam",
        "sial",
        "aldrich",
        "whatman",
        "wtw",
        "hanna",
        "hach",
        "ysi",
        "metrohm",
    }
)

# Country names English writes as phrases ("South Africa" etc.); token
# matching cannot see them, so they are checked as substrings. "United
# States"/"United Kingdom" are deliberately NOT here: Turkish reviews
# cite US EPA / UK methods without being foreign studies.
_FOREIGN_PHRASES = (
    "south africa",
    "south african",
    "new zealand",
    "sri lanka",
    "saudi arabia",
)


def _foreign_anchor(title: str, abstract: str, keywords: str) -> bool:
    """True when metadata names a foreign study area (country/region).

    A token counts only when at least one of its occurrences is NOT a
    manufacturer/supplier mention (see _FOREIGN_MANUFACTURER_MARKERS);
    phrase-form country names count as-is.
    """
    folded = tr_fold(f"{title or ''} {abstract or ''} {keywords or ''}")
    if any(p in folded for p in _FOREIGN_PHRASES):
        return True
    present = _base_tokens(folded) & _FOREIGN_TOKENS
    if not present:
        return False
    for tok in present:
        for m in re.finditer(rf"\b{re.escape(tok)}\b", folded):
            window = _tokens(folded[max(0, m.start() - 60) : m.end() + 60])
            parts = {p for t in window for p in t.split("-")}
            if not (parts & _FOREIGN_MANUFACTURER_MARKERS):
                return True
    return False


# Strong-term gate for the article lane: at least one co-occurrence of
# a non-weak lexicon term (single or phrase) in TITLE+KEYWORDS. The
# abstract field is excluded on purpose: its weak-term prose dragged
# every false positive over the score threshold (id 38 scored 8.28
# with zero strong terms present).
STRONG_TERM_MIN = 1

# UPDATE batch size for the scoring pass (bounded write buffer).
_SCORE_BATCH = 1000

# Read batch size for streaming scans (bounded read buffer).
_SCAN_BATCH = 1000


# Relation categories (user taxonomy, 18 Oct): which axis connects the
# article to water. Multi-label by design — a reservoir fisheries study
# is ecology AND human use. Folded; same token machinery as the lexicon.
CATEGORY_TERMS: dict[str, tuple[str, ...]] = {
    # Aquatic ecosystem, biota, water state.
    "ekoloji": (
        "alg",
        "algler",
        "algae",
        "algal",
        "plankton",
        "planktonic",
        "planktonik",
        "fitoplankton",
        "phytoplankton",
        "zooplankton",
        "fish",
        "fishes",
        "balik",
        "alabalik",
        "trout",
        "benthic",
        "bentik",
        "diatom",
        "diatoms",
        "klorofil",
        "chlorophyll",
        "macrophyte",
        "makrofit",
        "ekosistem",
        "ecosystem",
        "habitat",
        "sucul",
        "fauna",
        "flora",
        "kopepod",
        "copepoda",
        "cladocera",
        "rotifer",
        "omurgasiz",
        "invertebrate",
        "makroomurgasiz",
        "macroinvertebrate",
        "su kalitesi",
        "water quality",
        "limnoloji",
        "limnology",
        "hidroloji",
        "hydrology",
    ),
    # Natural hazards involving water.
    "afet": (
        "flood",
        "flooding",
        "taskin",
        "sel",
        "kuraklik",
        "drought",
        "afet",
        "erozyon",
        "erosion",
        "heyelan",
        "landslide",
        "su baskini",
        "tasqin",
    ),
    # Human use and pressure: fisheries, energy, mining, irrigation,
    # transport, tourism. Pollution sits here (audit decision): the
    # source is human activity, even when the study measures the water's
    # state; "su kalitesi" stays in ecology for the state reading.
    "beseri": (
        "balikcilik",
        "fisheries",
        "fishery",
        "aquaculture",
        "yetistiricilik",
        "avcilik",
        "avlanma",
        "baraj",
        "dam",
        "rezervuar",
        "reservoir",
        "hidroelektrik",
        "hydroelectric",
        "hes",
        "sulama",
        "irrigation",
        "tarim",
        "agriculture",
        "agricultural",
        "maden",
        "mining",
        "petrol",
        "petroleum",
        "liman",
        "port",
        "gemi",
        "gemisi",
        "ulasim",
        "transport",
        "turizm",
        "tourism",
        "atik",
        "waste",
        "wastewater",
        "kirlilik",
        "pollution",
        "pollutant",
        "pollutants",
        "kirletici",
    ),
}

# Water-relevance weights (0-1, capped). Rationale: the TITLE carries
# the article's declared topic (strongest single evidence), abstract/
# keywords support it, a named water body is strong anywhere, and a
# journal-prior weak hit is the weakest accepted lane.
_REL_TITLE_STRONG = 0.45
_REL_ABSTRACT_STRONG = 0.25
_REL_NAME = 0.30
_REL_PRIOR_WEAK = 0.15


# Flat view of the category terms for the any-signal check.
_CATEGORY_TERMS_FLAT = frozenset(t for terms in CATEGORY_TERMS.values() for t in terms)


def classify_relation(title: str, abstract: str, keywords: str) -> dict[str, int]:
    """Category hit counts for one article (categories with >=1 hit).

    Args:
        title: Article title.
        abstract: Article abstract.
        keywords: Keyword JSON text.

    Returns:
        Mapping category -> hit count, empty when nothing matches.
    """
    folded = tr_fold(f"{title or ''} {abstract or ''} {keywords or ''}")
    cats: dict[str, int] = {}
    for cat, terms in CATEGORY_TERMS.items():
        hits = _term_hits(terms, folded, substring=True)
        if hits:
            cats[cat] = len(hits)
    return cats


def _water_relevance(
    title: str,
    abstract: str,
    *,
    title_lexicon: bool,
    title_named: bool,
    any_title_kw_signal: bool,
    named_anywhere: bool,
    boosted: bool,
) -> float:
    """Normalized 0-1 water relevance from the computed signals.

    Additive, capped: title evidence dominates, abstract-level evidence
    and named bodies support, a journal-prior boost is the floor. A
    selected article can never score 0 (every acceptance lane adds).

    Args:
        title: Article title (scanned for category evidence).
        abstract: Article abstract (scanned for category evidence).
        title_lexicon: Strong lexicon term in the title.
        title_named: Multi-token body name in the title.
        any_title_kw_signal: Lexicon or name hit in title+keywords.
        named_anywhere: Multi-token body name in title or keywords.
        boosted: Journal-prior lane accepted.

    Returns:
        Relevance in [0, 1].
    """
    rel = 0.0
    if title_lexicon or title_named:
        rel += _REL_TITLE_STRONG
    if any_title_kw_signal:
        rel += 0.15
    if identify_any_in_text(abstract):
        rel += _REL_ABSTRACT_STRONG
    if named_anywhere:
        rel += _REL_NAME
    if boosted:
        rel += _REL_PRIOR_WEAK
    return min(1.0, rel)


def identify_any_in_text(text: str) -> bool:
    """True when the text carries any category or lexicon signal.

    Args:
        text: Any metadata field.

    Returns:
        True on any hit.
    """
    if _any_lexicon_hit("", text, ""):
        return True
    folded = tr_fold(text or "")
    return bool(_term_hits(_CATEGORY_TERMS_FLAT, folded, substring=True))


def _any_lexicon_hit(title: str, abstract: str, keywords: str) -> bool:
    """Any lexicon signal anywhere (weakest acceptance floor).

    Args:
        title: Article title.
        abstract: Article abstract.
        keywords: Keyword JSON text.

    Returns:
        True when any folded lexicon term or phrase appears.
    """
    folded = tr_fold(f"{title or ''} {abstract or ''} {keywords or ''}")
    if _term_hits(_ALL_TERMS, folded):
        return True
    return any(p in folded for p in _phrases())


def _water_support(ctx: set[str], folded: str) -> bool:
    """True when context carries a specific water sense.

    Args:
        ctx: Folded tokens from all metadata fields.
        folded: Folded concatenation of the same fields, for phrases.

    Returns:
        True on a water body, water science, water quality or aquatic
        context term/phrase. Bare "su"/"water" does not count.
    """
    if ctx & _WATER_CONTEXT:
        return True
    return any(p in folded for p in _WATER_CONTEXT_PHRASES)


def _apply_guards(hits: set[str], ctx: set[str], folded: str) -> set[str]:
    """Drop strong terms whose competing sense is the actual subject.

    Args:
        hits: Strong terms/phrases found in the selected fields.
        ctx: Folded tokens from title, abstract and keywords.
        folded: Folded concatenation of the same fields.

    Returns:
        The subset whose water reading survives the context guards.
    """
    out = set(hits)
    if any(p in folded for p in _REGION_LAKE_PHRASES):
        out -= {"gol", "goller", "golu", "lake", "lakes"}
    if ctx & _FOOTBALL_CONTEXT:
        out -= {"gol", "goller"}
    if (
        out
        & {
            "salinity",
            "tuzluluk",
            "drought",
            "kuraklik",
            "hidroloji",
            "hydrology",
            "chlorophyll",
            "klorofil",
        }
        and (ctx & _SOIL_PLANT_CONTEXT)
        and not _water_support(ctx, folded)
    ):
        out -= {
            "salinity",
            "tuzluluk",
            "drought",
            "kuraklik",
            "hidroloji",
            "hydrology",
            "chlorophyll",
            "klorofil",
        }
    if out & {"sulama", "irrigation"} and not _water_support(ctx, folded):
        out -= {"sulama", "irrigation"}
    if (
        out & _FISH_TERMS
        and ((ctx & _FOOD_ART_CONTEXT) or any(p in folded for p in _FOOD_ART_PHRASES))
        and not (ctx & _AQUATIC_ECOLOGY_CONTEXT)
    ):
        out -= _FISH_TERMS
    if out & {"marine", "ocean"} and (
        ctx & (_CULTURAL_MARINE_CONTEXT | _MINING_CONTEXT | _MARINE_TECH_CONTEXT)
    ):
        out -= {"marine", "ocean"}
    elif out & {"marine", "ocean"}:
        accept = (ctx - {"marine", "ocean"}) & _MARINE_ACCEPT_CONTEXT
        if (ctx & _MARINE_REJECT_CONTEXT) and not accept:
            out -= {"marine", "ocean"}
    if out & {"mercan", "coral"} and not (ctx & _CORAL_ACCEPT_CONTEXT):
        out -= {"mercan", "coral"}
    if (
        out & {"water resources", "su kaynaklari"}
        and (ctx & _SOIL_PLANT_CONTEXT)
        and not (out - {"water resources", "su kaynaklari"})
        and not (ctx & _WATER_CONTEXT)
    ):
        out -= {"water resources", "su kaynaklari"}
    if (
        out & {"golet", "pond", "ponds"}
        and (ctx & _PARK_CONTEXT)
        and not (ctx & (_WATER_CONTEXT - {"golet", "pond", "ponds"}))
    ):
        out -= {"golet", "pond", "ponds"}
    # Karst geomorphology/soil microbiology is not water unless a
    # groundwater/spring/lake context makes it karst hydrology.
    if "karst" in out and not _water_support(ctx, folded):
        out.discard("karst")
    if out & {"freshwater", "tatlisu"} and ctx & _MINING_CONTEXT:
        out -= {"freshwater", "tatlisu"}
    if out & {"flood", "taskin"} and (ctx & _FLOOD_REJECT_CONTEXT):
        out -= {"flood", "taskin"}
    if out & {"coast", "coastal"} and (
        (ctx & _COAST_REJECT_CONTEXT)
        or (ctx & _LITERATURE_CONTEXT)
        or not (ctx & _COAST_ACCEPT_CONTEXT)
    ):
        out -= {"coast", "coastal"}
    # "kıyı suları" is a legal/geographic phrase that also appears in
    # maritime transport and finance papers. Without a separate water
    # sense (quality, biota, pollution) it is not a water subject.
    if "kiyi sulari" in out and (ctx & _COAST_REJECT_CONTEXT):
        reduced = ctx - {
            "kiyi",
            "coast",
            "coastal",
            "deniz",
            "sea",
            "karadeniz",
            "ege",
            "marmara",
            "akdeniz",
        }
        if not _water_support(reduced, folded):
            out.discard("kiyi sulari")
    if "su urunleri" in out and ctx & _SURUN_REJECT_CONTEXT:
        out.discard("su urunleri")
    if "aquatic" in out and ctx & _EXERCISE_CONTEXT:
        out.discard("aquatic")
    return out


def _guarded_strong_hits(
    title: str,
    abstract: str,
    keywords: str,
    *,
    fields: tuple[str, ...] = ("title", "abstract"),
) -> set[str]:
    """Strong water terms in the chosen fields, context-guarded.

    Args:
        title: Article title.
        abstract: Article abstract.
        keywords: Keyword JSON text.
        fields: Which fields contribute evidence. Article lane uses
            title+keywords; the prior lane uses title+abstract.

    Returns:
        Guarded strong terms/phrases.
    """
    folded = {
        "title": tr_fold(title or ""),
        "abstract": tr_fold(abstract or ""),
        "keywords": tr_fold(keywords or ""),
    }
    all_text = " ".join(folded.values())
    ctx = _tokens(all_text)
    hits: set[str] = set()
    for field in fields:
        hits |= _term_hits(_STRONG_TERMS, folded[field])
        hits |= {p for p in _phrases() if p in folded[field]}
    return _apply_guards(hits, ctx, all_text)


def _any_strong_hit(title: str, abstract: str, keywords: str) -> bool:
    """Strong, context-guarded water signal in title or abstract.

    The journal-prior lane's evidence test. Weak/maritime terms are
    rejected by design (see _PRIOR_REJECTED); "water"/"irrigation" are
    accepted only from the title, where they state the subject.

    Args:
        title: Article title.
        abstract: Article abstract.
        keywords: Keyword JSON text (context only).

    Returns:
        True when a guarded strong term, phrase, or title-only weak term
        hits.
    """
    if _guarded_strong_hits(title, abstract, keywords):
        return True
    return bool(_term_hits(_PRIOR_TITLE_ONLY_WEAK, tr_fold(title or "")))


def _token_hit(term: str, tokens: set[str]) -> bool:
    """Token match with Turkish-suffix tolerance for longer terms.

    Exact hit, or (for terms of 5+ chars) a token starting with the
    term: "taşkın" must fire "taşkınlar"; "sel" must not fire "selam".
    Two Turkish-specific fixes from the Nov 2026 audit:

    - Final k softens to ğ before a vowel ("balık" -> "balığı",
      "alabalık" -> "alabalığı"); prefix matching alone missed every
      suffixed form because the folded stems differ (balik/balig).
    - "diatom" must not prefix-fire "diatomit" (diatomite bricks).

    Args:
        term: Folded lexicon term.
        tokens: Folded tokens of the scanned field.

    Returns:
        True when the term matches.
    """
    if term in tokens:
        return True
    if term.endswith("k") and len(term) >= 4:
        softened = term[:-1] + "g"
        if any(t.startswith(softened) for t in tokens):
            return True
    if term in _EXACT_ONLY:
        return False
    if term == "diatom":
        return any(t.startswith(term) and not t.startswith("diatomit") for t in tokens)
    return len(term) >= 5 and any(t.startswith(term) for t in tokens)


def _body_mentions(part: str, name_index) -> list[str]:
    """Multi-token confident body names in one field.

    Single tokens ("Gediz" the battle, "Dicle" a surname, "Ergene" a
    city) are overwhelmingly non-water in metadata; the journal and
    lexicon lanes carry the rest.

    Args:
        part: Field text (title or keywords).
        name_index: Compiled gazetteer variants.

    Returns:
        Matched mention strings, in position order.
    """
    from hydroindex_core.match import find_mentions

    return [
        m["mention_text"]
        for m in find_mentions(part or "", name_index, fuzzy=False)
        if m["confidence"] >= 0.8 and " " in m["mention_text"]
    ]


def _strong_hits(
    title: str, keywords: str, name_index
) -> tuple[set[str], list[str], set[str], list[str]]:
    """Guarded lexicon and name hits for (title+keywords), plus title.

    Strong-term gate for the article lane: at least one co-occurrence of
    a non-weak lexicon term (single or phrase) in TITLE+KEYWORDS — the
    abstract is excluded on purpose, its weak-term prose dragged every
    false positive over the old score cutoff. Context guards may remove
    a hit whose competing sense is the actual subject (football "gol",
    soil "tuzluluk", food "balık"). The title-only pair feeds the
    relevance score.

    Args:
        title: Article title.
        keywords: Keyword JSON text.
        name_index: Compiled gazetteer variants.

    Returns:
        (lexicon over title+keywords, names over title+keywords,
        lexicon over title, names over title).
    """
    lexicon = _guarded_strong_hits(title, "", keywords, fields=("title", "keywords"))
    title_lexicon = _guarded_strong_hits(title, "", keywords, fields=("title",))
    named_title = _body_mentions(title or "", name_index)
    return (
        lexicon,
        named_title + _body_mentions(keywords or "", name_index),
        title_lexicon,
        named_title,
    )


def _turkiye_anchor(
    title: str,
    abstract: str,
    keywords: str,
    anchor_index,
    *,
    ignore_abstract: bool = False,
) -> bool:
    """True when metadata anchors the article to Turkish waters.

    Cheap token pass first (provinces, Türkiye/Anadolu/sea names), then
    confident body names from the STRICT index — full Turkish names and
    hand-listed aliases only. Generated English aliases are inference
    ("Volta River" from "Volta Deresi"), so a Ghana study cannot use one
    to prove a Turkish study area. Used only when a foreign anchor
    exists: the comparative-study escape.

    Args:
        title: Article title.
        abstract: Article abstract.
        keywords: Keyword JSON text.
        anchor_index: Gazetteer variants compiled without generated
            aliases.
        ignore_abstract: Drop the abstract from the anchor search. A
            foreign study area named in keywords must not be rescued by
            an incidental Turkish province in the prose (e.g. Trabzon
            in a Devne-Varna canal history).

    Returns:
        True when a Turkish province, country/sea token, phrase or
        strict body name appears.
    """
    from hydroindex_core.match import find_mentions

    fields = (title, keywords) if ignore_abstract else (title, abstract, keywords)
    folded = tr_fold(" ".join(field or "" for field in fields))
    toks = _base_tokens(folded)
    if toks & _TR_PROVINCES or toks & _TR_EXTRA_TOKENS:
        return True
    if any(p in folded for p in _TR_PHRASE_ANCHORS):
        return True
    for field in (title, keywords):
        if any(
            m["confidence"] >= 0.8 and " " in m["mention_text"]
            for m in find_mentions(field or "", anchor_index, fuzzy=False)
        ):
            return True
    if ignore_abstract:
        return False
    return any(
        m["confidence"] >= 0.8 and " " in m["mention_text"]
        for m in find_mentions(abstract or "", anchor_index, fuzzy=False)
    )


def _select_article(
    *,
    title: str,
    abstract: str,
    keywords: str,
    journal_prior: bool,
    journal_name: str,
    name_index,
    anchor_index,
) -> tuple[bool, str, bool, bool, bool, bool, bool]:
    """Apply the article evidence and scope gates to one metadata row.

    Args:
        title: Article title.
        abstract: Article abstract.
        keywords: Keyword JSON text.
        journal_prior: Journal-level BM25 flag.
        journal_name: Journal display name (strong-prior test).
        name_index: Gazetteer variants with generated aliases.
        anchor_index: Gazetteer variants without generated aliases.

    Returns:
        (is_candidate, reason, boosted, article_signal, title_lexicon,
        title_named, named_anywhere).
    """
    lexicon_hits, named_hits, title_lexicon, title_named = _strong_hits(title, keywords, name_index)
    # A named basin alone does not make a soil-physics paper a water
    # study ("Büyük Menderes Havzasında toprak sıkışması"). Name-only
    # selection survives when the title also carries a water process or
    # water-quality sense.
    if named_hits and not lexicon_hits:
        folded_fields = f"{tr_fold(title or '')} {tr_fold(keywords or '')}"
        ctx = _tokens(folded_fields)
        if (ctx & _SOIL_PLANT_CONTEXT) and not _water_support(ctx, folded_fields):
            named_hits = []
            title_named = []
    reason = ""
    if lexicon_hits:
        reason = "lexicon:" + ",".join(sorted(lexicon_hits)[:4])
    if named_hits:
        name_text = "name:" + ",".join(named_hits[:2])
        reason = f"{reason}|{name_text}" if reason else name_text
    article_signal = bool(reason)
    boosted = False
    # The journal prior is context, never a blanket pass. Abstract-only
    # evidence is allowed in two cases: the journal's own name declares
    # a water discipline, or the abstract carries at least two distinct
    # guarded water terms AND names a water body. One incidental abstract
    # word in a broad journal produced most of the fresh sample's false
    # positives; the second lane keeps a fish-parasite study in a broad
    # biology journal (two signals plus Lake Sapanca) while rejecting a
    # tourism paper that only mentions Van Gölü once.
    if not article_signal and journal_prior:
        prior_hits = _guarded_strong_hits(title, abstract, keywords)
        strong_prior = _strong_journal(journal_name) and (
            prior_hits or _term_hits(_PRIOR_TITLE_ONLY_WEAK, tr_fold(title or ""))
        )
        body_prior = len(prior_hits) >= 2 and _body_mentions(abstract or "", name_index)
        if strong_prior or body_prior:
            boosted = True
            reason = "prior:strong"
    is_candidate = article_signal or boosted
    if is_candidate and _conflict_title(title):
        is_candidate = False
        reason = "reject:conflict"
    elif (
        is_candidate
        and _foreign_anchor(title, abstract, keywords)
        and not _turkiye_anchor(
            title,
            abstract,
            keywords,
            anchor_index,
            ignore_abstract=_foreign_anchor(title, "", keywords),
        )
    ):
        # User scope (18 Oct): water outside Turkey is out, but
        # geography-neutral work stays and a Turkey/foreign comparison
        # keeps its Turkish side.
        is_candidate = False
        reason = "reject:geo"
    return (
        is_candidate,
        reason,
        boosted,
        article_signal,
        bool(title_lexicon),
        bool(title_named),
        bool(named_hits),
    )


def score_articles(conn: sqlite3.Connection) -> dict:
    """Score all articles from title+abstract+keywords, flag candidates.

    Second discovery lane: catches stray water articles in journals the
    journal-level gate rejected. Two streaming passes — the first
    gathers document frequencies (O(lexicon) memory, no doc storage),
    the second scores and writes in bounded batches. BM25 ranks
    (relevance_score); acceptance comes from two evidence routes:

    1. the article's own signal — a strong lexicon term or phrase, or a
       confident multi-token body name, in title or keywords;
    2. a water-journal prior plus a strong term in title or abstract.

    Scope gates then apply to whatever was accepted (Türkiye anchor,
    conflict titles), and every decision — acceptance lane or reject
    reason — is recorded in selection_reason.

    Args:
        conn: SQLite connection.

    Returns:
        Dict with scored/candidates and reject counters.
    """
    if not conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]:
        return {
            "scored": 0,
            "candidates": 0,
            "rejected_conflict": 0,
            "rejected_geo": 0,
        }

    def _article_texts():
        cur = conn.execute("SELECT title, abstract, keywords FROM articles")
        while True:
            batch = cur.fetchmany(_SCAN_BATCH)
            if not batch:
                break
            for title, abstract, keywords in batch:
                yield tr_fold(f"{title or ''} {abstract or ''} {keywords or ''}")

    idf, avg_len = _corpus_stats(_article_texts())

    # Gazetteer lane: a named water body in title+keywords is the
    # strongest possible signal ("Sakarya Nehri" as a keyword). The
    # ledger lexicon never contains names, so without this lane the
    # gate is blind to river/lake names (recall probe, 18 Oct).
    from hydroindex_core.match import build_variants, entries_with_aliases

    name_rows = []
    for body_id, name, body_type in conn.execute(
        # Seas are naval-history magnets at metadata level ("Marmara'da
        # Deniz Nakliyatı"); the lexicon lane already excludes deniz/sea
        # for the same reason. Sea research still enters via its own
        # journals and the lexicon's marine terms.
        "SELECT id, name_tr, type FROM water_bodies WHERE type != 'sea'"
    ).fetchall():
        aliases = [
            a[0]
            for a in conn.execute(
                "SELECT alias FROM water_body_aliases WHERE water_body_id = ?",
                (body_id,),
            ).fetchall()
        ]
        name_rows.append((body_id, name, body_type, aliases))
    name_index = build_variants(entries_with_aliases(name_rows))
    # Strict index for the geo gate: no generated English aliases.
    anchor_index = build_variants(entries_with_aliases(name_rows, generated=False))

    scored = 0
    candidates = 0
    rejected_conflict = 0
    rejected_geo = 0
    pending: list[tuple] = []
    cur = conn.execute(
        "SELECT a.id, a.title, a.abstract, a.keywords, j.is_water_journal, j.name "
        "FROM articles a JOIN journals j ON j.id = a.journal_id"
    )
    while True:
        batch = cur.fetchmany(_SCAN_BATCH)
        if not batch:
            break
        for aid, title, abstract, keywords, journal_prior, journal_name in batch:
            score = journal_score(
                "", [f"{title or ''} {abstract or ''} {keywords or ''}"], idf, avg_len
            )
            (
                is_candidate,
                reason,
                boosted,
                article_signal,
                title_lexicon,
                title_named,
                named_anywhere,
            ) = _select_article(
                title=title,
                abstract=abstract,
                keywords=keywords,
                journal_prior=bool(journal_prior),
                journal_name=journal_name,
                name_index=name_index,
                anchor_index=anchor_index,
            )
            if reason == "reject:conflict":
                rejected_conflict += 1
            elif reason == "reject:geo":
                rejected_geo += 1
            cats = classify_relation(title, abstract, keywords)
            rel = _water_relevance(
                title,
                abstract,
                title_lexicon=title_lexicon,
                title_named=title_named,
                any_title_kw_signal=article_signal,
                named_anywhere=named_anywhere,
                boosted=boosted and not article_signal,
            )
            cat_text = ",".join(f"{k}:{v}" for k, v in sorted(cats.items()))
            candidates += is_candidate
            scored += 1
            pending.append((score, 1 if is_candidate else 0, reason, cat_text, rel, aid))
            if len(pending) >= _SCORE_BATCH:
                conn.executemany(
                    "UPDATE articles SET relevance_score = ?, is_water_candidate = ?,"
                    " selection_reason = ?, relation_categories = ?, water_relevance = ?"
                    " WHERE id = ?",
                    pending,
                )
                pending = []
    if pending:
        conn.executemany(
            "UPDATE articles SET relevance_score = ?, is_water_candidate = ?,"
            " selection_reason = ?, relation_categories = ?, water_relevance = ?"
            " WHERE id = ?",
            pending,
        )
    conn.commit()
    return {
        "scored": scored,
        "candidates": candidates,
        "rejected_conflict": rejected_conflict,
        "rejected_geo": rejected_geo,
    }
