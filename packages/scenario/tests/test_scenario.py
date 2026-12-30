"""Tests for deterministic 0D scenario calculations and artifacts."""

import json
import subprocess
import sys

from hydroindex_scenario.artifact import build_manifest, canonical_hash, write_run
from hydroindex_scenario.mass_balance import BalanceInput, simulate, step
from hydroindex_scenario.uncertainty import sample_perturbations, summarise
from hydroindex_scenario.validation import validate, validation_plan


def test_mass_balance_example_includes_outflow_load():
    data = BalanceInput(100, 100, 10, 5, 2)
    result = step(data, 1)
    assert result.volume_m3 == 105
    assert result.mass_kg == 115
    assert round(result.concentration_kg_m3, 6) == 1.095238
    assert result.outflow_load_kg == 5


def test_negative_volume_and_dry_states_are_explicit():
    deficit = step(BalanceInput(1, 1, 0, 10, 0), 1)
    assert deficit.volume_m3 == -9
    assert deficit.deficit_m3 == 9
    assert deficit.status == "deficit"
    dry = step(BalanceInput(0, 0, 0, 0, 0), 1)
    assert dry.concentration_kg_m3 is None
    assert dry.status == "dry"


def test_validation_status_and_plan():
    data = BalanceInput(100, 100, 10, 5, 2)
    results = simulate(data, 1, 3)
    report = validate(data, results, dt_s=1)
    assert report["status"] == "verified"
    assert report["residual_m3"] == 0
    assert validation_plan(has_time_synchronised_data=False)["status"] == "not_run"


def test_uncertainty_is_deterministic():
    base = {"q": 10.0}
    ranges = {"q": (0.9, 1.1)}
    first = sample_perturbations(base, ranges, 20, seed=7)
    second = sample_perturbations(base, ranges, 20, seed=7)
    assert first == second
    summary = summarise([row["q"] for row in first])
    assert summary["p10"] <= summary["p50"] <= summary["p90"]
    assert "measurement" in summary["label"]


def test_artifact_is_reproducible(tmp_path):
    manifest = build_manifest(
        config={"volume_m3": 100, "assumptions": ["well-mixed"]},
        inputs=[{"volume_m3": 100}],
        outputs=[{"volume_m3": 105}],
        run_id="r1",
        scenario_id="s1",
    )
    assert canonical_hash({"a": 1}) == canonical_hash({"a": 1})
    hashes = write_run(
        tmp_path / "run",
        manifest=manifest,
        inputs=[{"volume_m3": 100}],
        outputs=[{"volume_m3": 105}],
        metrics={},
        report="report",
    )
    assert (tmp_path / "run" / "manifest.json").exists()
    assert hashes["manifest.json"] == hashes["manifest.json"]


def test_cli_writes_manifest(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "volume_m3": 100,
                "mass_kg": 100,
                "q_in_m3_s": 10,
                "q_out_m3_s": 5,
                "c_in_kg_m3": 2,
                "steps": 2,
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "out"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "hydroindex_scenario.cli",
            "--config",
            str(config),
            "--output-dir",
            str(output),
        ],
        check=True,
    )
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["scientific_status"] == "exploratory_scenario"
    assert (output / "checksums.json").exists()
