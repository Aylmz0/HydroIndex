"""Tests for water-topic scoring (deterministic, folded, gated)."""

import pytest
from src.storage import init_db
from src.topic import (
    TOPIC_SCORE_THRESHOLD,
    build_idf,
    calibrate_threshold,
    journal_score,
    score_articles,
    score_journals,
    validation_sample,
)
from src.tr_fold import tr_fold


@pytest.fixture
def conn():
    c = init_db(":memory:")
    yield c
    c.close()


def _idf_for(*docs: str) -> dict:
    return build_idf([tr_fold(d) for d in docs])


def test_deterministic():
    idf = _idf_for("göl hidroloji su kalitesi", "hukuk ceza mahkeme")
    a = journal_score("Su Dergisi", ["göl hidroloji"], idf)
    assert journal_score("Su Dergisi", ["göl hidroloji"], idf) == a


def test_water_outranks_unrelated():
    idf = _idf_for(
        "göl hidroloji su kalitesi ölçüm",
        "hukuk ceza mahkeme karar",
    )
    water = journal_score("Hukuk", ["göl hidroloji su kalitesi"], idf, avg_len=4)
    other = journal_score("Hukuk", ["hukuk ceza mahkeme"], idf, avg_len=4)
    assert water > other


def test_name_hit_counts_without_samples():
    idf = _idf_for("deniz", "hukuk")
    assert journal_score("Deniz Bilimleri Dergisi", [], idf) > journal_score(
        "Ceza Hukuku Dergisi", [], idf
    )


def test_folded_input_matches():
    idf = _idf_for("göl limnoloji", "sosyoloji")
    assert journal_score("X", ["GÖL LİMNOLOJİ"], idf) == journal_score("X", ["göl limnoloji"], idf)


def test_phrase_fragment_alone_scores_nothing():
    # "alan" divorced from "sulak alan" must not score (live-data lesson:
    # "bu alanda", "dersi alan", "kamusal alan" all misfired).
    idf = _idf_for("bu alanda bir calisma", "sosyoloji arastirma")
    assert journal_score("X", ["bu alanda bir çalışma"], idf) == 0.0


def test_phrase_match_scores():
    idf = _idf_for("sulak alan kus gozlemi", "sosyoloji arastirma")
    assert journal_score("X", ["sulak alan kuş gözlemi"], idf) > 0.0


def test_english_name_hit_counts():
    idf = _idf_for("botany research", "ceza hukuku")
    assert journal_score("Anatolian Journal of Botany", [], idf) > journal_score(
        "Ceza Hukuku Dergisi", [], idf
    )


def test_name_bonus_ignores_substrings():
    # Live-data lesson: "Bingöl" is not "göl", "Akdeniz"/"Denizli" are
    # not "deniz" — the name lane matches whole tokens only.
    idf = _idf_for("gol arastirma", "deniz arastirma", "sosyoloji")
    assert journal_score("Bingöl Üniversitesi Dergisi", [], idf) == 0.0
    assert journal_score("Akdeniz Araştırmaları Dergisi", [], idf) == 0.0
    assert journal_score("Denizli Eğitim Dergisi", [], idf) == 0.0


def test_empty_scores_zero():
    assert journal_score("", [], {}) == 0.0


def test_score_journals_gates_on_threshold(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su Ürünleri')")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('hukuk', 'Ceza Hukuku')")
    su = conn.execute("SELECT id FROM journals WHERE short_name='su'").fetchone()[0]
    hukuk = conn.execute("SELECT id FROM journals WHERE short_name='hukuk'").fetchone()[0]
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords) VALUES (?, 't', ?, ?)",
        (su, "göl hidroloji su kalitesi ölçüm analizi", '["göl", "hidroloji"]'),
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords) VALUES (?, 't', ?, ?)",
        (hukuk, "ceza mahkeme karar temyiz hukuku", '["ceza"]'),
    )
    conn.commit()
    stats = score_journals(conn, threshold=TOPIC_SCORE_THRESHOLD)
    assert stats["scored"] == 2
    flags = {
        r[0]: r[1]
        for r in conn.execute("SELECT short_name, is_water_journal FROM journals").fetchall()
    }
    assert flags["su"] == 1
    assert flags["hukuk"] == 0


