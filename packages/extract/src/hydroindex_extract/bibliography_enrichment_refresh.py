"""Refresh script for the committed DergiPark bibliography enrichment overlay.

Fetches Crossref metadata for DOI-bearing DergiPark articles and DergiPark
OAI-PMH / article metadata for the rest, verifies volumeless journals live,
and writes a deterministic JSON overlay plus its SHA-256 sidecar. Tests inject
fake fetch callables so the build logic stays fully offline.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hydroindex_extract.bibliography_enrichment import (
    DEFAULT_OVERLAY_PATH,
    ENRICHMENT_SCHEMA,
    ISSUE_NOT_APPLICABLE,
    VOLUME_NOT_APPLICABLE,
    _sha256_bytes,
    load_bibliography_enrichment,
)
from hydroindex_extract.bundle import (
    FLAGSHIP_IDS,
    _article_ids,
    _bibliography,
    _gold_rows,
)

DEFAULT_MAILTO = "hydroindex@example.org"
USER_AGENT = f"HydroIndex/0.1 (bibliography enrichment; mailto:{DEFAULT_MAILTO})"
CROSSREF_BASE_URL = "https://api.crossref.org/works/"
OAI_BASE_URL = "https://dergipark.org.tr/api/public/oai/"
META_KEYS = (
    "citation_journal_title",
    "citation_issn",
    "citation_volume",
    "citation_issue",
    "citation_publication_date",
    "citation_doi",
    "citation_abstract_html_url",
)
_META_TAG_RE = re.compile(r"<meta\s+[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r'([a-zA-Z:_-]+)\s*=\s*"([^"]*)"')
_ARCHIVE_LINK_RE = re.compile(
    r'<a href="/(?:tr|en)/pub/([^/"]+)/issue/(\d+)"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_ISSUE_PATH_RE = re.compile(r"/(?:tr|en)/pub/([^/]+)/issue/(\d+)")
_ISSUE_LINK_PATH_RE = re.compile(r"^/(?:tr|en)/pub/([^/]+)/issue/(\d+)/?$")
_ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_HREF_ATTR_RE = re.compile(r"""\bhref\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_META_TAG_STRIP_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_REFERENCE_ITEM_RE = re.compile(
    r'<li\b[^>]*class="[^"]*\bcitation-text\b[^"]*"[^>]*>.*?</li>',
    re.IGNORECASE | re.DOTALL,
)
_ARTICLE_SLUG_RE = re.compile(r"/pub/([^/]+)/article/")
_VOLUME_RE = re.compile(r"\bVol\.?\s*([^\s,;]+)", re.IGNORECASE)
_ARCHIVE_VOLUME_RE = re.compile(r"(?:Cilt|Volume)\s*:?\s*([^\s,;]+)", re.IGNORECASE)
_ARCHIVE_ISSUE_RE = re.compile(r"(?:Sayı|Issue)\s*:?\s*(.+?)\s*$", re.IGNORECASE)
_SPECIAL_ISSUE_RE = re.compile(r"(Özel Sayı|Special Issue)", re.IGNORECASE)
_ISSUE_RE = re.compile(r"\bNo\.?\s*(.+?)\s*$", re.IGNORECASE)
_ONLINE_FIRST_ISSUE = "Advanced Online Publication"
_YEAR_RE = re.compile(r"\b(1[89]\d{2}|20\d{2})\b")
_PUB_DATE_KEYS = ("published-print", "published-online", "published", "issued")


@dataclass(frozen=True)
class GateGap:
    """A gated paper missing bibliography fields in the read-only source DB."""

    paper_id: int
    journal_id: int | None
    journal: str
    journal_key: str
    doi: str | None
    oai_identifier: str
    dergipark_url: str | None
    publication_date: str | None
    volume: str | None
    issue: str | None
    missing: frozenset[str]


