"""CLI for deterministic exploratory scenario runs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroindex_scenario.artifact import build_manifest, write_run
from hydroindex_scenario.mass_balance import ASSUMPTIONS, BalanceInput, simulate
from hydroindex_scenario.uncertainty import sample_perturbations, summarise
from hydroindex_scenario.validation import validate, validation_plan


def main(argv: list[str] | None = None) -> None:
    """Run a bounded 0D scenario and write its artifact directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="JSON config path")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    data = BalanceInput(
        volume_m3=float(config["volume_m3"]),
        mass_kg=float(config["mass_kg"]),
        q_in_m3_s=float(config["q_in_m3_s"]),
        q_out_m3_s=float(config["q_out_m3_s"]),
        c_in_kg_m3=float(config["c_in_kg_m3"]),
        area_m2=float(config.get("area_m2", 0.0)),
        precipitation_m_s=float(config.get("precipitation_m_s", 0.0)),
        evaporation_m_s=float(config.get("evaporation_m_s", 0.0)),
    )
    dt_s = float(config.get("dt_s", 1.0))
    steps = simulate(data, dt_s=dt_s, steps=int(config.get("steps", 1)))
    validation = validate(data, steps, dt_s=dt_s)
    validation["backtest"] = validation_plan(has_time_synchronised_data=False)
    outputs = [
        {
            "step": result.index,
            "volume_m3": result.volume_m3,
            "mass_kg": result.mass_kg,
            "concentration_kg_m3": result.concentration_kg_m3,
            "outflow_load_kg": result.outflow_load_kg,
            "status": result.status,
        }
        for result in steps
    ]
    samples = sample_perturbations(
        {"q_in_m3_s": data.q_in_m3_s, "q_out_m3_s": data.q_out_m3_s},
        {"q_in_m3_s": (0.8, 1.2), "q_out_m3_s": (0.8, 1.2)},
        samples=int(config.get("uncertainty_samples", 16)),
        seed=int(config.get("seed", 0)),
    )
    uncertainty = summarise([row["q_in_m3_s"] for row in samples])
    manifest = build_manifest(
        config={**config, "assumptions": list(ASSUMPTIONS)},
        inputs=[config],
        outputs=outputs,
        run_id=str(config.get("run_id", "local-run")),
        scenario_id=str(config.get("scenario_id", "local-scenario")),
        seed=int(config.get("seed", 0)),
        validation=validation,
    )
    report = (
        "# Keşif senaryosu\n\n"
        "Bu çıktı kalibre edilmemiş bir 0D keşif senaryosudur; ölçüm değildir.\n\n"
        f"Son hacim: {outputs[-1]['volume_m3']} m³\n"
        f"Son konsantrasyon: {outputs[-1]['concentration_kg_m3']}\n"
        f"Doğrulama: {validation['status']}\n"
        f"Belirsizlik P10/P50/P90: {uncertainty['p10']}/{uncertainty['p50']}/{uncertainty['p90']}\n"
    )
    write_run(
        args.output_dir,
        manifest=manifest,
        inputs=[config],
        outputs=outputs,
        metrics={"uncertainty": uncertainty, "validation": validation},
        report=report,
    )
    print(json.dumps({"run_id": manifest["run_id"], "steps": len(outputs)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
