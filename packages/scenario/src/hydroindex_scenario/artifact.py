"""Deterministic, atomic scenario run artifacts."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path


def canonical_hash(value: object) -> str:
    """Return a SHA-256 for canonical JSON data."""
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_manifest(
    *,
    config: Mapping[str, object],
    inputs: Sequence[Mapping[str, object]],
    outputs: Sequence[Mapping[str, object]],
    run_id: str,
    scenario_id: str,
    model_version: str = "hydroindex-0d-v1",
    seed: int = 0,
    created_at: str = "1970-01-01T00:00:00+00:00",
    validation: Mapping[str, object] | None = None,
) -> dict:
    """Build a reproducible scenario manifest."""
    return {
        "run_id": run_id,
        "scenario_id": scenario_id,
        "model_class": "exploratory_0d_1d",
        "model_version": model_version,
        "config_hash": canonical_hash(config),
        "input_dataset_hash": canonical_hash(inputs),
        "output_hash": canonical_hash(outputs),
        "seed": seed,
        "created_at": created_at,
        "scientific_status": "exploratory_scenario",
        "calibration_status": "not_run",
        "validation_status": "not_run",
        "validation": dict(validation or {}),
        "assumptions": list(config.get("assumptions", [])),
    }


def _atomic_json(path: Path, value: object) -> None:
    """Atomically write a JSON artifact."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_run(
    output_dir: str | Path,
    *,
    manifest: Mapping[str, object],
    inputs: Sequence[Mapping[str, object]],
    outputs: Sequence[Mapping[str, object]],
    metrics: Mapping[str, object],
    report: str,
) -> dict[str, str]:
    """Write a complete scenario run directory and return artifact hashes."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    _atomic_json(directory / "manifest.json", manifest)
    _atomic_json(directory / "inputs.json", list(inputs))
    _atomic_json(directory / "outputs.json", list(outputs))
    _atomic_json(directory / "metrics.json", metrics)
    _atomic_json(directory / "validation.json", manifest.get("validation", {}))
    (directory / "report.md").write_text(report, encoding="utf-8")
    hashes = {}
    for path in sorted(directory.glob("*")):
        if path.is_file():
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    _atomic_json(directory / "checksums.json", hashes)
    return hashes
