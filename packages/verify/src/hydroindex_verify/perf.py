"""Bounded local performance baseline for read-only panel endpoints."""

from __future__ import annotations

import json
import resource
import statistics
import time
from collections.abc import Callable, Iterable
from pathlib import Path

_MAX_REQUESTS = 200


def measure(
    call: Callable[[], object],
    *,
    iterations: int,
    budget_ms: float,
) -> dict:
    """Measure p50/p95 latency and peak RSS for a bounded local call loop."""
    if not 1 <= iterations <= _MAX_REQUESTS:
        raise ValueError("iterations must be between 1 and 200")
    samples: list[float] = []
    for _ in range(iterations):
        started = time.perf_counter()
        result = call()
        if getattr(result, "status_code", 200) >= 400:
            raise ValueError(f"benchmark call failed: {result}")
        samples.append((time.perf_counter() - started) * 1000)
    ordered = sorted(samples)
    p50 = statistics.median(ordered)
    p95 = ordered[min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))]
    peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    return {
        "iterations": iterations,
        "p50_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
        "budget_ms": budget_ms,
        "within_budget": p95 <= budget_ms,
        "peak_rss_mb": round(peak_rss_mb, 1),
        "scope": "local baseline; cachy measurement remains separate",
    }


def write_report(results: dict, output: Path) -> Path:
    """Write a deterministic JSON performance report."""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


def run_panel_baseline(
    routes: Iterable[tuple[str, Callable[[], object]]],
    *,
    output: Path,
    iterations: int = 30,
    budget_ms: float = 200.0,
) -> dict:
    """Benchmark a bounded set of read-only panel routes."""
    results = {
        name: measure(call, iterations=iterations, budget_ms=budget_ms) for name, call in routes
    }
    write_report(results, output)
    return results


__all__ = ["measure", "run_panel_baseline", "write_report"]
