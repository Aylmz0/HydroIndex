"""Isolated, database-independent Faz 6 aesthetic prototype.

The prototype renders a frozen, audited sample from the live cachy snapshot.
It never queries or writes the operational database; its purpose is visual and
interaction approval before the production atlas is built.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

_PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = _PACKAGE_DIR / "static" / "prototype"
TEMPLATE_DIR = _PACKAGE_DIR / "templates" / "prototype"
_FIXTURE_PATH = _PACKAGE_DIR / "prototype_fixture.json"
_HABITAT_FIXTURE_PATH = _PACKAGE_DIR / "prototype_habitat_fixture.json"
_PREVIEW_STATES = ("normal", "loading", "empty", "conflict", "error")
HABITAT_PERIOD_YEARS = 5

router = APIRouter(prefix="/prototip")
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
_FIXTURE = json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))
_HABITAT_FIXTURE = json.loads(_HABITAT_FIXTURE_PATH.read_text(encoding="utf-8"))
_BODIES = {body["id"]: body for body in _FIXTURE["bodies"]}
_MEASUREMENTS = _FIXTURE["measurements"]
_PROPERTIES = sorted({row["property_key"] for row in _MEASUREMENTS})
_UNITS = sorted({row["unit_si"] for row in _MEASUREMENTS})


def _body_measurements(body_id: int) -> list[dict]:
    """Return frozen measurements for one water body."""
    return [row for row in _MEASUREMENTS if row["water_body_id"] == body_id]


def _conflict_rows(rows: list[dict]) -> list[dict]:
    """Return rows from the first same-body/property/unit/year conflict."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        key = (
            row["water_body_id"],
            row["property_key"],
            row["unit_si"],
            row["time_start"],
        )
        groups[key].append(row)
    for group in groups.values():
        if (
            len({row["value_si"] for row in group}) > 1
            and len({row["paper_id"] for row in group}) > 1
        ):
            return group
    return []


def _context(request: Request) -> dict:
    """Build the shared template context with snapshot provenance."""
    return {
        "request": request,
        "snapshot_sha256": _FIXTURE["snapshot_sha256"],
        "source_db": _FIXTURE["source_db"],
        "bodies": list(_BODIES.values()),
        "properties": _PROPERTIES,
        "units": _UNITS,
        "state_labels": {
            "normal": "Normal",
            "loading": "Yükleniyor",
            "empty": "Boş sonuç",
            "conflict": "Çelişki",
            "error": "Hata",
        },
    }


@router.get("", response_class=HTMLResponse, name="prototype_home")
def home(request: Request) -> HTMLResponse:
    """Render the general-reader prototype homepage.

    Args:
        request: Incoming request.

    Returns:
        Rendered prototype homepage.
    """
    counts = Counter(row["water_body_id"] for row in _MEASUREMENTS)
    cards = [{**body, "measurement_count": counts[body["id"]]} for body in _BODIES.values()]
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={**_context(request), "cards": cards, "active_page": "home"},
    )


@router.get("/su-detay", response_class=HTMLResponse, name="prototype_water_detail")
def water_detail(
    request: Request,
    body: int = Query(default=1, ge=1),
) -> HTMLResponse:
    """Render a water-body detail and ecosystem-section prototype.

    Args:
        request: Incoming request.
        body: Frozen fixture water-body id.

    Returns:
        Rendered detail page.

    Raises:
        HTTPException: 404 when the fixture has no such body.
    """
    selected = _BODIES.get(body)
    if selected is None:
        raise HTTPException(status_code=404, detail="Su varlığı yok")
    rows = _body_measurements(body)
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["property_key"]].append(row)
    return templates.TemplateResponse(
        request=request,
        name="water_detail.html",
        context={
            **_context(request),
            "body": selected,
            "rows": rows[:24],
            "grouped": dict(grouped),
            "active_page": "detail",
        },
    )


@router.get("/habitat", response_class=HTMLResponse, name="prototype_habitat")
def habitat(request: Request) -> HTMLResponse:
    """Render the interactive 2.5D parallax Van Gölü habitat prototype (PH.2).

    Args:
        request: Incoming request.

    Returns:
        Rendered Van habitat prototype page with embedded audited fixture.
    """
    safe_payload = json.dumps(_HABITAT_FIXTURE, ensure_ascii=False).replace("</", "<\\/")
    return templates.TemplateResponse(
        request=request,
        name="habitat.html",
        context={
            **_context(request),
            "habitat": _HABITAT_FIXTURE,
            "habitat_json": safe_payload,
            "period_years": HABITAT_PERIOD_YEARS,
            "active_page": "habitat",
        },
    )


@router.get("/arastirma", response_class=HTMLResponse, name="prototype_research")
def research(
    request: Request,
    property_key: str = Query(default="", alias="property"),
    unit: str = Query(default=""),
    state: str = Query(default="normal"),
) -> HTMLResponse:
    """Render the scientific explorer and explicit UI-state previews.

    Args:
        request: Incoming request.
        property_key: Optional frozen property filter.
        unit: Optional canonical-unit filter.
        state: Closed preview-state vocabulary.

    Returns:
        Rendered research page.

    Raises:
        HTTPException: 400 when the preview state is unknown.
    """
    if state not in _PREVIEW_STATES:
        raise HTTPException(status_code=400, detail="bilinmeyen önizleme durumu")
    rows = [
        row
        for row in _MEASUREMENTS
        if (not property_key or row["property_key"] == property_key)
        and (not unit or row["unit_si"] == unit)
    ]
    if state == "conflict":
        rows = _conflict_rows(rows)
    elif state in {"loading", "empty", "error"}:
        rows = []
    return templates.TemplateResponse(
        request=request,
        name="research.html",
        context={
            **_context(request),
            "rows": rows[:50],
            "selected_property": property_key,
            "selected_unit": unit,
            "state": state,
            "active_page": "research",
        },
    )