def test_calibrate_threshold_separates():
    out = calibrate_threshold([0.2, 0.4, 5.0, 6.0], [False, False, True, True])
    assert out["f1"] == 1.0
    assert out["precision"] == 1.0 and out["recall"] == 1.0
    assert 0.4 < out["threshold"] < 5.0


def test_calibrate_threshold_rejects_misaligned():
    with pytest.raises(ValueError):
        calibrate_threshold([1.0], [])


def test_calibrate_threshold_empty():
    out = calibrate_threshold([], [])
    assert out["threshold"] == TOPIC_SCORE_THRESHOLD
    assert out["f1"] == 0.0


def test_validation_sample_reproducible(conn):
    for i in range(5):
        conn.execute(
            "INSERT INTO journals (short_name, name) VALUES (?, ?)", (f"j{i}", f"Dergi {i}")
        )
    conn.commit()
    first = validation_sample(conn, n=3, seed=7)
    assert validation_sample(conn, n=3, seed=7) == first
    assert len(first) == 3
    assert set(first[0]) == {"short_name", "name", "topic_score"}
    assert len(validation_sample(conn, n=99, seed=7)) == 5


def _seed_stray(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('hukuk', 'Ceza Hukuku')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords, oai_identifier) "
        "VALUES (1, 'Van Gölü su seviyesi', "
        "'Van Gölü su seviyesi hidroloji ölçüm analizi', '[\"göl\", \"hidroloji\"]', 'oai:s/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords, oai_identifier) "
        "VALUES (1, 'Ceza mahkemesi', 'Ceza mahkemesi karar temyiz usul', '[\"ceza\"]', 'oai:s/2')"
    )
    # Background noise stabilizes IDF the way a production corpus does.
    noise = "Ceza mahkemesi karar temyiz usul duruşma"
    for i in range(20):
        conn.execute(
            "INSERT INTO articles (journal_id, title, abstract, oai_identifier) "
            "VALUES (1, ?, ?, ?)",
            (noise, noise, f"oai:noise/{i}"),
        )
    conn.commit()


def test_score_articles_catches_stray_in_rejected_journal(conn):
    _seed_stray(conn)
    stats = score_articles(conn)
    assert stats["scored"] == 22
    flags = {
        r[0]: (r[1], r[2])
        for r in conn.execute(
            "SELECT oai_identifier, is_water_candidate, relevance_score FROM articles"
        ).fetchall()
    }
    assert flags["oai:s/1"][0] == 1
    # BM25 separation: the stray outscores every noise article (all
    # exactly 0.0); relevance_score ranks, it does not gate.
    assert flags["oai:s/1"][1] > 2.0
    assert flags["oai:s/2"] == (0, 0.0)


def test_article_gate_requires_strong_terms(conn):
    # Only weak terms in title+keywords ("tarım" in a labor-sociology
    # abstract scored 8.28 live) must not fabricate a candidate even
    # when the BM25 score passes the threshold.
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('sos', 'Sosyoloji')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords) "
        "VALUES (1, 'Mevsimlik Tarım İşçiliği', 'tarım çevre tarım çevre tarım', '[\"tarım\"]')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords) "
        "VALUES (1, 'Eğirdir Gölü Makrofitleri', 'göl hidroloji Isparta', '[\"göl\"]')"
    )
    conn.commit()
    score_articles(conn)
    flags = [
        r[0]
        for r in conn.execute("SELECT title FROM articles WHERE is_water_candidate = 1").fetchall()
    ]
    assert flags == ["Eğirdir Gölü Makrofitleri"]


def test_article_gate_rejects_naval_ambiguity(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tarih', 'Tarih')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords) "
        "VALUES (1, 'Çanakkale Deniz Savaşı', '[\"deniz\"]')"
    )
    conn.commit()
    score_articles(conn)
    assert (
        conn.execute("SELECT COUNT(*) FROM articles WHERE is_water_candidate = 1").fetchone()[0]
        == 0
    )


