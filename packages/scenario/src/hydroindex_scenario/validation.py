"""Mass-balance validation and honest validation-status records."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from hydroindex_scenario.mass_balance import BalanceInput, BalanceStep

STATUSES = ("not_run", "draft", "verified", "calibrated", "independently_validated")


def mass_residual(initial: BalanceInput, steps: Sequence[BalanceStep], dt_s: float) -> float:
    """Return accumulated water-balance residual in cubic metres."""
    expected = initial.volume_m3
    for _ in steps:
        net_in = (
            initial.q_in_m3_s + initial.other_in_m3_s + initial.area_m2 * initial.precipitation_m_s
        )
        net_out = (
            initial.q_out_m3_s + initial.other_out_m3_s + initial.area_m2 * initial.evaporation_m_s
        )
        expected += (net_in - net_out) * dt_s
    return (steps[-1].volume_m3 - expected) if steps else 0.0


def validate(
    initial: BalanceInput,
    steps: Sequence[BalanceStep],
    *,
    dt_s: float,
    tolerance_m3: float = 1e-9,
) -> dict[str, Any]:
    """Validate deterministic water-balance closure."""
    residual = mass_residual(initial, steps, dt_s)
    return {
        "status": "verified" if abs(residual) <= tolerance_m3 else "draft",
        "residual_m3": residual,
        "tolerance_m3": tolerance_m3,
        "scientifically_validated": False,
    }


def validation_plan(*, has_time_synchronised_data: bool, reason: str = "") -> dict[str, str]:
    """Report a backtest plan or an explicit not_run data-gap decision."""
    if not has_time_synchronised_data:
        return {
            "status": "not_run",
            "reason": reason or "zaman senkron hidrolojik veri yok",
        }
    return {
        "status": "planned",
        "method": "forward split on observed series",
        "reason": reason,
    }
