"""Attribution-preserving share cards and Open Graph assets."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import AbstractContextManager
from html import escape
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response


def build_share_router(
    session_factory: Callable[[], AbstractContextManager],
    observation_filter: Callable[[str], tuple[str, list[int]]],
    snapshot_hash: Callable[[], str],
) -> APIRouter:
    """Create share routes from the web app's read-only dependencies."""
    router = APIRouter()

    def _load(body_id: int, conn: sqlite3.Connection) -> tuple[sqlite3.Row | None, int]:
        """Load a water body and its publishable observation count."""
        body = conn.execute(
            "SELECT id, name_tr, type, basin, area_km2, lat, lon FROM water_bodies WHERE id = ?",
            (body_id,),
        ).fetchone()
        if body is None:
            return None, 0
        predicate, params = observation_filter("m")
        count = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE m.water_body_id = ? AND {predicate}",
            (body_id, *params),
        ).fetchone()[0]
        return body, int(count)

    @router.get("/paylas/{body_id}", response_class=HTMLResponse, name="share_page")
    def share_page(body_id: int) -> HTMLResponse:
        """Render a shareable water-body page with canonical and OG metadata.

        Args:
            body_id: Water-body row ID.

        Returns:
            Share HTML page.

        Raises:
            HTTPException: 404 when the water body is unknown.
        """
        with session_factory() as conn:
            body, observation_count = _load(body_id, conn)
        if body is None:
            raise HTTPException(status_code=404, detail="Su varlığı yok")
        snapshot = snapshot_hash()
        title = f"{body['name_tr']} — HydroIndex"
        description = (
            f"{body['type']}, {body['basin'] or 'havza bilinmiyor'}; "
            f"{observation_count} kanıtlı ölçüm. Kaynak: HydroIndex/DergiPark."
        )
        text = f"""<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<link rel="canonical" href="/sular/{body_id}">
<meta property="og:title" content="{escape(title, quote=True)}">
<meta property="og:description" content="{escape(description, quote=True)}">
<meta property="og:image" content="/og/{body_id}.svg">
<meta property="og:url" content="/paylas/{body_id}">
<link rel="stylesheet" href="/assets/panel.css?v=5">
</head><body>
<a class="skip-link" href="#main">İçeriğe geç</a>
<main id="main" tabindex="-1">
<h1>{escape(body["name_tr"])}</h1>
<p>{escape(description)}</p>
<img src="/og/{body_id}.svg" alt="{escape(title, quote=True)} — kaynaklı ölçüm kartı">
<p><a href="/sular/{body_id}">Atlas sayfasını aç</a> ·
<a href="/api/v1/exports/observations?format=csv">Kanıtlı veriyi indir</a></p>
<p>Snapshot: <code>{escape(snapshot)}</code></p>
</main></body></html>"""
        return HTMLResponse(text)

    @router.get("/og/{body_id}.svg", name="og_image")
    def og_image(body_id: int) -> Response:
        """Render a deterministic SVG share card with source and snapshot.

        Args:
            body_id: Water-body row ID.

        Returns:
            SVG image response.

        Raises:
            HTTPException: 404 when the water body is unknown.
        """
        with session_factory() as conn:
            body, observation_count = _load(body_id, conn)
        if body is None:
            raise HTTPException(status_code=404, detail="Su varlığı yok")
        snapshot = snapshot_hash()
        name = xml_escape(str(body["name_tr"]))
        kind = xml_escape(str(body["type"]))
        basin = xml_escape(str(body["basin"] or "havza bilinmiyor"))
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" aria-label="HydroIndex kaynaklı su kartı">
<rect width="1200" height="630" fill="#f7f5ef"/>
<rect x="0" y="0" width="1200" height="18" fill="#146b78"/>
<text x="72" y="120" font-family="sans-serif" font-size="28" fill="#52676e">HYDROINDEX · KANITLI SU ATLASI</text>
<text x="72" y="220" font-family="sans-serif" font-size="68" font-weight="700" fill="#082f3a">{name}</text>
<text x="72" y="290" font-family="sans-serif" font-size="34" fill="#172b32">{kind} · {basin}</text>
<text x="72" y="380" font-family="sans-serif" font-size="42" fill="#0b4350">{observation_count} ölçüm · her sayı kaynağa götürür</text>
<text x="72" y="520" font-family="sans-serif" font-size="24" fill="#52676e">Kaynak: HydroIndex / DergiPark · Snapshot: {xml_escape(snapshot)}</text>
</svg>"""
        return Response(
            svg,
            media_type="image/svg+xml; charset=utf-8",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    return router