def test_prior_lane_requires_strong_title_or_abstract_evidence(conn):
    # Two rules stack here: the journal is context, not a blanket pass
    # (keyword-only terms never select), and weak terms ("çevre",
    # "ekoloji") no longer suffice anywhere — the 18 Oct per-article
    # audit showed they admitted nine social-science/AI papers. Abstract
    # evidence is allowed only when the journal's own name declares a
    # water discipline (Nov 2026 precision audit); a broad social-science
    # prior no longer opens the lane. Strong terms still select from the
    # abstract; "water" still selects from the title.
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su Araştırmaları')")
    conn.execute("UPDATE journals SET is_water_journal = 1 WHERE short_name = 'su'")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Mermer İşletmeleri Pazarlaması', '[\"ekoloji\"]', 'oai:p/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Çevre Sosyolojisi', '[]', 'İnsan-doğa ilişkisi ve çevre etiği incelendi', 'oai:p/2')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Kıyı Yerleşimleri', '[]', 'Gölde alg patlaması gözlendi; Türkiye', 'oai:p/3')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Permanent Solution to Water Conservation', '[]', 'Türkiye için eğitim programı önerildi', 'oai:p/4')"
    )
    conn.commit()
    score_articles(conn)
    flags = {
        r[0]: r[1] for r in conn.execute("SELECT oai_identifier, is_water_candidate FROM articles")
    }
    assert flags["oai:p/1"] == 0  # keyword-only weak term
    assert flags["oai:p/2"] == 0  # weak term in the abstract only
    assert flags["oai:p/3"] == 1  # strong term in the abstract
    assert flags["oai:p/4"] == 1  # title-only weak "water"


def _flags(conn) -> dict[str, int]:
    return {
        r[0]: r[1] for r in conn.execute("SELECT oai_identifier, is_water_candidate FROM articles")
    }