def current_utc_timestamp() -> str:
    """Return an ISO-8601 UTC timestamp for overlay provenance."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _request_bytes(url: str, *, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        return 0, str(exc).encode("utf-8", "replace")


def _fetch_with_retries(
    url: str,
    *,
    timeout: float,
    retry_attempts: int = 4,
    retry_base_seconds: float = 2.0,
) -> tuple[int, bytes]:
    status = 0
    body = b""
    for attempt in range(retry_attempts):
        status, body = _request_bytes(url, timeout=timeout)
        if status == 200:
            return status, body
        if status not in (0, 429, 500, 502, 503, 504):
            return status, body
        time.sleep(retry_base_seconds * (attempt + 1))
    return status, body


def fetch_crossref_work(
    doi: str,
    *,
    mailto: str = DEFAULT_MAILTO,
    timeout: float = 30.0,
    rate_limit_seconds: float = 1.0,
) -> dict[str, Any]:
    """Fetch one Crossref work and return a compact metadata record."""
    url = CROSSREF_BASE_URL + urllib.parse.quote(doi, safe="/")
    status, body = _fetch_with_retries(url, timeout=timeout)
    record: dict[str, Any] = {
        "doi": doi,
        "status": status,
        "url": url,
        "fetched_at": current_utc_timestamp(),
        "mailto": mailto,
    }
    if status == 200:
        try:
            message = json.loads(body)["message"]
        except ValueError, KeyError, TypeError:
            record["error"] = "invalid crossref json"
        else:
            record["fields"] = {
                key: message.get(key)
                for key in (
                    "DOI",
                    "title",
                    "volume",
                    "issue",
                    "page",
                    "article-number",
                    "container-title",
                    "published",
                    "published-print",
                    "published-online",
                    "issued",
                    "publisher",
                )
            }
    time.sleep(rate_limit_seconds)
    return record


def parse_oai_dc(xml_text: str) -> dict[str, list[str]]:
    """Extract the DergiPark OAI Dublin Core fields needed for enrichment."""
    fields: dict[str, list[str]] = {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        # Some DergiPark OAI records contain malformed HTML entities; a
        # namespace-agnostic regex fallback keeps the evidence usable.
        for tag in ("title", "creator", "date", "source", "identifier", "language", "type"):
            values = re.findall(
                rf"<dc:{tag}>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</dc:{tag}>",
                xml_text,
                re.S,
            )
            fields[tag] = [" ".join(value.split()) for value in values]
        return fields
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in ("title", "creator", "date", "source", "identifier", "language", "type"):
            continue
        text = " ".join((element.text or "").split())
        if text:
            fields.setdefault(tag, []).append(text)
    return fields


def fetch_dergipark_oai(
    oai_identifier: str,
    *,
    timeout: float = 30.0,
    rate_limit_seconds: float = 2.0,
) -> dict[str, Any]:
    """Fetch one DergiPark OAI-PMH record with polite pacing."""
    record_identifier = oai_identifier.replace("/article/", "/record/")
    url = OAI_BASE_URL + urllib.parse.urlencode(
        {"verb": "GetRecord", "metadataPrefix": "oai_dc", "identifier": record_identifier}
    )
    status, body = _fetch_with_retries(url, timeout=timeout, retry_base_seconds=4.0)
    record: dict[str, Any] = {
        "oai_identifier": oai_identifier,
        "status": status,
        "url": url,
        "fetched_at": current_utc_timestamp(),
    }
    text = body.decode("utf-8", "replace")
    if status == 200 and text.lstrip().startswith("<?xml"):
        record["raw_fields"] = parse_oai_dc(text)
    else:
        record["raw_prefix"] = text[:200]
    if status == 429:
        time.sleep(10.0)
    time.sleep(rate_limit_seconds)
    return record


def parse_article_meta(html_text: str) -> dict[str, str]:
    """Parse the citation_* meta tags from a DergiPark article page."""
    values: dict[str, str] = {}
    for tag in _META_TAG_RE.findall(html_text):
        attrs = {name.lower(): html.unescape(value) for name, value in _ATTR_RE.findall(tag)}
        name = attrs.get("name", "")
        if name in META_KEYS and name not in values:
            values[name] = " ".join(attrs.get("content", "").split())
    return values


def _issue_matches_expected(expected: str, actual: str) -> bool:
    """Compare an issue label/value with citation_issue at token boundaries."""
    left = _normalize(expected).casefold()
    right = _normalize(actual).casefold()
    if not left or not right:
        return False
    if left == right:
        return True
    # DergiPark archive labels append "Özel Sayı"/"Special Issue" to named
    # special issues; the citation_issue value carries only the issue name.
    return any(right == left + suffix for suffix in (" özel sayı", " special issue"))


def _label_mentions_issue(label: str, expected: str) -> bool:
    """Return True when an anchor label carries the expected issue token."""
    left = _normalize(expected).casefold()
    right = _normalize(label).casefold()
    if not left or not right:
        return False
    pattern = re.escape(left)
    if left[:1].isdigit():
        pattern = rf"(?<!\d){pattern}(?!\d)"
    return re.search(pattern, right) is not None


def _parse_archive_label_issue(label: str) -> str | None:
    issue_match = _ARCHIVE_ISSUE_RE.search(label)
    issue: str | None = None
    if issue_match and issue_match.group(1).strip():
        candidate = issue_match.group(1).strip(" ,;")
        if candidate:
            issue = candidate
    if issue is None:
        special = _SPECIAL_ISSUE_RE.search(label)
        if special:
            issue = _normalize(special.group(0))
    return _clean_issue(issue)


def _strip_reference_regions(html_text: str) -> str:
    text = _META_TAG_STRIP_RE.sub(" ", html_text)
    text = _REFERENCE_ITEM_RE.sub(" ", text)
    return text


def parse_article_issue_link(
    html_text: str,
    journal_short: str | None = None,
) -> tuple[str | None, str | None]:
    """Extract the article's own canonical issue URL and journal short name.

    Reference-list links (``citation_reference`` meta tags and citation-text
    list items) are stripped, and candidates are restricted to the article
    journal slug derived from the caller/DB, canonical article meta URL, or
    the page's own canonical link. When several own-journal issue anchors
    remain, the sidebar/canonical label matching ``citation_issue`` wins;
    ambiguity fails closed by returning ``(None, None)``.
    """
    meta = parse_article_meta(html_text)
    expected_slug = _normalize(journal_short) or None
    if expected_slug is None:
        abstract_url = meta.get("citation_abstract_html_url", "")
        match = _ARTICLE_SLUG_RE.search(abstract_url)
        if match:
            expected_slug = match.group(1).strip()
    if expected_slug is None:
        canonical = re.search(
            r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
            html_text,
            re.IGNORECASE,
        )
        if canonical:
            match = _ARTICLE_SLUG_RE.search(canonical.group(1))
            if match:
                expected_slug = match.group(1).strip()

    clean = _strip_reference_regions(html_text)
    sidebar_start = re.search(r'<[^>]+\bid=["\']sidebar-container["\'][^>]*>', clean, re.IGNORECASE)
    sidebar_end = -1
    if sidebar_start is not None:
        closing = clean.find("</aside>", sidebar_start.end())
        if closing != -1:
            sidebar_end = closing
    citations: list[tuple[str, str, str, bool]] = []
    for anchor in _ANCHOR_RE.finditer(clean):
        attrs, raw_label = anchor.group(1), anchor.group(2)
        href_match = _HREF_ATTR_RE.search(attrs)
        if href_match is None:
            continue
        path_match = _ISSUE_LINK_PATH_RE.fullmatch(href_match.group(1).strip())
        if path_match is None:
            continue
        slug, issue_id = path_match.group(1).strip(), path_match.group(2).strip()
        if expected_slug is not None and slug != expected_slug:
            continue
        label = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw_label)).split())
        in_sidebar = (
            sidebar_start is not None
            and sidebar_end != -1
            and sidebar_start.end() <= anchor.start() < sidebar_end
        )
        citations.append((slug, issue_id, label, in_sidebar))

    if not citations:
        return None, None
    if expected_slug is None:
        slugs = {slug for slug, _issue_id, _label, _sidebar in citations}
        if len(slugs) != 1:
            return None, None
        expected_slug = next(iter(slugs))
        citations = [item for item in citations if item[0] == expected_slug]

    sidebar_citations = [item for item in citations if item[3]]
    pool = sidebar_citations if sidebar_citations else citations
    expected_issue = meta.get("citation_issue", "")
    if expected_issue:
        matching = [item for item in pool if _label_mentions_issue(item[2], expected_issue)]
        if matching:
            pool = matching
    issue_ids = {item[1] for item in pool}
    if len(issue_ids) != 1:
        return None, None
    issue_id = next(iter(issue_ids))
    return f"https://dergipark.org.tr/tr/pub/{expected_slug}/issue/{issue_id}", expected_slug


def fetch_dergipark_article(
    url: str,
    *,
    timeout: float = 30.0,
    rate_limit_seconds: float = 2.0,
) -> dict[str, Any]:
    """Fetch a DergiPark article page and keep only citation meta evidence."""
    status, body = _fetch_with_retries(url, timeout=timeout)
    record: dict[str, Any] = {
        "url": url,
        "status": status,
        "fetched_at": current_utc_timestamp(),
    }
    if status == 200:
        text = body.decode("utf-8", "replace")
        record["meta"] = parse_article_meta(text)
        slug_match = _ARTICLE_SLUG_RE.search(url)
        expected_slug = slug_match.group(1) if slug_match else None
        issue_url, journal_short = parse_article_issue_link(text, expected_slug)
        if issue_url:
            record["issue_url"] = issue_url
            record["journal_short"] = journal_short
    time.sleep(rate_limit_seconds)
    return record


def parse_archive_issue_labels(html_text: str) -> dict[str, str]:
    """Parse DergiPark archive links into ``issue_id -> label`` evidence."""
    labels: dict[str, str] = {}
    for _short, issue_id, raw_label in _ARCHIVE_LINK_RE.findall(html_text):
        label = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw_label)).split())
        if issue_id not in labels and label:
            labels[issue_id] = label
    return labels


def fetch_dergipark_archive(
    journal_short: str,
    *,
    timeout: float = 30.0,
    rate_limit_seconds: float = 2.0,
) -> dict[str, Any]:
    """Fetch a DergiPark journal archive and keep issue label evidence."""
    url = f"https://dergipark.org.tr/tr/pub/{journal_short}/archive"
    status, body = _fetch_with_retries(url, timeout=timeout)
    record: dict[str, Any] = {
        "url": url,
        "journal_short": journal_short,
        "status": status,
        "fetched_at": current_utc_timestamp(),
    }
    if status == 200:
        record["issue_labels"] = parse_archive_issue_labels(body.decode("utf-8", "replace"))
    time.sleep(rate_limit_seconds)
    return record


def _normalize(value: object) -> str:
    return " ".join(str(value or "").split())


def _clean_volume(value: object) -> str | None:
    text = _normalize(value)
    if not text or text in {"0", "0.0"}:
        return None
    return text


def _clean_issue(value: object) -> str | None:
    text = _normalize(value)
    if not text or text in {"0", "0.0"}:
        return None
    return text


def _year_from_parts(fields: dict[str, Any]) -> tuple[int, str] | None:
    for key in _PUB_DATE_KEYS:
        payload = fields.get(key)
        if not isinstance(payload, dict):
            continue
        date_parts = payload.get("date-parts")
        if not date_parts or not isinstance(date_parts, list) or not date_parts[0]:
            continue
        year = date_parts[0][0]
        if isinstance(year, int) and 1800 <= year <= 2100:
            return year, f"{key} date-parts={date_parts}"
    return None


def _journal_key(journal: str, dergipark_url: str | None) -> str:
    if dergipark_url:
        match = re.search(r"/pub/([^/]+)/article/", dergipark_url)
        if match:
            return match.group(1)
    return re.sub(r"[^a-z0-9]+", "-", journal.casefold()).strip("-")


def _placeholders(count: int) -> str:
    return ",".join("?" for _ in range(count))


def collect_gate_gaps(
    db_path: Path, gold_dir: Path, flagship_ids: tuple[int, ...]
) -> list[GateGap]:
    """Find gated flagship papers missing year, volume or issue in read-only DB."""
    gold = _gold_rows(gold_dir, flagship_ids)
    flags = _placeholders(len(flagship_ids))
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        article_ids = _article_ids(conn)
        gated_papers: set[int] = {
            int(row[0])
            for row in conn.execute(
                f"SELECT DISTINCT paper_id FROM measurements WHERE water_body_id IN ({flags})",
                flagship_ids,
            ).fetchall()
            if row[0] is not None
        }
        for rows in gold.values():
            for row in rows:
                try:
                    gated_papers.add(int(str(row.get("paper_id"))))
                except TypeError, ValueError:
                    continue
        gaps: list[GateGap] = []
        for paper_id in sorted(gated_papers):
            if paper_id not in article_ids:
                continue
            bibliography = _bibliography(conn, paper_id, article_ids)
            if bibliography is None:
                continue
            missing: set[str] = set()
            if bibliography.get("year") is None:
                missing.add("year")
            if not bibliography.get("volume"):
                missing.add("volume")
            if not bibliography.get("issue"):
                missing.add("issue")
            if not missing:
                continue
            row = conn.execute("SELECT * FROM articles WHERE id = ?", (paper_id,)).fetchone()
            data = dict(row)
            journal = _normalize(bibliography.get("journal")) or f"journal-{data.get('journal_id')}"
            url = bibliography.get("dergipark_url")
            gaps.append(
                GateGap(
                    paper_id=paper_id,
                    journal_id=data.get("journal_id"),
                    journal=journal,
                    journal_key=_journal_key(journal, url),
                    doi=_normalize(data.get("doi")) or None,
                    oai_identifier=_normalize(data.get("oai_identifier")),
                    dergipark_url=url,
                    publication_date=_normalize(data.get("publication_date")) or None,
                    volume=_normalize(data.get("volume")) or None,
                    issue=_normalize(data.get("issue")) or None,
                    missing=frozenset(missing),
                )
            )
        return gaps
    finally:
        conn.close()


def _field_payload(
    value: int | str,
    *,
    source: str,
    url: str,
    retrieved_at: str,
    raw: str,
) -> dict[str, Any]:
    return {
        "value": value,
        "source": source,
        "url": url,
        "retrieved_at": retrieved_at,
        "raw": raw,
    }


def _apply_crossref_fields(
    gap: GateGap,
    record: dict[str, Any],
    fields: dict[str, dict[str, Any]],
) -> None:
    if record.get("status") != 200:
        return
    metadata = record.get("fields") or {}
    url = str(record["url"])
    retrieved_at = str(record["fetched_at"])
    if "volume" in gap.missing and "volume" not in fields:
        volume = _clean_volume(metadata.get("volume"))
        if volume:
            fields["volume"] = _field_payload(
                volume,
                source="crossref",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"crossref volume={metadata.get('volume')!r}",
            )
    if "issue" in gap.missing and "issue" not in fields:
        issue = _clean_issue(metadata.get("issue"))
        if issue:
            fields["issue"] = _field_payload(
                issue,
                source="crossref",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"crossref issue={metadata.get('issue')!r}",
            )
    if "year" in gap.missing and "year" not in fields:
        year_payload = _year_from_parts(metadata)
        if year_payload is not None:
            year, raw = year_payload
            fields["year"] = _field_payload(
                year,
                source="crossref",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"crossref {raw}",
            )


def _apply_oai_fields(
    gap: GateGap,
    record: dict[str, Any],
    fields: dict[str, dict[str, Any]],
) -> None:
    if record.get("status") != 200:
        return
    raw_fields = record.get("raw_fields") or {}
    url = str(record["url"])
    retrieved_at = str(record["fetched_at"])
    source_text = (raw_fields.get("source") or [""])[0]
    date_text = (raw_fields.get("date") or [""])[0]
    if "volume" in gap.missing and "volume" not in fields:
        match = _VOLUME_RE.search(source_text)
        volume = _clean_volume(match.group(1)) if match else None
        if volume:
            fields["volume"] = _field_payload(
                volume,
                source="dergipark_oai",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"dc:source={source_text!r}",
            )
    if "issue" in gap.missing and "issue" not in fields:
        match = _ISSUE_RE.search(source_text)
        issue = _clean_issue(match.group(1).rstrip(".,;")) if match else None
        if issue:
            fields["issue"] = _field_payload(
                issue,
                source="dergipark_oai",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"dc:source={source_text!r}",
            )
    if "year" in gap.missing and "year" not in fields:
        match = _YEAR_RE.search(date_text)
        if match:
            fields["year"] = _field_payload(
                int(match.group(1)),
                source="dergipark_oai",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"dc:date={date_text!r}",
            )


def _apply_article_fields(
    gap: GateGap,
    record: dict[str, Any],
    fields: dict[str, dict[str, Any]],
) -> None:
    if record.get("status") != 200:
        return
    meta = record.get("meta") or {}
    url = str(record.get("url") or gap.dergipark_url or "")
    retrieved_at = str(record["fetched_at"])
    if "volume" in gap.missing and "volume" not in fields:
        volume = _clean_volume(meta.get("citation_volume"))
        if volume:
            fields["volume"] = _field_payload(
                volume,
                source="dergipark_article",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"citation_volume={meta.get('citation_volume')!r}",
            )
    if "issue" in gap.missing and "issue" not in fields:
        issue = _clean_issue(meta.get("citation_issue"))
        if issue:
            fields["issue"] = _field_payload(
                issue,
                source="dergipark_article",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"citation_issue={meta.get('citation_issue')!r}",
            )
    if "year" in gap.missing and "year" not in fields:
        date_text = meta.get("citation_publication_date", "")
        match = _YEAR_RE.search(date_text)
        if match:
            fields["year"] = _field_payload(
                int(match.group(1)),
                source="dergipark_article",
                url=url,
                retrieved_at=retrieved_at,
                raw=f"citation_publication_date={date_text!r}",
            )


def _archive_issue_id(issue_url: object) -> str | None:
    match = _ISSUE_PATH_RE.search(str(issue_url or ""))
    return match.group(2) if match else None


def _apply_archive_fields(
    gap: GateGap,
    article_record: dict[str, Any],
    archive_record: dict[str, Any],
    fields: dict[str, dict[str, Any]],
) -> tuple[bool, bool, str | None, str | None]:
    """Apply archive issue-label fields.

    Returns ``(has_volume, has_issue, label, mismatch)``. A label whose issue
    component disagrees with the article's ``citation_issue`` (or DB issue)
    is rejected via ``mismatch`` instead of being accepted as evidence.
    """
    issue_id = _archive_issue_id(article_record.get("issue_url"))
    labels = archive_record.get("issue_labels") or {}
    if archive_record.get("status") != 200 or issue_id is None:
        return False, False, None, None
    label = labels.get(issue_id)
    if not label:
        return False, False, None, None
    meta = article_record.get("meta") or {}
    expected_issue = _clean_issue(meta.get("citation_issue")) or _clean_issue(gap.issue)
    issue = _parse_archive_label_issue(label)
    if expected_issue and (issue is None or not _issue_matches_expected(expected_issue, issue)):
        return (
            False,
            False,
            None,
            f"paper {gap.paper_id}: archive issue label {label!r} at "
            f"{archive_record.get('url')} does not match citation_issue "
            f"{expected_issue!r}",
        )
    url = str(archive_record.get("url") or "")
    retrieved_at = str(archive_record.get("fetched_at") or "")
    volume_match = _ARCHIVE_VOLUME_RE.search(label)
    has_volume = False
    if volume_match:
        volume = _clean_volume(volume_match.group(1))
        if volume:
            has_volume = True
            if "volume" in gap.missing and "volume" not in fields:
                fields["volume"] = _field_payload(
                    volume,
                    source="dergipark_article",
                    url=url,
                    retrieved_at=retrieved_at,
                    raw=f"archive issue label={label!r}",
                )
    has_issue = issue is not None
    if issue and "issue" in gap.missing and "issue" not in fields:
        fields["issue"] = _field_payload(
            issue,
            source="dergipark_article",
            url=url,
            retrieved_at=retrieved_at,
            raw=f"archive issue label={label!r}",
        )
    return has_volume, has_issue, label, None


def _needs_oai_fallback(gap: GateGap, crossref: dict[str, Any] | None) -> bool:
    if not gap.doi or crossref is None or crossref.get("status") != 200:
        return True
    metadata = crossref.get("fields") or {}
    unresolved = set(gap.missing)
    if "volume" in unresolved and _clean_volume(metadata.get("volume")):
        unresolved.discard("volume")
    if "issue" in unresolved and _clean_issue(metadata.get("issue")):
        unresolved.discard("issue")
    if "year" in unresolved and _year_from_parts(metadata):
        unresolved.discard("year")
    return bool(unresolved & {"year", "issue"})


def build_overlay(
    db_path: Path,
    gold_dir: Path,
    flagship_ids: tuple[int, ...],
    *,
    fetch_crossref: Callable[[int, str], dict[str, Any]],
    fetch_oai: Callable[[int, str], dict[str, Any]],
    fetch_article: Callable[[int, str], dict[str, Any]],
    fetch_archive: Callable[[str], dict[str, Any]],
    verified_at: str | None = None,
) -> dict[str, Any]:
    """Build the deterministic overlay payload from live or fake metadata."""
    gaps = collect_gate_gaps(db_path, gold_dir, flagship_ids)
    article_meta: dict[int, dict[str, Any]] = {}
    archive_records: dict[str, dict[str, Any]] = {}
    waiver_evidence: dict[int, dict[str, str]] = {}
    raw_records: dict[int, dict[str, Any]] = {}
    waiver_candidates: dict[str, list[GateGap]] = defaultdict(list)
    issue_waiver_candidates: dict[str, list[GateGap]] = defaultdict(list)
    issue_waiver_evidence: dict[int, dict[str, str]] = {}
    unresolved: list[str] = []
    seen_timestamps: list[str] = []

    def note_timestamp(record: dict[str, Any]) -> None:
        timestamp = str(record.get("fetched_at") or "")
        if timestamp:
            seen_timestamps.append(timestamp)

    def archive_for(journal_short: str) -> dict[str, Any]:
        if journal_short not in archive_records:
            record = fetch_archive(journal_short)
            archive_records[journal_short] = record
            note_timestamp(record)
        return archive_records[journal_short]

    for gap in gaps:
        fields: dict[str, dict[str, Any]] = {}
        crossref: dict[str, Any] | None = None
        if gap.doi:
            crossref = fetch_crossref(gap.paper_id, gap.doi)
            note_timestamp(crossref)
            _apply_crossref_fields(gap, crossref, fields)
        if _needs_oai_fallback(gap, crossref):
            oai_record = fetch_oai(gap.paper_id, gap.oai_identifier)
            note_timestamp(oai_record)
            _apply_oai_fields(gap, oai_record, fields)

        still_missing = set(gap.missing) - set(fields)
        article_record: dict[str, Any] | None = None
        if still_missing:
            if not gap.dergipark_url:
                unresolved.append(
                    f"paper {gap.paper_id}: no DergiPark URL for {sorted(still_missing)}"
                )
                continue
            article_record = fetch_article(gap.paper_id, gap.dergipark_url)
            note_timestamp(article_record)
            article_meta[gap.paper_id] = article_record
            _apply_article_fields(gap, article_record, fields)
            still_missing = set(gap.missing) - set(fields)

        issue_label: str | None = None
        archive_record: dict[str, Any] | None = None
        waived = False
        issue_waived = False
        if still_missing and article_record is not None and article_record.get("issue_url"):
            journal_short = str(article_record.get("journal_short") or gap.journal_key)
            archive_record = archive_for(journal_short)
            has_volume_label, has_issue_label, issue_label, label_mismatch = _apply_archive_fields(
                gap, article_record, archive_record, fields
            )
            if label_mismatch:
                unresolved.append(label_mismatch)
                continue
            still_missing = set(gap.missing) - set(fields)
            meta = article_record.get("meta") or {}
            archive_url = str(archive_record.get("url") or "")
            article_url = str(article_record.get("url") or gap.dergipark_url or "")
            if still_missing and "volume" in still_missing:
                if _clean_volume(meta.get("citation_volume")):
                    unresolved.append(f"paper {gap.paper_id}: article citation_volume not applied")
                    continue
                online_first = (
                    _normalize(gap.issue) == _ONLINE_FIRST_ISSUE
                    or _normalize(meta.get("citation_issue")) == _ONLINE_FIRST_ISSUE
                )
                if online_first and issue_label is None:
                    issue_label = _ONLINE_FIRST_ISSUE
                    evidence_url = article_url
                    volume_verified = not has_volume_label
                else:
                    evidence_url = archive_url
                    volume_verified = issue_label is not None and not has_volume_label
                if not volume_verified:
                    unresolved.append(
                        f"paper {gap.paper_id}: archive issue label does not verify volume absence"
                    )
                    continue
                issue_present = bool(
                    _normalize(gap.issue)
                    or _normalize(meta.get("citation_issue"))
                    or _normalize(fields.get("issue", {}).get("value"))
                )
                if not issue_present:
                    unresolved.append(
                        f"paper {gap.paper_id}: volume waiver missing live issue evidence"
                    )
                    continue
                waiver_candidates[gap.journal_key].append(gap)
                waiver_evidence[gap.paper_id] = {
                    "issue_label": issue_label,
                    "issue_url": str(article_record.get("issue_url") or ""),
                    "archive_url": archive_url,
                    "evidence_url": evidence_url,
                }
                waived = True
                still_missing.discard("volume")
            elif still_missing and "issue" in still_missing:
                meta_issue = _normalize(meta.get("citation_issue"))
                if (
                    issue_label is not None
                    and has_volume_label
                    and not has_issue_label
                    and not meta_issue
                    and not _normalize(gap.issue)
                ):
                    issue_waiver_candidates[gap.journal_key].append(gap)
                    issue_waiver_evidence[gap.paper_id] = {
                        "issue_label": issue_label,
                        "issue_url": str(article_record.get("issue_url") or ""),
                        "archive_url": archive_url,
                        "evidence_url": archive_url or article_url,
                    }
                    issue_waived = True
                    still_missing.discard("issue")

        if still_missing:
            unresolved.append(
                f"paper {gap.paper_id}: unresolved {sorted(still_missing)} after metadata fetch"
            )
            continue

        raw_records[gap.paper_id] = {
            "gap": gap,
            "fields": fields,
            "waiver": waived,
            "issue_waiver": issue_waived,
        }

    generated_at = max(seen_timestamps) if seen_timestamps else current_utc_timestamp()
    verification_date = verified_at or generated_at[:10]
    volumeless: dict[str, dict[str, Any]] = {}
    for journal_key, candidates in sorted(waiver_candidates.items()):
        journal_name = candidates[0].journal
        if any(gap.journal != journal_name or gap.journal_key != journal_key for gap in candidates):
            unresolved.append(f"journal {journal_key}: inconsistent journal identity")
            continue
        distinct_issues = {
            _normalize(gap.issue)
            or _normalize(
                (article_meta.get(gap.paper_id, {}).get("meta") or {}).get("citation_issue")
            )
            or _normalize(waiver_evidence[gap.paper_id]["issue_label"])
            for gap in candidates
        }
        distinct_issues.discard("")
        evidence_urls = sorted(
            {
                waiver_evidence[gap.paper_id]["evidence_url"]
                for gap in candidates
                if waiver_evidence.get(gap.paper_id, {}).get("evidence_url")
            }
            | {str(gap.dergipark_url) for gap in candidates[:4] if gap.dergipark_url}
        )[:5]
        labels = sorted({waiver_evidence[gap.paper_id]["issue_label"] for gap in candidates})
        volumeless[journal_key] = {
            "journal": journal_name,
            "status": VOLUME_NOT_APPLICABLE,
            "justification": (
                f"Live DergiPark article metadata verified for {len(candidates)} articles "
                f"across {len(distinct_issues)} distinct issue labels: citation_volume is "
                f"absent while citation_issue is present; live issue labels "
                f"({', '.join(labels[:3])}) omit Cilt/Volume."
            ),
            "evidence_urls": evidence_urls,
            "verified_at": verification_date,
        }

    issue_not_applicable: dict[str, dict[str, Any]] = {}
    for journal_key, candidates in sorted(issue_waiver_candidates.items()):
        journal_name = candidates[0].journal
        if any(gap.journal != journal_name or gap.journal_key != journal_key for gap in candidates):
            unresolved.append(f"journal {journal_key}: inconsistent issue-waiver journal identity")
            continue
        labels = sorted({issue_waiver_evidence[gap.paper_id]["issue_label"] for gap in candidates})
        evidence_urls = sorted(
            {
                issue_waiver_evidence[gap.paper_id]["evidence_url"]
                for gap in candidates
                if issue_waiver_evidence.get(gap.paper_id, {}).get("evidence_url")
            }
            | {str(gap.dergipark_url) for gap in candidates[:4] if gap.dergipark_url}
        )[:5]
        if not evidence_urls:
            unresolved.append(f"journal {journal_key}: issue waiver lacks evidence URL")
            continue
        issue_not_applicable[journal_key] = {
            "journal": journal_name,
            "status": ISSUE_NOT_APPLICABLE,
            "justification": (
                f"Live DergiPark archive issue labels for {len(candidates)} articles "
                f"({', '.join(labels[:3])}) carry a volume (Cilt/Volume) but no issue "
                f"(Sayı/Issue) number, and article metadata omits citation_issue; "
                f"this is a volume-only publication sequence."
            ),
            "evidence_urls": evidence_urls,
            "verified_at": verification_date,
        }

    if unresolved:
        raise RuntimeError("enrichment unresolved gaps: " + "; ".join(sorted(unresolved)))

    records: dict[str, dict[str, Any]] = {}
    for paper_id, payload in sorted(raw_records.items()):
        gap = payload["gap"]
        entry: dict[str, Any] = {
            "doi": gap.doi,
            "oai_identifier": gap.oai_identifier,
            "journal": gap.journal,
            "fields": {name: payload["fields"][name] for name in sorted(payload["fields"])},
        }
        if payload["waiver"]:
            journal_key = gap.journal_key
            if journal_key not in volumeless:
                raise RuntimeError(
                    f"paper {paper_id}: volume waiver journal {journal_key!r} was not verified"
                )
            evidence = waiver_evidence[paper_id]
            entry["volume_waiver"] = {
                "journal_key": journal_key,
                "status": VOLUME_NOT_APPLICABLE,
                "evidence_url": evidence["evidence_url"],
                "justification": (
                    "Live DergiPark article metadata omits citation_volume while "
                    f"citation_issue is present; live issue label "
                    f"{evidence['issue_label']!r} omits a volume."
                ),
            }
        if payload["issue_waiver"]:
            journal_key = gap.journal_key
            if journal_key not in issue_not_applicable:
                raise RuntimeError(
                    f"paper {paper_id}: issue waiver journal {journal_key!r} was not verified"
                )
            evidence = issue_waiver_evidence[paper_id]
            entry["issue_waiver"] = {
                "journal_key": journal_key,
                "status": ISSUE_NOT_APPLICABLE,
                "evidence_url": evidence["evidence_url"],
                "justification": (
                    "Live DergiPark archive issue label carries a volume but no issue "
                    f"number ({evidence['issue_label']!r}) and article metadata omits "
                    "citation_issue."
                ),
            }
        records[str(paper_id)] = entry
    return {
        "schema": ENRICHMENT_SCHEMA,
        "generated_at": generated_at,
        "volumeless_journals": volumeless,
        "issue_not_applicable_journals": issue_not_applicable,
        "records": records,
    }


def write_overlay(overlay: dict[str, Any], output_path: Path) -> str:
    """Write deterministic overlay JSON and sibling SHA-256 sidecar."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(overlay, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    raw = text.encode("utf-8")
    output_path.write_bytes(raw)
    digest = _sha256_bytes(raw)
    sidecar = output_path.with_name(output_path.name + ".sha256")
    sidecar.write_text(f"{digest}  {output_path.name}\n", encoding="utf-8")
    return digest


