"""Tests for dictionary water-body matching (tiers, overlaps, offsets)."""

from hydroindex_core.gazetteer import WATER_BODIES
from hydroindex_core.tr_fold import tr_fold
from hydroindex_extract.match import build_variants, find_mentions


def _vars():
    return build_variants(WATER_BODIES)


def _by_key(mentions, key):
    return [m for m in mentions if m["body_key"] == key]


def test_full_name_hit_with_suffix():
    mentions = find_mentions("Beyşehir Gölü'nde ölçüm yapıldı", _vars())
    hit = _by_key(mentions, "beysehir")
    assert len(hit) == 1
    assert (hit[0]["confidence"], hit[0]["method"]) == (0.95, "dict-full")
    assert hit[0]["mention_text"] == "Beyşehir Gölü"


def test_longest_wins_over_bare_inside():
    mentions = find_mentions("Tuz Gölü'nde tuzluluk arttı", _vars())
    tuz = _by_key(mentions, "tuz")
    assert len(tuz) == 1
    assert tuz[0]["method"] == "dict-full"


def test_bare_form_is_weak_evidence_only():
    # Spec's dictionary example covers bare "Beyşehir" as a matched form,
    # but it stays below the KB cut (city-confusion guard).
    mentions = find_mentions("Beyşehir'de hava güzeldi", _vars())
    hit = _by_key(mentions, "beysehir")
    assert len(hit) == 1
    assert (hit[0]["confidence"], hit[0]["method"]) == (0.35, "dict-bare")


def test_real_entity_beats_bare_collision():
    # "Sakarya" is both a hand bare head ("Sakarya Nehri") and a real
    # single-token entity: the entity wins at full confidence.
    entries = [
        {"key": "hand", "name_tr": "Sakarya Nehri", "aliases": []},
        {"key": "osm", "name_tr": "Sakarya", "aliases": []},
    ]
    hit = find_mentions("Sakarya'da ölçüm", build_variants(entries))
    assert [(m["body_key"], m["confidence"]) for m in hit] == [("osm", 0.95)]


def test_bare_inside_longer_word_does_not_fire():
    assert _by_key(find_mentions("tuzlu suda yüzdük", _vars()), "tuz") == []


def test_single_token_alias_inside_word_does_not_fire():
    # Live-data lesson: "arasında/araştırma" fired "Aras", mid-word
    # slices ("araş", "meric", "eğe") fired too. Single tokens need
    # boundaries; multi-token names keep suffix tolerance.
    assert _by_key(find_mentions("nehirler arasında karşılaştırma", _vars()), "aras") == []
    assert _by_key(find_mentions("Amerikan yöntemiyle ölçüldü", _vars()), "meric") == []
    assert (
        _by_key(find_mentions("Kızılırmak'ta ölçüm yapıldı", _vars()), "kizilirmak")[0]["method"]
        == "dict-full"
    )


def test_english_alias_hit():
    mentions = find_mentions("samples from Lake Van basin", _vars())
    hit = _by_key(mentions, "van")
    assert len(hit) == 1
    assert (hit[0]["confidence"], hit[0]["method"]) == (0.8, "dict-alias")


def test_typo_fires_fuzzy_lane():
    mentions = find_mentions("Kızılirmmak kıyısında kamp", _vars())
    hit = _by_key(mentions, "kizilirmak")
    assert len(hit) == 1
    assert hit[0]["method"] == "dict-fuzzy"
    assert 0.5 <= hit[0]["confidence"] <= 0.7


def test_fuzzy_rejects_truncated_token():
    # "Tarla" (field, 5) vs "Tarlak" (6): whole-token window scores
    # below cutoff — a real word, not a typo.
    entries = [{"key": "tarlak", "name_tr": "Tarlak", "aliases": []}]
    variants = build_variants(entries)
    assert find_mentions("tarla sahiplerinden", variants) == []


def test_fuzzy_rejects_citation_authors():
    # References list authors whose surname is one edit from a river
    # ("Çınar & Ergen (1999)"). Six-letter names never fuzzy-match
    # (short-variant gate); citation context is refused for the rest.
    entries = [{"key": "ergene", "name_tr": "Ergene", "aliases": []}]
    variants = build_variants(entries)
    assert find_mentions("Çınar & Ergen (1999) tarafından", variants) == []
    assert find_mentions("Ergenee nehrinde ölçüm", variants) == []


def test_fuzzy_long_name_in_citation_rejected():
    entries = [{"key": "kizilirmak", "name_tr": "Kızılırmak", "aliases": []}]
    variants = build_variants(entries)
    # Typo shape in a reference ("Kızılrmak, 2020") — citation gate.
    assert find_mentions("(Kızılrmak, 2020)", variants) == []
    # Same typo in prose fires.
    hits = find_mentions("Kızılrmak Basin verileri", variants)
    assert len(hits) == 1 and hits[0]["method"] == "dict-fuzzy"


def test_fuzzy_rejects_surname_prefix():
    # Live audit: "Gökçen Gökdereli" (author) fired "Gökdere" via fuzzy
    # insertion. Whole-token window + clean boundaries reject it.
    entries = [{"key": "gokdere", "name_tr": "Gökdere", "aliases": []}]
    variants = build_variants(entries)
    assert find_mentions("Gökçen Gökdereli yazdı", variants) == []
    hit = find_mentions("Gökderee kıyısında", variants)
    assert len(hit) == 1 and hit[0]["method"] == "dict-fuzzy"