def test_football_gol_is_not_a_lake(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('spor', 'Spor Bilimleri')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Futbol Maçında Gol Tahmini', '[\"gol\", \"futbol\"]', 'oai:g/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:g/1"] == 0


def test_diatomite_is_not_diatom(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('insaat', 'İnşaat')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Diyatomit Esaslı Tuğlalar', '[\"diatomit\", \"tuğla\"]', 'oai:d/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:d/1"] == 0


def test_soil_salinity_is_not_water(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('ziraat', 'Ziraat')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Tuzluluk ve Çimlenme', '[\"tuzluluk\", \"toprak\", \"çimlenme\"]', 'oai:s/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:s/1"] == 0


def test_irrigation_needs_a_second_water_term(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('ziraat', 'Ziraat')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Çilek Sulama Seviyeleri', '[\"sulama\", \"çilek\"]', 'oai:i/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Sulama Kanalı Optimizasyonu', '[\"sulama\", \"kanal\"]', 'oai:i/2')"
    )
    conn.commit()
    score_articles(conn)
    flags = _flags(conn)
    assert flags["oai:i/1"] == 0
    assert flags["oai:i/2"] == 1


def test_broad_prior_with_one_abstract_word_rejected(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('sos', 'Sosyoloji')")
    conn.execute("UPDATE journals SET is_water_journal = 1 WHERE short_name = 'sos'")
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords, oai_identifier) VALUES "
        "(1, 'Kış Turizmi', 'Van Gölü çevresinde kış turizmi', '[]', 'oai:b/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:b/1"] == 0


def test_generated_alias_is_not_a_turkey_anchor(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('jeo', 'Jeoloji')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Volta Deresi', 'river', 'seed')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords, oai_identifier) VALUES "
        "(1, 'Lower White Volta River Basin', 'A study in Ghana',"
        " '[\"groundwater\", \"river\"]', 'oai:v/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:v/1"] == 0


def test_junk_body_name_never_selects(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('maden', 'Maden')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Taş Ocağı', 'lake', 'seed')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Taş Ocağı ve Ağır Metal', '[]', 'oai:j/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:j/1"] == 0


def test_water_prefix_does_not_fire_waterproofing(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su Araştırmaları')")
    conn.execute("UPDATE journals SET is_water_journal = 1 WHERE short_name = 'su'")
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords, oai_identifier) VALUES "
        "(1, 'Waterproofing Admixture for Concrete', 'Cement and aggregate', '[]', 'oai:w/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:w/1"] == 0


def test_fish_processing_stays_but_art_drops(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('limno', 'Limnoloji')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Füme Alabalık Raf Ömrü', '[\"alabalık\", \"raf ömrü\"]', 'oai:f/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Resim Sanatında Balık Temalı Natürmort', '[\"balık\", \"resim\"]', 'oai:f/2')"
    )
    conn.commit()
    score_articles(conn)
    flags = _flags(conn)
    assert flags["oai:f/1"] == 1
    assert flags["oai:f/2"] == 0


def test_context_guards_reject_off_topic_terms(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('genel', 'Genel Dergi')")
    cases = [
        ("oai:ctx/1", "Karst Jeomorfolojisi", '["karst"]'),
        ("oai:ctx/2", "Balık Tüketim Alışkanlıkları", '["balık", "tüketim"]'),
        ("oai:ctx/3", "Grafted Vine Chlorophyll", '["chlorophyll", "grape"]'),
        ("oai:ctx/4", "Autonomous Surface Vehicle Radar", '["marine", "radar", "autonomous"]'),
    ]
    for oai, title, keywords in cases:
        conn.execute(
            "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES (1, ?, ?, ?)",
            (title, keywords, oai),
        )
    conn.commit()
    score_articles(conn)
    flags = _flags(conn)
    assert all(flags[oai] == 0 for oai, _, _ in cases)


def test_november_retry_false_positives(conn):
    """New candidates from the failed-journal retry must stay out.

    A field-crop trial, a religious-history paper, freight/logistics
    studies, an Ishikawa "fish bone" keyword and a maritime-finance
    abstract all reached the selection with one ambiguous term. Each
    case here was a live false positive in the 12,009-candidate set.
    """
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('genel', 'Genel Dergi')")
    cases = [
        (
            "oai:nov/1",
            "Forage Yield of Ryegrass in the Black Sea Coastal Area",
            '["coast", "forage", "ryegrass"]',
            "",
        ),
        (
            "oai:nov/2",
            "Karadeniz Kıyılarında Dini ve Sosyal Hayat",
            '["coast", "tarih", "din"]',
            "",
        ),
        (
            "oai:nov/3",
            "Forecasting the Freight Index for Coaster Markets",
            '["coast", "freight", "coaster"]',
            "",
        ),
        (
            "oai:nov/4",
            "Coastal Logistics and Cargo Terminals",
            '["coast", "coastal", "logistics", "cargo"]',
            "",
        ),
        (
            "oai:nov/5",
            "Cost of Poor Quality in the Energy Sector",
            '["fish", "fish bone"]',
            "",
        ),
        (
            "oai:nov/6",
            "Deniz Yolu Taşımacılığının Finansal Analizi",
            '["kıyı suları", "finans", "taşımacılık"]',
            "kıyı suları ile ilgili finansal performans",
        ),
    ]
    for oai, title, keywords, abstract in cases:
        conn.execute(
            "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier)"
            " VALUES (1, ?, ?, ?, ?)",
            (title, keywords, abstract, oai),
        )
    conn.commit()
    score_articles(conn)
    flags = _flags(conn)
    assert all(flags[oai] == 0 for oai, _, _, _ in cases)


def test_foreign_keywords_ignore_incidental_turkish_prose(conn):
    """A foreign study area in keywords wins over a province in prose."""
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tar', 'Tarih')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        '(1, \'Devne-Varna Kanal Projesi\', \'["golu", "bulgaristan", "varna"]\','
        " 'Trabzon Rum Devleti döneminde Balkanlar', 'oai:foreign/1')"
    )
    conn.commit()
    score_articles(conn)
    flags = {
        r[0]: r[1] for r in conn.execute("SELECT oai_identifier, is_water_candidate FROM articles")
    }
    reasons = {
        r[0]: r[1] for r in conn.execute("SELECT oai_identifier, selection_reason FROM articles")
    }
    assert flags["oai:foreign/1"] == 0
    assert reasons["oai:foreign/1"] == "reject:geo"


def test_name_only_basin_needs_a_water_subject(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('ziraat', 'Ziraat')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Büyük Menderes', 'river', 'seed')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Büyük Menderes Havzasında Toprak Sıkışması', '[\"toprak\"]', 'oai:nb/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Büyük Menderes Havzasında Su Kalitesi', '[\"su kalitesi\"]', 'oai:nb/2')"
    )
    conn.commit()
    score_articles(conn)
    flags = _flags(conn)
    assert flags["oai:nb/1"] == 0
    assert flags["oai:nb/2"] == 1


def test_foreign_river_kiev_is_geo_rejected(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('cevre', 'Çevre')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'PCB in Drinking Waters of Dnieper River Basin in Kiev Region',"
        " '[\"river\"]', 'oai:kiev/1')"
    )
    conn.commit()
    score_articles(conn)
    assert _flags(conn)["oai:kiev/1"] == 0


def test_classify_relation_categories(conn):
    from src.topic import classify_relation

    cats = classify_relation(
        "Çanakkale'de taşkın riski", "Sel nedeniyle kuraklık dönemi", '["afet"]'
    )
    assert "afet" in cats
    cats = classify_relation(
        "Cyprinus carpio genetiği", "balık popülasyonu ve balıkçılık", '["balıkçılık"]'
    )
    assert "ekoloji" in cats and "beseri" in cats
    assert classify_relation("Mermer pazarlaması", "sosyal pazarlama", '["ekoloji"]') == {}


def test_score_articles_stores_categories_and_relevance(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, abstract, keywords, oai_identifier) VALUES "
        "(1, 'Lake Van fisheries', 'balıkçılık ve göl ekosistemi', '[\"balıkçılık\"]', 'oai:c/1')"
    )
    conn.commit()
    score_articles(conn)
    row = conn.execute(
        "SELECT relation_categories, water_relevance FROM articles WHERE oai_identifier='oai:c/1'"
    ).fetchone()
    assert "ekoloji" in row[0] and "beseri" in row[0]
    assert row[1] >= 0.45
    # Every selected article has non-zero relevance (acceptance lane
    # always contributes).
    zero = conn.execute(
        "SELECT COUNT(*) FROM articles WHERE is_water_candidate = 1 AND water_relevance <= 0"
    ).fetchone()[0]
    assert zero == 0


def test_balikesir_does_not_hit_balik(conn):
    # Regression: _EXACT_ONLY once held the unfolded "balık", so the
    # folded check never matched and prefix search let "Balıkesir"
    # fire "balik" (city planning article selected as water).
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('mimarlik', 'Mimarlık')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords) VALUES "
        "(1, 'Sustainable City Axes: Istanbul, Balıkesir, Bursa', '[\"city\"]')"
    )
    conn.commit()
    score_articles(conn)
    assert (
        conn.execute("SELECT COUNT(*) FROM articles WHERE is_water_candidate = 1").fetchone()[0]
        == 0
    )


def test_article_gate_name_lane_selects_named_body(conn):
    # Recall probe (18 Oct): a water article whose keywords name
    # "Sakarya Nehri" scored 0 on the lexicon (no term) and was missed.
    # A multi-token water-body name in title/keywords now selects on
    # its own. (The battle-history variant of this title is conflict
    # rejected now — see the scope-gate test.)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tarih', 'Tarih')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Sakarya Nehri', 'river', 'seed')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Sakarya Nehri su kalitesi', '[\"Sakarya Nehri\"]', 'oai:n/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, oai_identifier) VALUES "
        "(1, 'Gediz Taarruzu', '[\"Gediz\"]', 'oai:n/2')"
    )
    conn.commit()
    score_articles(conn)
    flags = {
        r[0]: r[1] for r in conn.execute("SELECT oai_identifier, is_water_candidate FROM articles")
    }
    assert flags["oai:n/1"] == 1
    # Single-token name in keywords stays out (province/surname noise).
    assert flags["oai:n/2"] == 0


