"""HydroIndex read-only web application assembly (Phase 4 / Faz 6).

The panel opens the operational SQLite file only with ``mode=ro``; WAL lets
it read while the miner writes. Turkish UI. DB path from HYDROINDEX_DB, else
data/HydroIndex.sqlite under the repository root.

Routes live in focused router modules; this module only wires dependencies,
static mounts and routers together.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from hydroindex_web.compare import build_compare_router
from hydroindex_web.deps import _observation_filter, _render, _session, _snapshot_hash
from hydroindex_web.exports import build_exports_router
from hydroindex_web.home import build_home_router
from hydroindex_web.lake import build_lake_router
from hydroindex_web.prototype import STATIC_DIR
from hydroindex_web.prototype import router as prototype_router
from hydroindex_web.reader import build_reader_router
from hydroindex_web.routes_api import router as api_router
from hydroindex_web.routes_habitat_api import router as habitat_api_router
from hydroindex_web.routes_panel import router as panel_router
from hydroindex_web.routes_static import cache_control_for_path
from hydroindex_web.routes_static import router as static_router
from hydroindex_web.routes_twin_api import manifest_lists_lake
from hydroindex_web.routes_twin_api import router as twin_api_router
from hydroindex_web.scenario_ui import build_scenario_ui_router
from hydroindex_web.share import build_share_router

PANEL_STATIC_DIR = Path(__file__).resolve().parent / "static"


def _configured_web_ui_dir() -> Path:
    """Configured web-ui dist dir (SvelteKit adapter-static) (``HYDROINDEX_WEB_UI_DIR`` or repo default)."""
    configured = os.environ.get("HYDROINDEX_WEB_UI_DIR")
    return (
        Path(configured) if configured else Path(__file__).resolve().parents[3] / "web-ui" / "dist"
    )


def _web_ui_preview_dir() -> Path | None:
    """Return the static web-ui preview dir only when the gate is explicitly on.

    Stage 1a (issue #40): ``HYDROINDEX_PREVIEW_UI=1`` mounts the pre-built
    ``packages/web-ui/dist`` bundle read-only at ``/preview-ui``. Default is
    off, so live Jinja routes and tests stay untouched. No Node.js runtime
    is involved on the server.
    """
    if os.environ.get("HYDROINDEX_PREVIEW_UI", "").lower() not in {"1", "true", "yes"}:
        return None
    directory = _configured_web_ui_dir()
    return directory if directory.is_dir() else None


def _web_ui_dir() -> Path | None:
    """Return the production web-ui dist dir for the Stage 1b cutover (#41, SvelteKit #47).

    Production serving of ``packages/web-ui/dist`` at ``/``, ``/harita`` and
    ``/sular/{id}`` is enabled by ``HYDROINDEX_SERVE_UI=1`` in the deployment
    environment (zero Node.js runtime on the VDS; FastAPI only serves files
    + /api/v1). Rollback: unset it or set ``HYDROINDEX_SERVE_UI=0`` — the
    Jinja routes registered below serve the same paths again; ``/api/v1/*``
    is unaffected either way. Without the gate (dev/CI, fresh checkout) the
    Jinja fallback and its tests stay exactly as before.
    """
    if os.environ.get("HYDROINDEX_SERVE_UI", "").lower() not in {"1", "true", "yes"}:
        return None
    directory = _configured_web_ui_dir()
    return directory if directory.is_dir() else None


app = FastAPI(title="HydroIndex")

_CSP = (
    "default-src 'self'; img-src 'self' data: blob: https://server.arcgisonline.com;"
    " style-src 'self' 'unsafe-inline'; script-src 'self'; worker-src 'self' blob:;"
    " connect-src 'self'; base-uri 'self'; frame-ancestors 'none'; object-src 'none'"
)

_INLINE_SCRIPT_RE = re.compile(
    r"<script(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL
)


def _inline_script_hashes(dist_dir: Path | None) -> list[str]:
    """Return CSP sha256 source hashes for inline scripts in the static shell."""
    if dist_dir is None or not dist_dir.is_dir():
        return []
    hashes: set[str] = set()
    for html in sorted(dist_dir.rglob("*.html")):
        try:
            text = html.read_text(encoding="utf-8")
        except OSError:
            continue
        for match in _INLINE_SCRIPT_RE.finditer(text):
            digest = hashlib.sha256(match.group(1).encode("utf-8")).digest()
            hashes.add("'sha256-" + base64.b64encode(digest).decode("ascii") + "'")
    return sorted(hashes)


def _web_ui_csp(dist_dir: Path | None) -> str:
    """Strict web-ui CSP: own bundle only plus hashed inline bootstrap, no unsafe-inline JS."""
    script_src = " ".join(["'self'", *_inline_script_hashes(dist_dir)])
    return _CSP.replace("script-src 'self';", f"script-src {script_src};").replace(
        "connect-src 'self';",
        "connect-src 'self' https://server.arcgisonline.com; font-src 'self' data:;",
    )


# SvelteKit emits a small inline bootstrap script in every shell page; web-ui
# pages allow only those exact script hashes (no 'unsafe-inline'). The
# Jinja/PDF pages keep the strict _CSP above (see test_pdfjs_viewer).
_CSP_WEB_UI = _CSP


@app.middleware("http")
async def security_headers(request, call_next):
    """Attach same-origin CSP, MIME sniffing protection and asset caching."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    path = request.url.path
    is_astro_page = globals().get("_web_ui_dist") is not None and (
        path in {"/", "/harita", "/atlas", "/karsilastir", "/ikiz"}
        or path.startswith("/sular/")
        or path.startswith("/ikiz/")
    )
    response.headers.setdefault("Content-Security-Policy", _CSP_WEB_UI if is_astro_page else _CSP)
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=3600"
    else:
        cache_control = cache_control_for_path(path)
        if cache_control is None and "text/html" in response.headers.get("content-type", ""):
            cache_control = "no-cache"
        if cache_control is not None:
            response.headers.setdefault("Cache-Control", cache_control)
    return response


app.include_router(prototype_router)


@app.get("/prototype", include_in_schema=False)
def prototype_redirect() -> RedirectResponse:
    """Redirect English /prototype alias to the Turkish habitat prototype."""
    return RedirectResponse("/prototip/habitat", status_code=307)


# --- Stage 1b production cutover (#41/#47): static SvelteKit dist/ serving ---
# Registered BEFORE the Jinja routers below so /, /harita and /sular/{id}
# serve the pre-built bundle when _web_ui_dir() resolves a dist dir.
# Rollback: HYDROINDEX_SERVE_UI=0 -> these routes are not registered and the
# Jinja home/lake routers serve the same paths again. /api/v1/* (mode=ro)
# and all other Jinja routes are unaffected either way. Zero Node.js runtime.
_web_ui_dist = _web_ui_dir()
_CSP_WEB_UI = _web_ui_csp(_web_ui_dist)


def _dist_file(*parts: str) -> Path | None:
    """Return the first existing dist file for ``parts`` (dir index or .html)."""
    if _web_ui_dist is None:
        return None
    candidates = [
        _web_ui_dist.joinpath(*parts, "index.html"),
        _web_ui_dist.joinpath(*parts).with_suffix(".html"),
        _web_ui_dist.joinpath(*parts),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


if _web_ui_dist is not None:
    # SvelteKit adapter-static emits _app/ (JS/CSS chunks incl. the MapLibre
    # worker chunk); legacy Astro builds emitted _astro/. Mount whichever
    # asset dirs exist, plus the panorama art dirs (absolute /layers/...,
    # /textures/..., /cards/... and /fonts/... URLs in the bundle).
    for _asset_dir in (
        "_app",
        "_astro",
        "fonts",
        "layers",
        "textures",
        "cards",
        "twin",
        "entity-workshop",
    ):
        _dir = _web_ui_dist / _asset_dir
        if _dir.is_dir():
            app.mount(
                f"/{_asset_dir}",
                StaticFiles(directory=str(_dir)),
                name=f"web-ui-{_asset_dir}",
            )

    @app.get("/", include_in_schema=False)
    def serve_web_ui_root() -> FileResponse:
        """Serve the static web-ui atlas home page."""
        target = _dist_file("index")
        if target is None:  # pragma: no cover - dist/index.html checked at mount
            return FileResponse(_web_ui_dist / "index.html")
        return FileResponse(target)

    @app.get("/harita", include_in_schema=False)
    def serve_web_ui_harita() -> FileResponse:
        """Serve the static web-ui atlas map page."""
        target = _dist_file("harita")
        assert target is not None, "dist/harita missing from web-ui build"
        return FileResponse(target)

    @app.get("/atlas", include_in_schema=False)
    def serve_web_ui_atlas() -> FileResponse:
        """Serve the static web-ui atlas overview page (issue #50)."""
        target = _dist_file("atlas")
        assert target is not None, "dist/atlas missing from web-ui build"
        return FileResponse(target)

    @app.get("/karsilastir", include_in_schema=False)
    def serve_web_ui_compare() -> FileResponse:
        """Serve the static web-ui multi-lake comparison page (issue #50)."""
        target = _dist_file("karsilastir")
        assert target is not None, "dist/karsilastir missing from web-ui build"
        return FileResponse(target)

    @app.get("/sular/{body_id}", include_in_schema=False)
    def serve_web_ui_detail(body_id: int) -> FileResponse:
        """Serve the static web-ui detail shell for any water-body id.

        The shell reads the id from the URL and fetches /api/v1, so one
        pre-built page serves every id (no per-id prerender, no Node runtime).
        """
        target = (
            _dist_file("sular", str(body_id))
            or _dist_file("sular", "1")
            or (_web_ui_dist / "sular.html" if (_web_ui_dist / "sular.html").is_file() else None)
        )
        assert target is not None, "dist/sular shell missing from SvelteKit build"
        return FileResponse(target)

    @app.get("/ikiz", include_in_schema=False)
    def serve_web_ui_twin_catalog() -> FileResponse:
        """Serve the static web-ui digital-twin discovery index (`/ikiz`).

        The index is a prerendered shell that reads the static
        `/twin/manifest.json` catalog; no per-id prerender, no Node runtime.
        """
        target = _dist_file("ikiz")
        assert target is not None, "dist/ikiz catalog missing from web-ui build"
        return FileResponse(target)

    @app.get("/ikiz/{body_id}", include_in_schema=False)
    def serve_web_ui_twin(body_id: int) -> FileResponse:
        """Serve the static web-ui digital-twin shell for any water-body id.

        The additive `/ikiz/{id}` route is client-rendered (one static shell
        for every id) and loads read-only twin bundles through the API with
        static `/twin/` fallback; no per-id prerender, no Node runtime. Access
        is gated only by the static twin manifest and bundle file (fail closed,
        no SQLite lookup).
        """
        target = (
            _dist_file("ikiz", str(body_id))
            or _dist_file("ikiz", "1")
            or (_web_ui_dist / "sular.html" if (_web_ui_dist / "sular.html").is_file() else None)
        )
        assert target is not None, "dist/ikiz shell missing from SvelteKit build"
        known = manifest_lists_lake(_web_ui_dist / "twin", body_id)
        return FileResponse(target, status_code=200 if known else 404)


app.mount(
    "/prototip/assets",
    StaticFiles(directory=str(STATIC_DIR)),
    name="prototype-assets",
)
app.mount(
    "/assets",
    StaticFiles(directory=str(PANEL_STATIC_DIR)),
    name="panel-assets",
)

app.include_router(
    build_home_router(
        _session,
        _observation_filter,
        _snapshot_hash,
        _render,
    )
)
app.include_router(panel_router)
app.include_router(api_router)
app.include_router(twin_api_router)
app.include_router(habitat_api_router)
app.include_router(static_router)
app.include_router(
    build_lake_router(
        _session,
        _observation_filter,
        _snapshot_hash,
        _render,
    )
)
app.include_router(
    build_exports_router(
        _session,
        _observation_filter,
        _snapshot_hash,
    )
)
app.include_router(
    build_compare_router(
        _session,
        _observation_filter,
        _snapshot_hash,
    )
)
app.include_router(
    build_share_router(
        _session,
        _observation_filter,
        _snapshot_hash,
    )
)
app.include_router(build_scenario_ui_router(_render))
app.include_router(
    build_reader_router(
        _session,
        _render,
        _snapshot_hash,
        _observation_filter,
    )
)

_preview_ui_dir = _web_ui_preview_dir()
if _preview_ui_dir is not None:
    app.mount(
        "/preview-ui",
        StaticFiles(directory=_preview_ui_dir, html=True),
        name="preview-ui",
    )
