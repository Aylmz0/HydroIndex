"""Local PDF and map routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from hydroindex_web.deps import (
    MAP_ASSET_VERSION,
    _article_link_map,
    _local_pdf_path,
    _render,
    _session,
)

router = APIRouter()

# Static asset Cache-Control policy (issue #145). Vite emits content-hashed
# files under /_app/immutable/, so they are safe to cache immutably for a year.
# Local OFL fonts live 30 days; static twin/entity/card assets live one hour.
# HTML shells are no-cache (always revalidate so deploys pick up new chunks)
# and dynamic /api/* responses stay fresh (no-cache) unless an endpoint sets a
# more specific Cache-Control header (middleware uses setdefault semantics).
IMMUTABLE_ASSET_PREFIX = "/_app/immutable/"
FONT_ASSET_PREFIX = "/fonts/"
HOUR_STATIC_PREFIXES = ("/twin/", "/entity-workshop/", "/cards/", "/layers/", "/textures/")


def cache_control_for_path(path: str) -> str | None:
    """Return the static/API Cache-Control policy for a request path.

    Args:
        path: URL path without host or query string.

    Returns:
        A Cache-Control value, or None for paths that keep their default
        (PDF files, panel /assets files and other non-web-ui responses).
    """
    if path.startswith(IMMUTABLE_ASSET_PREFIX):
        return "public, max-age=31536000, immutable"
    if path.startswith(FONT_ASSET_PREFIX):
        return "public, max-age=2592000"
    if path.startswith(HOUR_STATIC_PREFIXES):
        return "public, max-age=3600"
    if path == "/api" or path.startswith("/api/"):
        return "no-cache"
    return None


def _pdf_file(path, paper_id: int) -> FileResponse:
    """Return the allowlisted PDF with Range support and private caching."""
    return FileResponse(
        path,
        media_type="application/pdf",
        headers={
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="hydroindex-{paper_id}.pdf"',
        },
    )


@router.get("/pdf/{paper_id}", response_class=HTMLResponse)
def local_pdf(paper_id: int, request: Request):
    """Serve the embedded PDF.js evidence viewer for an allowlisted PDF.

    A request carrying a Range header still receives the PDF bytes, so existing
    byte-range clients keep working on the historical evidence URL.

    Args:
        paper_id: Article row ID.
        request: Incoming request (Range switches to the raw PDF bytes).

    Returns:
        Viewer HTML, a Range-capable PDF file response, or a 302 redirect to
        the validated DergiPark PDF/article URL when no local PDF exists.

    Raises:
        HTTPException: 404 when neither a local PDF nor a public link exists.
    """
    with _session() as conn:
        path = _local_pdf_path(conn, paper_id)
        if path is None:
            links = _article_link_map(conn, [paper_id]).get(paper_id, {})
            target = links.get("pdf_url") or links.get("dergipark_url")
            if target:
                return RedirectResponse(url=target, status_code=302)
    if path is None:
        raise HTTPException(status_code=404, detail="Yerel PDF yok")
    if request.headers.get("range"):
        return _pdf_file(path, paper_id)
    body_html = f"""
<section id="pdf-viewer" class="pdf-viewer" data-pdf-url="/pdf/{paper_id}/file"
 role="region" aria-label="PDF kanıt görüntüleyici" tabindex="0">
<div class="pdf-toolbar" role="toolbar" aria-label="PDF sayfa gezinme">
<button type="button" id="pdf-prev" aria-label="Önceki sayfa" disabled>← Önceki</button>
<label for="pdf-page">Sayfa</label>
<input id="pdf-page" type="number" min="1" value="1" inputmode="numeric"
 aria-describedby="pdf-page-count">
<span id="pdf-page-count" class="pdf-page-count">/ ?</span>
<button type="button" id="pdf-next" aria-label="Sonraki sayfa" disabled>Sonraki →</button>
<a class="pdf-download" href="/pdf/{paper_id}/file" download>PDF dosyasını indir</a>
</div>
<p id="pdf-status" class="pdf-status" role="status" aria-live="polite">PDF yükleniyor…</p>
<canvas id="pdf-canvas" class="pdf-canvas" role="img" aria-label="PDF sayfası"
 aria-describedby="pdf-text"></canvas>
<div id="pdf-text" class="sr-only"></div>
<noscript><p class="pdf-noscript">Gömülü görüntüleyici için JavaScript gerekir.
<a href="/pdf/{paper_id}/file">PDF dosyasını açın</a>; her ölçümün sayfa ve alıntısı
<a href="/makaleler/{paper_id}">kanıt sayfasında</a> metin olarak durur.</p></noscript>
</section>
<link rel="stylesheet" href="/assets/pdfjs/viewer.css">
<script type="module" src="/assets/pdfjs/viewer.js"></script>
<p><a href="/makaleler/{paper_id}">Kanıt sayfasına dön</a></p>"""
    return _render("PDF kanıtı", body_html)


@router.get("/pdf/{paper_id}/file")
def local_pdf_file(paper_id: int) -> FileResponse:
    """Serve raw bytes of an allowlisted harvested PDF from the same origin.

    Args:
        paper_id: Article row ID.

    Returns:
        PDF file response with Range support.

    Raises:
        HTTPException: 404 when the article or local PDF is unknown.
    """
    with _session() as conn:
        path = _local_pdf_path(conn, paper_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Yerel PDF yok")
    return _pdf_file(path, paper_id)


@router.get("/harita", response_class=HTMLResponse)
def map_page() -> HTMLResponse:
    """Leaflet map with water-body markers (CDN tiles).

    Returns:
        Map HTML page.
    """
    body_html = f"""
<div id="map" style="height: 70vh"></div>
<p id="map-status" role="status">Harita yükleniyor…</p>
<link rel="stylesheet" href="/assets/vendor/leaflet.css">
<script src="/assets/vendor/leaflet.js" defer></script>
<script src="/assets/map.js?v={MAP_ASSET_VERSION}" defer></script>"""
    return _render("Harita", body_html)