def test_scope_gates_reject_foreign_waters_and_conflict_topics(conn):
    # User scope (18 Oct): Turkish waters only — foreign-water studies
    # drop even with strong signals ("Kalamazoo River", "river") — and
    # war/castle topics are out while water history stays in (Edirne
    # 18th-century floods keep candidacy).
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('limno', 'Limnoloji')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Sakarya Nehri', 'river', 'seed')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Heavy metals in the Kalamazoo River', '[\"river\"]',"
        " 'Samples from Michigan, USA', 'oai:x/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Meriç Nehri su kalitesi', '[\"river\"]', 'Edirne örnekleri', 'oai:x/2')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Sakarya Meydan Muharebesi', '[\"Sakarya Nehri\"]', 'Türkiye', 'oai:x/3')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Edirne Taşkınları (XVIII. Yüzyıl)', '[\"flood\"]',"
        " 'tarihsel taşkın kayıtları', 'oai:x/4')"
    )
    # Geography-neutral work (lab trial) stays; a Turkey/foreign
    # comparison keeps its Turkish side.
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Dietary protein requirements of zebrafish', '[\"fish\"]',"
        " 'A 60-day growth trial was conducted', 'oai:x/5')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Su kalitesi: Türkiye ve İran karşılaştırması', '[\"river\"]',"
        " 'İki ülkedeki nehirler', 'oai:x/6')"
    )
    # Manufacturer addresses are not study areas (Sigma, St. Louis, MO,
    # USA); a real foreign study area still drops.
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Antibacterial activity on fish pathogens', '[\"fish\"]',"
        " 'Reagents purchased from Sigma-Aldrich (St. Louis, MO, USA)', 'oai:x/7')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier) VALUES "
        "(1, 'Water quality of Lake Kivu', '[\"lake\"]',"
        " 'Samples from Rwanda, Central Africa', 'oai:x/8')"
    )
    conn.commit()
    stats = score_articles(conn)
    flags = {
        r[0]: r[1] for r in conn.execute("SELECT oai_identifier, is_water_candidate FROM articles")
    }
    reasons = {
        r[0]: r[1] for r in conn.execute("SELECT oai_identifier, selection_reason FROM articles")
    }
    assert flags["oai:x/1"] == 0 and reasons["oai:x/1"] == "reject:geo"
    assert flags["oai:x/2"] == 1
    assert flags["oai:x/3"] == 0 and reasons["oai:x/3"] == "reject:conflict"
    assert flags["oai:x/4"] == 1
    assert flags["oai:x/5"] == 1
    assert flags["oai:x/6"] == 1
    assert flags["oai:x/7"] == 1
    assert flags["oai:x/8"] == 0 and reasons["oai:x/8"] == "reject:geo"
    assert stats["rejected_geo"] == 2 and stats["rejected_conflict"] == 1


