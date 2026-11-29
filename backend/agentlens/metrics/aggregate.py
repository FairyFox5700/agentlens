"""Aggregate reliability and cost computations. Pricing is configuration, never hardcoded."""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any


def percentile(values: Sequence[float], p: float) -> float | None:
    """Nearest-rank percentile: the smallest value with at least p% of observations <= it."""
    if not values:
        return None
    s = sorted(values)
    rank = max(1, math.ceil(p / 100.0 * len(s)))
    return s[min(rank, len(s)) - 1]


def reliability_summary(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"samples": 0, "success_rate": None, "failure_rate": None, "timeout_rate": None,
                "retry_rate": None, "avg_latency_ms": None, "p50_latency_ms": None,
                "p95_latency_ms": None, "p99_latency_ms": None}
    lat = [r["latency_ms"] for r in rows]
    return {
        "samples": n,
        "success_rate": sum(1 for r in rows if r["status"] == "ok") / n,
        "failure_rate": sum(1 for r in rows if r["status"] == "error") / n,
        "timeout_rate": sum(1 for r in rows if r["status"] == "timeout") / n,
        "retry_rate": sum(1 for r in rows if r.get("retries", 0) >= 1) / n,
        "avg_latency_ms": sum(lat) / n,
        "p50_latency_ms": percentile(lat, 50),
        "p95_latency_ms": percentile(lat, 95),
        "p99_latency_ms": percentile(lat, 99),
    }


def cost_estimate(model: str, input_tokens: int, output_tokens: int,
                  pricing: dict[str, dict[str, float]] | None) -> float | None:
    """Return None when no pricing is configured for the model; prices are user-supplied per 1k tokens."""
    if not pricing or model not in pricing:
        return None
    p = pricing[model]
    return input_tokens / 1000.0 * p["input_per_1k"] + output_tokens / 1000.0 * p["output_per_1k"]
