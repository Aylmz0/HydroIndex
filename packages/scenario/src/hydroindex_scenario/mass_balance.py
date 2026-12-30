"""Deterministic 0D water and solute mass balance.

The volume and dissolved mass are updated separately; concentration is derived
only after both updates. Negative volume and dry states are explicit results,
never silently clamped.
"""

from __future__ import annotations

from dataclasses import dataclass

ASSUMPTIONS = (
    "well-mixed single compartment",
    "constant density",
    "rainfall has no solute",
    "evaporation removes water only",
    "outflow concentration equals compartment concentration",
    "fluxes are step averages",
)


@dataclass(frozen=True)
class BalanceInput:
    """Inputs for one explicit Euler step.

    Attributes:
        volume_m3: Current water volume.
        mass_kg: Current dissolved mass.
        q_in_m3_s: Inflow rate.
        q_out_m3_s: Outflow rate.
        c_in_kg_m3: Inflow concentration.
        area_m2: Surface area for precipitation/evaporation.
        precipitation_m_s: Rainfall rate.
        evaporation_m_s: Evaporation rate.
        other_in_m3_s: Additional inflow.
        other_out_m3_s: Additional withdrawal.
    """

    volume_m3: float
    mass_kg: float
    q_in_m3_s: float
    q_out_m3_s: float
    c_in_kg_m3: float
    area_m2: float = 0.0
    precipitation_m_s: float = 0.0
    evaporation_m_s: float = 0.0
    other_in_m3_s: float = 0.0
    other_out_m3_s: float = 0.0


@dataclass(frozen=True)
class BalanceStep:
    """Result of one balance step.

    Attributes:
        index: Step number.
        volume_m3: Volume after the step.
        mass_kg: Dissolved mass after the step.
        concentration_kg_m3: Derived concentration, None if volume is not positive.
        outflow_load_kg: Solute exported during the step.
        deficit_m3: Positive when requested outflow exceeds available water.
        status: One of ok, dry, deficit.
        assumptions: Copy of the model assumption list.
    """

    index: int
    volume_m3: float
    mass_kg: float
    concentration_kg_m3: float | None
    outflow_load_kg: float
    deficit_m3: float
    status: str
    assumptions: tuple[str, ...] = ASSUMPTIONS


def step(data: BalanceInput, dt_s: float, index: int = 1) -> BalanceStep:
    """Advance volume and dissolved mass by one explicit Euler step."""
    if dt_s <= 0:
        raise ValueError("dt_s must be positive")
    rainfall_m3_s = data.area_m2 * data.precipitation_m_s
    evaporation_m3_s = data.area_m2 * data.evaporation_m_s
    inflow = (data.q_in_m3_s + data.other_in_m3_s + rainfall_m3_s) * dt_s
    outflow = (data.q_out_m3_s + data.other_out_m3_s + evaporation_m3_s) * dt_s
    next_volume = data.volume_m3 + inflow - outflow
    deficit = -next_volume if next_volume < 0 else 0.0
    if deficit:
        # Do not clamp: keep the negative value and record the water deficit.
        pass
    concentration = data.mass_kg / data.volume_m3 if data.volume_m3 > 0 else None
    outflow_load = 0.0 if concentration is None else data.q_out_m3_s * concentration * dt_s
    inflow_load = data.q_in_m3_s * data.c_in_kg_m3 * dt_s
    next_mass = data.mass_kg + inflow_load - outflow_load
    next_concentration = next_mass / next_volume if next_volume > 0 else None
    status = "deficit" if deficit else ("dry" if next_volume <= 0 else "ok")
    return BalanceStep(
        index=index,
        volume_m3=next_volume,
        mass_kg=next_mass,
        concentration_kg_m3=next_concentration,
        outflow_load_kg=outflow_load,
        deficit_m3=deficit,
        status=status,
    )


def simulate(data: BalanceInput, dt_s: float, steps: int) -> list[BalanceStep]:
    """Run a fixed number of bounded deterministic steps."""
    if steps < 1 or steps > 10_000:
        raise ValueError("steps must be between 1 and 10000")
    current = data
    results: list[BalanceStep] = []
    for index in range(1, steps + 1):
        result = step(current, dt_s, index)
        results.append(result)
        current = BalanceInput(
            volume_m3=result.volume_m3,
            mass_kg=result.mass_kg,
            q_in_m3_s=data.q_in_m3_s,
            q_out_m3_s=data.q_out_m3_s,
            c_in_kg_m3=data.c_in_kg_m3,
            area_m2=data.area_m2,
            precipitation_m_s=data.precipitation_m_s,
            evaporation_m_s=data.evaporation_m_s,
            other_in_m3_s=data.other_in_m3_s,
            other_out_m3_s=data.other_out_m3_s,
        )
    return results