def test_score_articles_empty_db(conn):
    assert score_articles(conn) == {
        "scored": 0,
        "candidates": 0,
        "rejected_conflict": 0,
        "rejected_geo": 0,
    }


def test_pdf_wanted_truth_table(conn):
    from src.storage import pdf_wanted

    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su')")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('hukuk', 'Hukuk')")
    conn.execute("UPDATE journals SET is_water_journal = 1 WHERE short_name = 'su'")
    su = conn.execute("SELECT id FROM journals WHERE short_name='su'").fetchone()[0]
    hukuk = conn.execute("SELECT id FROM journals WHERE short_name='hukuk'").fetchone()[0]
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier, is_water_candidate) "
        "VALUES (?, 't', 'oai:jest-selected', 1)",
        (su,),
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier, is_water_candidate) "
        "VALUES (?, 't', 'oai:not-selected', 0)",
        (su,),
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier, is_water_candidate) "
        "VALUES (?, 't', 'oai:stray-selected', 1)",
        (hukuk,),
    )
    conn.commit()
    # Article-level selection: the persisted flag alone decides; the
    # journal prior never selects on its own.
    assert pdf_wanted(conn, "oai:jest-selected") is True
    assert pdf_wanted(conn, "oai:not-selected") is False
    assert pdf_wanted(conn, "oai:stray-selected") is True
    assert pdf_wanted(conn, "oai:missing") is False
