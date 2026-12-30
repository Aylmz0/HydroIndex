"""Water-body and article evidence pages."""

from __future__ import annotations

from html import escape

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from hydroindex_web.deps import (
    DETAIL_MEASURE_LIMIT,
    MAX_LIST_ROWS,
    WATER_TYPES,
    _article_url,
    _check_type,
    _local_pdf_path,
    _observation_filter,
    _render,
    _safe_http_url,
    _session,
)

router = APIRouter()


@router.get("/sular", response_class=HTMLResponse)
def water_list(
    request: Request,
    q: str = Query(default="", description="Ad araması"),
    water_type: str = Query(default="", description="Tür filtresi"),
) -> HTMLResponse:
    """Water-body list with fold search and type filter (HTMX-enhanced).

    Filtering happens in SQL via the tr_fold UDF (200 ms budget holds);
    HTMX requests get the result fragment only.

    Args:
        request: Incoming request (HX-Request switches fragment mode).
        q: Name query (Turkish-folded).
        water_type: Closed-vocabulary type filter.

    Returns:
        Full page, or the result list fragment for HTMX.
    """
    _check_type(water_type)
    with _session() as conn:
        rows = conn.execute(
            "SELECT id, name_tr, type, area_km2 FROM water_bodies"
            " WHERE (? = '' OR tr_fold(name_tr) LIKE '%' || tr_fold(?) || '%')"
            " AND (? = '' OR type = ?) ORDER BY name_tr LIMIT ?",
            (q, q, water_type, water_type, MAX_LIST_ROWS),
        ).fetchall()
    lis = "".join(
        f'<li><a href="/sular/{r["id"]}">{escape(r["name_tr"])}</a> ({escape(r["type"])})</li>'
        for r in rows
    )
    frag = f"<div id='sonuclar'><p>{len(rows)} kayıt</p><ul>{lis}</ul></div>"
    if request.headers.get("HX-Request"):
        return HTMLResponse(frag)
    form = (
        "<form hx-get='/sular' hx-target='#sonuclar' hx-push-url='true'>"
        f"<input name='q' value='{escape(q, quote=True)}' placeholder='Ad ara'"
        " aria-label='Su varlığı adı ara'>"
        "<select name='water_type' aria-label='Su türü'><option value=''>Tür</option>"
        + "".join(
            f"<option value='{t}'{' selected' if t == water_type else ''}>{t}</option>"
            for t in WATER_TYPES
        )
        + "</select><button>Ara</button></form>"
    )
    return _render("Sular", form + frag)


@router.get("/makaleler/{paper_id}", response_class=HTMLResponse)
def article_evidence(paper_id: int) -> HTMLResponse:
    """Show every cited measurement with its exact quote and PDF page link.

    Args:
        paper_id: Article row ID.

    Returns:
        Evidence HTML page.

    Raises:
        HTTPException: 404 when the article does not exist.
    """
    with _session() as conn:
        article = conn.execute(
            "SELECT a.id, a.title, a.pdf_url, a.oai_identifier, j.short_name"
            " FROM articles a JOIN journals j ON j.id = a.journal_id WHERE a.id = ?",
            (paper_id,),
        ).fetchone()
        if article is None:
            raise HTTPException(status_code=404, detail="Makale yok")
        local_pdf = _local_pdf_path(conn, paper_id) is not None
        observation_filter, observation_params = _observation_filter()
        measures = conn.execute(
            "SELECT m.id, m.property_key, m.value, m.unit_raw, m.value_si, m.unit_si,"
            " m.time_start, m.page_no, m.quote_span, m.confidence FROM measurements m"
            f" WHERE m.paper_id = ? AND {observation_filter}"
            " ORDER BY m.page_no, m.id LIMIT ?",
            (paper_id, *observation_params, DETAIL_MEASURE_LIMIT),
        ).fetchall()
    public_url = _article_url(article["oai_identifier"], article["short_name"])
    pdf_url = _safe_http_url(article["pdf_url"])
    links = []
    if public_url:
        links.append(f"<a href='{escape(public_url, quote=True)}'>DergiPark</a>")
    if local_pdf:
        links.append(f"<a href='/pdf/{paper_id}'>Yerel PDF</a>")
    if pdf_url:
        links.append(f"<a href='{escape(pdf_url, quote=True)}'>PDF</a>")
    rows = "".join(
        f"<tr id='olcum-{m['id']}'><th scope='row'>{escape(m['property_key'])}</th>"
        f"<td>{m['value']} {escape(m['unit_raw'] or '')}</td>"
        f"<td>s.{m['page_no']}</td>"
        f"<td><q>{escape(m['quote_span'] or '')}</q></td>"
        "<td>"
        + (
            f"<a href='/pdf/{paper_id}#page={m['page_no']}'>Yerel PDF s.{m['page_no']}</a>"
            if local_pdf
            else ""
        )
        + (
            f" <a href='{escape(pdf_url, quote=True)}#page={m['page_no']}'>PDF s.{m['page_no']}</a>"
            if pdf_url
            else ""
        )
        + "</td></tr>"
        for m in measures
    )
    pdf_link_count = sum(1 for _ in measures if local_pdf or pdf_url)
    summary = (
        f"Ekran okuyucu özeti: {len(measures)} kanıtlı ölçüm; "
        f"{pdf_link_count} satırda PDF bağlantısı, tüm satırlarda sayfa ve alıntı var."
    )
    evidence_table = (
        "<section aria-labelledby='evidence-heading'>"
        f"<h3 id='evidence-heading'>Kanıtlı ölçümler ({len(measures)})</h3>"
        f"<p class='sr-only' id='evidence-summary'>{escape(summary)}</p>"
        "<div class='table-region' role='region' aria-label='Kanıt tablosu'"
        " aria-describedby='evidence-summary' tabindex='0'>"
        "<table><caption>Kanıtlı ölçümler ve sayfa bağlantıları</caption>"
        "<thead><tr><th scope='col'>Özellik</th><th scope='col'>Değer</th>"
        "<th scope='col'>Sayfa</th><th scope='col'>Alıntı</th>"
        "<th scope='col'>PDF</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></div></section>"
    )
    body = f"<h2>{escape(article['title'])}</h2><p>{' · '.join(links)}</p>{evidence_table}"
    return _render(article["title"], body)
