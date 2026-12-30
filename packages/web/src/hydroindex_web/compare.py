"""Same-unit, evidence-preserving water-body comparison endpoints."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, Response

MAX_COMPARE_BODIES = 3
MAX_COMPARE_POINTS = 2_000


def _parse_bodies(value: str) -> list[int]:
    """Parse and validate a small comma-separated body-id set."""
    try:
        body_ids = [int(part) for part in value.split(",") if part.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="geçersiz varlık kimliği") from exc
    if not 2 <= len(body_ids) <= MAX_COMPARE_BODIES or len(set(body_ids)) != len(body_ids):
        raise HTTPException(
            status_code=422,
            detail="karşılaştırma için 2-3 farklı su varlığı gerekir",
        )
    return body_ids


def _filters(
    property_key: str,
    unit: str,
    from_year: int | None,
    to_year: int | None,
    body_ids: list[int],
    observation_filter: Callable[[str], tuple[str, list[int]]],
) -> tuple[str, list]:
    """Build the shared quality-filtered comparison predicate."""
    if from_year is not None and to_year is not None and from_year > to_year:
        raise HTTPException(status_code=422, detail="from_year > to_year")
    predicate, params = observation_filter("m")
    clauses = [predicate]
    params = list(params)
    marks = ",".join("?" for _ in body_ids)
    clauses.append(f"m.water_body_id IN ({marks})")
    params.extend(body_ids)
    clauses.append("m.property_key = ?")
    params.append(property_key)
    if unit:
        clauses.append("m.unit_si = ?")
        params.append(unit)
    if from_year is not None:
        clauses.append("CAST(m.time_start AS INTEGER) >= ?")
        params.append(from_year)
    if to_year is not None:
        clauses.append("CAST(m.time_start AS INTEGER) <= ?")
        params.append(to_year)
    return " AND ".join(clauses), params


def build_compare_router(
    session_factory: Callable[[], AbstractContextManager],
    observation_filter: Callable[[str], tuple[str, list[int]]],
    snapshot_hash: Callable[[], str],
) -> APIRouter:
    """Create comparison routes from the web app's read-only dependencies."""
    router = APIRouter(prefix="/api/v1")

    @router.get("/compare", response_class=JSONResponse)
    def compare(
        bodies: str = Query(..., description="Comma-separated water-body IDs (2-3)"),
        property_key: str = Query(..., alias="property"),
        unit: str = "",
        from_year: int | None = Query(default=None, ge=1900, le=2199),
        to_year: int | None = Query(default=None, ge=1900, le=2199),
    ) -> dict:
        """Compare observations from 2-3 bodies in a single property/unit facet.

        Args:
            bodies: Two or three distinct water-body IDs.
            property_key: Property to compare.
            unit: Optional canonical unit facet.
            from_year: Inclusive lower year.
            to_year: Inclusive upper year.

        Returns:
            Grouped points with source evidence and quality metadata.

        Raises:
            HTTPException: 404 for unknown bodies, 413 above the point cap.
        """
        body_ids = _parse_bodies(bodies)
        snapshot = snapshot_hash()
        descriptor = {
            "bodies": body_ids,
            "property": property_key,
            "unit": unit,
            "from_year": from_year,
            "to_year": to_year,
            "snapshot": snapshot,
        }
        query_hash = hashlib.sha256(
            json.dumps(descriptor, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        where, params = _filters(
            property_key, unit, from_year, to_year, body_ids, observation_filter
        )
        with session_factory() as conn:
            marks = ",".join("?" for _ in body_ids)
            names = {
                row[0]: row[1]
                for row in conn.execute(
                    f"SELECT id, name_tr FROM water_bodies WHERE id IN ({marks})", body_ids
                )
            }
            if set(names) != set(body_ids):
                raise HTTPException(status_code=404, detail="Bilinmeyen su varlığı")
            total = conn.execute(
                "SELECT COUNT(*) FROM measurements m WHERE " + where, params
            ).fetchone()[0]
            if total > MAX_COMPARE_POINTS:
                raise HTTPException(status_code=413, detail="karşılaştırma satır tavanı aşıldı")
            rows = conn.execute(
                "SELECT m.id, m.paper_id, m.water_body_id, m.property_key, m.value, m.unit_raw,"
                " m.value_si, m.unit_si, m.time_start, m.page_no, m.quote_span,"
                " m.extraction_method, a.title AS article_title, j.short_name AS journal"
                " FROM measurements m"
                " JOIN articles a ON a.id = m.paper_id"
                " JOIN journals j ON j.id = a.journal_id"
                " WHERE "
                + where
                + " ORDER BY m.property_key, m.unit_si, m.time_start, m.id LIMIT ?",
                (*params, MAX_COMPARE_POINTS),
            ).fetchall()
        grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for row in rows:
            item = dict(row)
            item["water_body"] = names[item["water_body_id"]]
            item["evidence_link"] = (
                f"/makaleler/{item['paper_id']}#olcum-{item['id']}" if "paper_id" in item else None
            )
            grouped[(item["property_key"], item["unit_si"] or "")].append(item)
        groups = [
            {
                "property_key": property_key_value,
                "unit_si": unit_value,
                "points": points,
                "point_count": len(points),
            }
            for (property_key_value, unit_value), points in sorted(grouped.items())
        ]
        return {
            "data_snapshot_hash": snapshot,
            "query_hash": query_hash,
            "generated_at": datetime.now(UTC).isoformat(),
            "bodies": [{"id": body_id, "name_tr": names[body_id]} for body_id in body_ids],
            "total_count": total,
            "groups": groups,
            "truncated": total > len(rows),
        }

    @router.get("/compare/citations")
    def compare_citations(
        bodies: str = Query(...),
        property_key: str = Query(..., alias="property"),
        unit: str = "",
        from_year: int | None = Query(default=None, ge=1900, le=2199),
        to_year: int | None = Query(default=None, ge=1900, le=2199),
    ) -> Response:
        """Export cited papers for a comparison as BibTeX.

        Args:
            bodies: Two or three distinct water-body IDs.
            property_key: Property to compare.
            unit: Optional canonical unit facet.
            from_year: Inclusive lower year.
            to_year: Inclusive upper year.

        Returns:
            BibTeX response with article records and evidence notes.

        Raises:
            HTTPException: 404 for unknown bodies.
        """
        body_ids = _parse_bodies(bodies)
        where, params = _filters(
            property_key, unit, from_year, to_year, body_ids, observation_filter
        )
        with session_factory() as conn:
            rows = conn.execute(
                "SELECT DISTINCT m.paper_id, a.title, a.publication_date, j.short_name"
                " FROM measurements m"
                " JOIN articles a ON a.id = m.paper_id"
                " JOIN journals j ON j.id = a.journal_id"
                " WHERE " + where + " ORDER BY m.paper_id LIMIT ?",
                (*params, MAX_COMPARE_POINTS),
            ).fetchall()
        entries: Iterator[str] = (
            "@article{hydroindex:"
            + str(row["paper_id"])
            + ",\n"
            + f"  title = {{{row['title'] or 'Untitled'}}},\n"
            + "  author = {HydroIndex corpus},\n"
            + f"  journal = {{{row['short_name'] or 'unknown'}}},\n"
            + f"  year = {{{str(row['publication_date'] or '')[:4] or 'unknown'}}},\n"
            + "  note = {HydroIndex evidence record; see paper page and quote},\n"
            + "  url = {/makaleler/"
            + str(row["paper_id"])
            + "}\n}\n"
            for row in rows
        )
        text = "".join(entries)
        return Response(
            text,
            media_type="application/x-bibtex; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="comparison.bib"'},
        )

    return router
