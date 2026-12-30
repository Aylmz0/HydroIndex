"""Read-only UI for deterministic exploratory scenario artifacts."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from html import escape
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_WARNING = "Bu bir keşif senaryosudur; kalibre edilmemiştir ve ölçüm değildir."


def _scenario_dir() -> Path:
    """Resolve the read-only scenario artifact root."""
    configured = os.environ.get("HYDROINDEX_SCENARIO_DIR")
    if configured:
        return Path(configured)
    root = Path(__file__).resolve().parents[4]
    return root / "data" / "gold" / "scenarios"


def _load_json(path: Path) -> dict:
    """Load a JSON artifact, raising 404 for missing or invalid files."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Senaryo artifact'ı okunamadı") from exc
    if not isinstance(value, dict):
        raise HTTPException(status_code=404, detail="Geçersiz senaryo artifact'ı")
    return value


def build_scenario_ui_router(render: Callable[[str, str], HTMLResponse]) -> APIRouter:
    """Create read-only scenario list and detail routes."""
    router = APIRouter()

    @router.get("/senaryolar", response_class=HTMLResponse, name="scenario_list")
    def scenario_list() -> HTMLResponse:
        """List available scenario artifacts with their scientific status."""
        base = _scenario_dir()
        rows = []
        if base.is_dir():
            for directory in sorted(path for path in base.iterdir() if path.is_dir()):
                manifest_path = directory / "manifest.json"
                if not manifest_path.is_file():
                    continue
                manifest = _load_json(manifest_path)
                validation = manifest.get("validation") or {}
                status = validation.get("status") or manifest.get("validation_status", "not_run")
                rows.append(
                    f"<li><a href='/senaryolar/{escape(directory.name, quote=True)}'>"
                    f"{escape(directory.name)}</a> · "
                    f"{escape(str(manifest.get('scenario_id', '-')))} · "
                    f"{escape(str(status))}</li>"
                )
        body = (
            "<h1>Senaryo laboratuvarı</h1>"
            f"<p><strong>{_WARNING}</strong></p>"
            "<h2>Çalıştırmalar</h2>"
            + ("<ul>" + "".join(rows) + "</ul>" if rows else "<p>Henüz senaryoartifact'ı yok.</p>")
        )
        return render("Senaryo laboratuvarı", body)

    @router.get("/senaryolar/{run_id}", response_class=HTMLResponse, name="scenario_detail")
    def scenario_detail(run_id: str) -> HTMLResponse:
        """Show one scenario manifest and its bounded output table.

        Args:
            run_id: Artifact directory name.

        Returns:
            Scenario detail HTML.

        Raises:
            HTTPException: 404/422 for missing or unsafe artifacts.
        """
        if not _RUN_ID.fullmatch(run_id):
            raise HTTPException(status_code=422, detail="geçersiz çalıştırma kimliği")
        base = _scenario_dir().resolve()
        directory = (base / run_id).resolve()
        if directory.parent != base:
            raise HTTPException(status_code=422, detail="geçersiz çalıştırma yolu")
        manifest = _load_json(directory / "manifest.json")
        outputs = []
        inputs = []
        inputs_path = directory / "inputs.json"
        if inputs_path.is_file():
            value = json.loads(inputs_path.read_text(encoding="utf-8"))
            if isinstance(value, list):
                inputs = [row for row in value if isinstance(row, dict)][:20]
        input_lines = "".join(
            "<li>"
            + ", ".join(f"{escape(str(key))}={escape(str(val))}" for key, val in row.items())
            + "</li>"
            for row in inputs
        )
        outputs_path = directory / "outputs.json"
        if outputs_path.is_file():
            value = json.loads(outputs_path.read_text(encoding="utf-8"))
            if isinstance(value, list):
                outputs = [row for row in value if isinstance(row, dict)][:200]
        table_rows = "".join(
            "<tr>"
            f"<th scope='row'>{escape(str(row.get('step', '-')))}</th>"
            f"<td>{escape(str(row.get('volume_m3', '-')))}</td>"
            f"<td>{escape(str(row.get('concentration_kg_m3', '-')))}</td>"
            f"<td>{escape(str(row.get('status', '-')))}</td>"
            "</tr>"
            for row in outputs
        )
        body = (
            f"<h1>{escape(run_id)}</h1>"
            f"<p><strong>{_WARNING}</strong></p>"
            f"<p>Scenario: {escape(str(manifest.get('scenario_id', '-')))} · "
            f"Durum: {escape(str(manifest.get('scientific_status', '-')))}</p>"
            f"<p>config_hash: <code>{escape(str(manifest.get('config_hash', '-')))}</code></p>"
            f"<p>input_dataset_hash: <code>{escape(str(manifest.get('input_dataset_hash', '-')))}</code></p>"
            f"<p>code/model: <code>{escape(str(manifest.get('model_version', '-')))}</code></p>"
            + (f"<h2>Girdiler</h2><ul>{input_lines}</ul>" if input_lines else "")
            + "<table><caption>Senaryo adımları</caption><thead><tr>"
            "<th scope='col'>Adım</th><th scope='col'>Hacim (m³)</th>"
            "<th scope='col'>Konsantrasyon</th><th scope='col'>Durum</th>"
            f"</tr></thead><tbody>{table_rows}</tbody></table>"
        )
        return render(f"Senaryo {run_id}", body)

    return router
