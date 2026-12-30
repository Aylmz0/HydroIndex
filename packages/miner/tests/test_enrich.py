"""Tests for Crossref/OpenAlex enrichment (mocked HTTP)."""

import httpx
from src.enrich import crossref_meta, fill_article, openalex_meta
from src.storage import init_db


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_crossref_parses():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "title": ["Su Araştırması"],
                    "abstract": "<p>Özet</p>",
                    "published": {"date-parts": [[2023, 5, 1]]},
                    "reference-count": 12,
                }
            },
        )

    meta = crossref_meta(_client(handler), "10.1/x")
    assert meta is not None
    assert (meta["title"], meta["date"], meta["cites"]) == ("Su Araştırması", "2023-5-1", 12)


def test_crossref_404_is_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={})

    assert crossref_meta(_client(handler), "10.1/yok") is None


def test_openalex_inverted_index_rebuilt():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "title": "Water Study",
                "abstract_inverted_index": {"Water": [0], "study": [1]},
                "publication_date": "2022-01-15",
                "cited_by_count": 3,
            },
        )

    meta = openalex_meta(_client(handler), "10.1/x")
    assert meta is not None
    assert meta["abstract"] == "Water study"
    assert meta["date"] == "2022-01-15"


def test_enrich_fills_only_empties(tmp_path):
    conn = init_db(tmp_path / "e.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, doi, abstract) VALUES (1, 'T', '10.1/x', 'Var')"
    )
    conn.commit()
    assert fill_article(conn, 1, {"title": "Yeni", "abstract": "X", "date": "2020-01-01"}) is True
    row = conn.execute(
        "SELECT title, abstract, publication_date FROM articles WHERE id = 1"
    ).fetchone()
    assert row == ("T", "Var", "2020-01-01")
    assert fill_article(conn, 1, {"title": "", "abstract": "", "date": ""}) is False
    conn.execute("UPDATE articles SET abstract = '', publication_date = '' WHERE id = 1")
    conn.commit()
    assert fill_article(conn, 1, {"title": "T2", "abstract": "Özet", "date": "2021-02-03"}) is True
    row = conn.execute(
        "SELECT title, abstract, publication_date FROM articles WHERE id = 1"
    ).fetchone()
    assert row == ("T", "Özet", "2021-02-03")
    conn.close()
