"""Tests for taxonomic resolution (mocked HTTP, temp DB)."""

import httpx
import pytest
from hydroindex_extract.taxonomy import (
    gbif_match,
    link_paper_species,
    resolve_species,
    worms_match,
)
from src.storage import init_db


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_gbif_exact_match():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "usageKey": 123,
                "scientificName": "Cyprinus carpio",
                "rank": "SPECIES",
                "kingdom": "Animalia",
                "matchType": "EXACT",
            },
        )

    rec = gbif_match(_client(handler), "Cyprinus carpio")
    assert rec is not None
    assert (rec["taxon_id"], rec["source"]) == ("gbif:123", "gbif")
    assert rec["rank"] == "species"


def test_gbif_rejects_none_match():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"matchType": "NONE"})

    assert gbif_match(_client(handler), "Ceza Hukuku") is None


def test_gbif_rejects_fuzzy_guess():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"usageKey": 9, "scientificName": "X", "matchType": "FUZZY"}
        )

    assert gbif_match(_client(handler), "Xyz") is None


def test_gbif_rejects_kingdom_level():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "usageKey": 1,
                "scientificName": "Animalia",
                "rank": "KINGDOM",
                "matchType": "EXACT",
            },
        )

    assert gbif_match(_client(handler), "Animalia") is None


@pytest.mark.parametrize(
    "name",
    ["Russia", "Nigeria", "Do Baehr, 2009", "Ara Lacepede, 1799", "Meri Rheims & Jäger, 2022"],
)
def test_context_names_are_rejected_before_http(name):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"matchType": "NONE"})

    assert gbif_match(_client(handler), name) is None
    assert calls == []


def test_gbif_rejects_higher_rank_by_default():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "usageKey": 9,
                "scientificName": "Ostracoda",
                "rank": "CLASS",
                "matchType": "HIGHERRANK",
                "confidence": 91,
            },
        )

    assert gbif_match(_client(handler), "Russia") is None


def test_worms_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        if "gbif" in str(request.url):
            return httpx.Response(200, json={"matchType": "NONE"})
        return httpx.Response(
            200,
            json=[
                {
                    "AphiaID": 127,
                    "scientificname": "Mugil cephalus",
                    "rank": "Species",
                    "kingdom": "Animalia",
                }
            ],
        )

    rec = resolve_species(_client(handler), "Mugil cephalus")
    assert rec is not None and rec["taxon_id"] == "worms:127"


def test_worms_empty_list_is_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    assert worms_match(_client(handler), "Hayali Balık") is None


def test_link_upserts_and_joins(tmp_path):
    conn = init_db(tmp_path / "t.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute("INSERT INTO articles (journal_id, title) VALUES (1, 't')")
    conn.commit()
    record = {
        "scientific_name": "Cyprinus carpio",
        "rank": "species",
        "taxon_id": "gbif:123",
        "kingdom": "Animalia",
        "source": "gbif",
    }
    first = link_paper_species(conn, 1, "sazan", record, page_no=3, quote="sazan balığı")
    second = link_paper_species(conn, 1, "sazan", record)
    assert first is not None and second is not None and first != second
    assert conn.execute("SELECT COUNT(*) FROM species").fetchone()[0] == 1
    row = conn.execute(
        "SELECT s.scientific_name, l.page_no, l.quote FROM paper_species l"
        " JOIN species s ON s.id = l.species_id ORDER BY l.id"
    ).fetchall()
    assert row[0][0] == "Cyprinus carpio" and row[0][1] == 3
    conn.close()


def test_taxonomy_schema_has_evidence_fields(tmp_path):
    conn = init_db(tmp_path / "schema.sqlite")
    species_columns = {row[1] for row in conn.execute("PRAGMA table_info(species)")}
    link_columns = {row[1] for row in conn.execute("PRAGMA table_info(paper_species)")}
    assert {
        "canonical_name",
        "match_type",
        "match_confidence",
        "taxonomic_status",
        "review_status",
        "evidence_method",
    } <= species_columns
    assert {"review_status", "evidence_method"} <= link_columns
    conn.close()


def test_link_stores_resolution_evidence(tmp_path):
    conn = init_db(tmp_path / "evidence.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute("INSERT INTO articles (journal_id, title) VALUES (1, 't')")
    conn.commit()
    record = {
        "scientific_name": "Cyprinus carpio",
        "canonical_name": "Cyprinus carpio",
        "rank": "species",
        "taxon_id": "gbif:123",
        "kingdom": "Animalia",
        "source": "gbif",
        "match_type": "EXACT",
        "match_confidence": 100,
        "taxonomic_status": "ACCEPTED",
    }
    link_paper_species(
        conn,
        1,
        "sazan",
        record,
        page_no=3,
        quote="sazan balığı",
        evidence_method="gbif-exact-v1",
    )
    row = conn.execute(
        "SELECT s.canonical_name, s.match_type, s.match_confidence, s.taxonomic_status,"
        " s.review_status, l.review_status, l.evidence_method FROM species s"
        " JOIN paper_species l ON l.species_id = s.id"
    ).fetchone()
    assert row == (
        "Cyprinus carpio",
        "EXACT",
        100,
        "ACCEPTED",
        "unverified",
        "unverified",
        "gbif-exact-v1",
    )
    conn.close()