def test_multi_token_needs_left_word_boundary():
    # 18 Oct audit: "Cellât Gölü" fired "At Gölü" as a substring. Multi
    # token names keep right-side suffix tolerance but need a clean left
    # boundary.
    entries = [{"key": "at", "name_tr": "At Gölü", "aliases": []}]
    variants = build_variants(entries)
    assert find_mentions("Cellât Gölü'nden Sağlık Ovası'na", variants) == []
    hit = find_mentions("At Gölü'nde ölçüm", variants)
    assert len(hit) == 1 and hit[0]["method"] == "dict-full"


def test_generic_body_name_is_mention_only():
    # "Gölcük" is a common noun ("little lake"): matching it everywhere
    # produced wrong links (Mogan Lake paper -> Gölcük). It stays a bare
    # mention and its aliases are ignored; never a link (conf < 0.5).
    entries = [{"key": "g", "name_tr": "Gölcük", "aliases": ["Gölcük Gölü"]}]
    variants = build_variants(entries)
    mentions = find_mentions("Gölcük &gt; Başpınar &gt; Yavrucak sıralaması", variants)
    assert mentions and all(m["method"] == "dict-bare" for m in mentions)
    assert all(m["confidence"] < 0.5 for m in mentions)


def test_expand_entry_aliases_adds_type_forms():
    from hydroindex_extract.match import expand_entry_aliases

    lake = expand_entry_aliases("Mogan Gölü", "lake", [])
    assert "mogan lake" in [tr_fold(a) for a in lake]
    assert "lake mogan" in [tr_fold(a) for a in lake]
    # Generic heads are left alone (no "gölcük lake").
    assert expand_entry_aliases("Gölcük", "lake", []) == []


def test_entries_with_aliases_skips_ambiguous_heads():
    # Two lake-type entities share the head "ladik": "lake ladik" would
    # be a coin flip (the Konya pond vs the Samsun lake), so no
    # generated alias is added for either. Same head across DIFFERENT
    # types is fine ("mogan lake" vs "mogan river").
    from hydroindex_extract.match import entries_with_aliases

    rows = [
        (1, "Ladik Gölü", "lake", []),
        (2, "Ladik Göleti", "lake", []),
        (3, "Mogan Gölü", "lake", []),
        (4, "Mogan Deresi", "river", []),
    ]
    entries = {e["key"]: {tr_fold(a) for a in e["aliases"]} for e in entries_with_aliases(rows)}
    assert "lake ladik" not in entries["wb:1"]
    assert "lake ladik" not in entries["wb:2"]
    assert "mogan lake" in entries["wb:3"]
    assert "mogan river" in entries["wb:4"]


def test_sinkhole_alias_links_karst_lake():
    from hydroindex_extract.match import entries_with_aliases

    entries = entries_with_aliases([(1, "Kızören Obruk Gölü", "lake", [])])
    hit = _by_key(find_mentions("Fauna of the Kızören Sinkhole", build_variants(entries)), "wb:1")
    assert len(hit) == 1 and hit[0]["method"] == "dict-alias"


def test_english_head_alias_links_reservoir():
    from hydroindex_extract.match import expand_entry_aliases

    entries = [
        {
            "key": "kayalikoy",
            "name_tr": "Kayalıköy Baraj Gölü",
            "aliases": expand_entry_aliases("Kayalıköy Baraj Gölü", "reservoir", []),
        }
    ]
    hit = _by_key(
        find_mentions(
            "Seasonal change of Kayalıköy Reservoir (Kırklareli)", build_variants(entries)
        ),
        "kayalikoy",
    )
    assert len(hit) == 1 and hit[0]["method"] == "dict-alias"


def test_sea_context_guard():
    from hydroindex_extract.match import sea_context_ok

    sea_text = tr_fold("Meriç Nehri, Ege Denizi'ne dökülür")
    start = sea_text.find("ege denizi")
    assert sea_context_ok(sea_text, start, start + len("ege denizi"))
    climate = tr_fold("Ege Bölgesi'nde yetişir ve Akdeniz iklimi görülür")
    start = climate.find("ege")
    assert not sea_context_ok(climate, start, start + 3)
    start = climate.find("akdeniz")
    assert not sea_context_ok(climate, start, start + len("akdeniz"))
    # English region phrasing ("Middle Black Sea Region") is a reject
    # even though it literally contains "sea".
    region = tr_fold("trout farms in the Middle Black Sea Region of Turkey")
    start = region.find("black sea")
    assert not sea_context_ok(region, start, start + len("black sea"))
    # ...but a real English sea context passes.
    salmon = tr_fold("Black Sea salmon migrate along the coast")
    start = salmon.find("black sea")
    assert sea_context_ok(salmon, start, start + len("black sea"))


def test_unrelated_text_is_clean():
    assert find_mentions("Ceza mahkemesi karar temyiz usul duruşma", _vars()) == []


def test_offsets_match_original_text():
    text = "Önce Kızılırmak, sonra Van Gölü incelendi"
    mentions = find_mentions(text, _vars())
    assert len(mentions) == 2
    for m in mentions:
        assert text[m["char_start"] : m["char_end"]] == m["mention_text"]
    assert [m["body_key"] for m in mentions] == ["kizilirmak", "van"]


def test_fold_preserves_offsets():
    for sample in ["İstanbul İznik", "Beyşehir Gölü'nün Âdeti Îyi", "Şırnak Ûniversite"]:
        assert len(tr_fold(sample)) == len(sample)