class CachedClients:
    """JSON cache wrapper so refresh runs are polite and reusable offline."""

    def __init__(self, cache_dir: Path | None) -> None:
        self.cache_dir = cache_dir
        self.tables: dict[str, dict[str, Any]] = {}
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
            for name in ("crossref", "oai", "article", "archive"):
                path = cache_dir / f"{name}.json"
                if path.is_file():
                    try:
                        self.tables[name] = json.loads(path.read_text(encoding="utf-8"))
                    except ValueError:
                        self.tables[name] = {}
                else:
                    self.tables[name] = {}

    def _cached(
        self, table: str, key: int | str, loader: Callable[[], dict[str, Any]]
    ) -> dict[str, Any]:
        if self.cache_dir is None:
            return loader()
        cache = self.tables[table]
        cached_key = str(key)
        if cached_key in cache:
            return cache[cached_key]
        record = loader()
        cache[cached_key] = record
        (self.cache_dir / f"{table}.json").write_text(
            json.dumps(cache, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        return record


def _parse_flagships(raw: str) -> tuple[int, ...]:
    ids = tuple(int(part.strip()) for part in raw.split(",") if part.strip())
    if not ids:
        raise ValueError("at least one flagship body id is required")
    return ids


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for refreshing the committed enrichment overlay."""
    parser = argparse.ArgumentParser(
        description="Refresh DergiPark bibliography enrichment overlay"
    )
    parser.add_argument("--db", type=Path, default=Path("data/HydroIndex.sqlite"))
    parser.add_argument("--gold-dir", type=Path, default=Path("data/gold/habitat"))
    parser.add_argument("--flagship-ids", default=",".join(str(item) for item in FLAGSHIP_IDS))
    parser.add_argument("--output", type=Path, default=DEFAULT_OVERLAY_PATH)
    parser.add_argument("--cache-dir", type=Path, default=None)
    parser.add_argument(
        "--crossref-mailto",
        default=os.environ.get("HYDROINDEX_CROSSREF_MAILTO", DEFAULT_MAILTO),
    )
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    clients = CachedClients(args.cache_dir)

    def fetch_crossref(paper_id: int, doi: str) -> dict[str, Any]:
        return clients._cached(
            "crossref",
            paper_id,
            lambda: fetch_crossref_work(doi, mailto=args.crossref_mailto, timeout=args.timeout),
        )

    def fetch_oai(paper_id: int, oai_identifier: str) -> dict[str, Any]:
        return clients._cached(
            "oai",
            paper_id,
            lambda: fetch_dergipark_oai(oai_identifier, timeout=args.timeout),
        )

    def fetch_article(paper_id: int, url: str) -> dict[str, Any]:
        return clients._cached(
            "article",
            paper_id,
            lambda: fetch_dergipark_article(url, timeout=args.timeout),
        )

    def fetch_archive(journal_short: str) -> dict[str, Any]:
        return clients._cached(
            "archive",
            journal_short,
            lambda: fetch_dergipark_archive(journal_short, timeout=args.timeout),
        )

    overlay = build_overlay(
        args.db,
        args.gold_dir,
        _parse_flagships(args.flagship_ids),
        fetch_crossref=fetch_crossref,
        fetch_oai=fetch_oai,
        fetch_article=fetch_article,
        fetch_archive=fetch_archive,
    )
    digest = write_overlay(overlay, args.output)
    verified = load_bibliography_enrichment(args.output)
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(args.output),
                "sha256": digest,
                "records": len(verified.records),
                "volumeless_journals": len(verified.volumeless_journals),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
