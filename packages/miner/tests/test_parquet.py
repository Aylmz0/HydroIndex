"""Tests for partitioned Parquet export."""

from __future__ import annotations

import polars as pl
import pytest
from src.exporter import export_articles_parquet
from src.storage import init_db


def _seed(conn) -> None:
    conn.execute("INSERT INTO journals (id, short_name, name) VALUES (1, 'ihad', 'Hukuk')")
    conn.execute("INSERT INTO journals (id, short_name, name) VALUES (2, 'suder', 'Su')")
    conn.execute(
        "INSERT INTO articles (id, journal_id, title, publication_date, oai_identifier) "
        "VALUES (1, 1, 'Makale I', '2024-01-01', 'oai:d:article/1')"
    )
    conn.execute(
        "INSERT INTO articles (id, journal_id, title, publication_date, oai_identifier) "
        "VALUES (2, 1, 'Makale II', '2023-06-15', 'oai:d:article/2')"
    )
    conn.execute(
        "INSERT INTO articles (id, journal_id, title, publication_date, oai_identifier) "
        "VALUES (3, 2, 'Türkçe Göl Çalışması', '2024-03-10', 'oai:d:article/3')"
    )
    conn.execute(
        "INSERT INTO articles (id, journal_id, title, publication_date, oai_identifier) "
        "VALUES (4, 2, 'Tarihsiz', '', 'oai:d:article/4')"
    )
    conn.execute("INSERT INTO authors (article_id, name) VALUES (1, 'Yazar, Ali')")
    conn.commit()


@pytest.fixture
def conn():
    c = init_db(":memory:")
    yield c
    c.close()


def _read_all(out):
    files = sorted(out.rglob("part-*.parquet"))
    assert files
    return pl.concat([pl.read_parquet(f) for f in files])


def test_partitions_by_slug_and_year(tmp_path, conn):
    _seed(conn)
    stats = export_articles_parquet(conn, tmp_path / "silver")
    assert stats["rows"] == 4
    assert (tmp_path / "silver" / "ihad" / "2024" / "part-0001.parquet").exists()
    assert (tmp_path / "silver" / "ihad" / "2023" / "part-0001.parquet").exists()
    assert (tmp_path / "silver" / "suder" / "2024" / "part-0001.parquet").exists()
    assert (tmp_path / "silver" / "suder" / "unknown" / "part-0001.parquet").exists()


def test_content_roundtrip(tmp_path, conn):
    _seed(conn)
    export_articles_parquet(conn, tmp_path / "silver")
    df = _read_all(tmp_path / "silver")
    assert len(df) == 4
    assert set(df.columns) >= {
        "slug",
        "article_id",
        "title",
        "authors",
        "date",
        "doi",
        "abstract",
        "keywords",
        "is_oa",
        "references_count",
    }
    gol = df.filter(pl.col("title") == "Türkçe Göl Çalışması")
    assert len(gol) == 1
    assert gol["authors"].to_list() == [[]]


def test_authors_and_doi_preserved(tmp_path, conn):
    _seed(conn)
    conn.execute("UPDATE articles SET doi='https://doi.org/10.1/x' WHERE id=1")
    conn.commit()
    export_articles_parquet(conn, tmp_path / "silver")
    df = _read_all(tmp_path / "silver")
    row = df.filter(pl.col("article_id") == "oai:d:article/1")
    assert row["doi"].to_list() == ["10.1/x"]
    assert row["authors"].to_list() == [["Yazar, Ali"]]


def test_empty_db_writes_nothing(tmp_path, conn):
    stats = export_articles_parquet(conn, tmp_path / "silver")
    assert stats == {"rows": 0, "files": 0, "partitions": 0}
    assert list((tmp_path / "silver").rglob("*.parquet")) == []


def test_idempotent_rerun(tmp_path, conn):
    _seed(conn)
    first = export_articles_parquet(conn, tmp_path / "silver")
    second = export_articles_parquet(conn, tmp_path / "silver")
    assert first == second
    assert len(list((tmp_path / "silver").rglob("part-*.parquet"))) == first["files"]
