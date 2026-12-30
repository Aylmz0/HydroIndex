"""Tests for cursor-based incremental harvest (httpx.MockTransport)."""

import asyncio

import httpx
import pytest
from src.crawler import (
    _is_token_error_xml,
    harvest_incremental,
    list_all_identifiers,
    parse_identifier_page,
)
from src.storage import get_cursor, init_db

PAGE1 = """<?xml version="1.0"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
  <ListIdentifiers>
    <header><identifier>oai:dergipark.org.tr:article/1</identifier>
      <datestamp>2026-07-05T00:00:00Z</datestamp></header>
    <header status="deleted"><identifier>oai:dergipark.org.tr:article/9</identifier>
      <datestamp>2026-07-05T01:00:00Z</datestamp></header>
    <header><identifier>oai:dergipark.org.tr:article/2</identifier>
      <datestamp>2026-07-06T00:00:00Z</datestamp></header>
    <resumptionToken>tok1</resumptionToken>
  </ListIdentifiers>
</OAI-PMH>
"""

PAGE2 = """<?xml version="1.0"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
  <ListIdentifiers>
    <header><identifier>oai:dergipark.org.tr:article/3</identifier>
      <datestamp>2026-07-08T00:00:00Z</datestamp></header>
    <resumptionToken />
  </ListIdentifiers>
</OAI-PMH>
"""

TOKEN_ERROR = """<?xml version="1.0"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
  <error code="badResumptionToken">Expired token</error>
</OAI-PMH>
"""

RECORD = """<?xml version="1.0"?>
<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">
  <GetRecord>
    <record>
      <header><identifier>ID</identifier><datestamp>2026-07-06T00:00:00Z</datestamp></header>
      <metadata><oai_dc:dc xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/"
        xmlns:dc="http://purl.org/dc/elements/1.1/">
        <dc:title>Water Study TITLE</dc:title>
        <dc:creator>Yazar, Ali</dc:creator>
        <dc:date>2024-03-01</dc:date>
        <dc:description>Göl hidroloji özeti</dc:description>
        <dc:subject>göl</dc:subject>
        <dc:language>tr</dc:language>
      </oai_dc:dc></metadata>
    </record>
  </GetRecord>
</OAI-PMH>
"""


@pytest.fixture
def conn():
    c = init_db(":memory:")
    yield c
    c.close()


def test_parse_identifier_page_skips_deleted_and_reads_token():
    items, token = parse_identifier_page(PAGE1)
    assert [i["oai_id"] for i in items] == [
        "oai:dergipark.org.tr:article/1",
        "oai:dergipark.org.tr:article/2",
    ]
    assert items[0]["datestamp"] == "2026-07-05T00:00:00Z"
    assert token == "tok1"


def test_parse_identifier_page_end_of_list():
    items, token = parse_identifier_page(PAGE2)
    assert len(items) == 1
    assert token is None


def test_token_error_detection():
    assert _is_token_error_xml(TOKEN_ERROR) is True
    assert _is_token_error_xml(PAGE1) is False


def _listing_client(pages: dict, calls: dict | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("verb") == "GetRecord":
            if calls is not None:
                calls["getrecord"] = calls.get("getrecord", 0) + 1
            ident = params.get("identifier", "oai:unknown")
            return httpx.Response(200, text=RECORD.replace("ID", ident))
        token = params.get("resumptionToken", "")
        return httpx.Response(200, text=pages.get(token, PAGE2))

    return httpx.MockTransport(handler)


def test_list_all_identifiers_follows_tokens():
    transport = _listing_client({"": PAGE1, "tok1": PAGE2})

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await list_all_identifiers(client, "j1", inter_request_delay=0)

    items, restarted = asyncio.run(_run())
    assert [i["oai_id"] for i in items] == [
        "oai:dergipark.org.tr:article/1",
        "oai:dergipark.org.tr:article/2",
        "oai:dergipark.org.tr:article/3",
    ]
    assert restarted is False


def test_list_all_identifiers_restarts_on_expired_token():
    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("resumptionToken") == "stale":
            return httpx.Response(200, text=TOKEN_ERROR)
        return httpx.Response(200, text=PAGE2)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await list_all_identifiers(
                client, "j1", resume_token="stale", inter_request_delay=0
            )

    items, restarted = asyncio.run(_run())
    assert restarted is True
    assert [i["oai_id"] for i in items] == ["oai:dergipark.org.tr:article/3"]


def test_harvest_incremental_fetches_only_new(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'J Bir')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES "
        "(1, 'Old', 'oai:dergipark.org.tr:article/1')"
    )
    conn.commit()
    calls: dict = {}
    transport = _listing_client({"": PAGE1, "tok1": PAGE2}, calls)

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await harvest_incremental(client, conn, "j1", inter_request_delay=0)

    stats = asyncio.run(_run())
    assert stats["listed"] == 3
    assert stats["new"] == 2  # articles 2 and 3; 1 was known
    assert stats["skipped"] == 1
    assert stats["status"] == "ok"
    assert stats["max_datestamp"] == "2026-07-08T00:00:00Z"
    assert calls["getrecord"] == 2
    titles = {r[0] for r in conn.execute("SELECT title FROM articles").fetchall() if r[0]}
    assert "Water Study TITLE" in titles
    jid = conn.execute("SELECT id FROM journals WHERE short_name='j1'").fetchone()[0]
    cursor = get_cursor(conn, jid)
    assert cursor["status"] == "ok" and cursor["last_token"] is None


def test_harvest_incremental_reports_partial_on_record_failure(conn):
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'J Bir')")
    conn.commit()

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("verb") == "GetRecord":
            if params.get("identifier", "").endswith("/2"):
                return httpx.Response(500, text="server error")
            return httpx.Response(200, text=RECORD.replace("ID", params["identifier"]))
        token = params.get("resumptionToken", "")
        return httpx.Response(200, text=PAGE1 if not token else PAGE2)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await harvest_incremental(client, conn, "j1", inter_request_delay=0)

    stats = asyncio.run(_run())
    assert stats["status"] == "partial"
    assert stats["failed"] == 1
    jid = conn.execute("SELECT id FROM journals WHERE short_name='j1'").fetchone()[0]
    assert get_cursor(conn, jid)["status"] == "partial"


def test_harvest_incremental_second_run_is_noop(conn):
    transport = _listing_client({"": PAGE1, "tok1": PAGE2})
    asyncio.run(_first(transport, conn))

    calls: dict = {}

    async def _second():
        async with httpx.AsyncClient(
            transport=_listing_client({"": PAGE1, "tok1": PAGE2}, calls)
        ) as client:
            return await harvest_incremental(client, conn, "j1", inter_request_delay=0)

    stats = asyncio.run(_second())
    assert stats["new"] == 0
    assert stats["skipped"] == 3
    assert calls.get("getrecord", 0) == 0


async def _first(transport, conn):
    async with httpx.AsyncClient(transport=transport) as client:
        return await harvest_incremental(client, conn, "j1", inter_request_delay=0)
