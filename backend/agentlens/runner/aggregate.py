"""Aggregate per-case results into experiment metrics (deterministic, reliability, cost)."""
from __future__ import annotations

from typing import Any

from agentlens.metrics.aggregate import cost_estimate, reliability_summary
from agentlens.metrics.registry import default_registry


def compute_metrics(rows: list[dict[str, Any]], model: str, pricing: dict[str, dict[str, float]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    sums: dict[str, list[float]] = {}
    meta: dict[str, str] = {}
    for r in rows:
        for name, sc in (r.get("scores") or {}).items():
            if sc.get("score") is None:
                continue
            sums.setdefault(name, []).append(float(sc["score"]))
            meta[name] = sc.get("metric_id", name)
    for name in sorted(sums):
        vals = sums[name]
        direction = default_registry.get(meta[name]).direction if meta[name] in default_registry.ids() else "higher"
        out.append({"name": name, "value": sum(vals) / len(vals), "n": len(vals), "direction": direction,
                    "kind": "deterministic"})
    n = len(rows)
    passed = sum(1 for r in rows if r["passed"])
    out.append({"name": "pass_rate", "value": passed / n if n else None, "n": n, "direction": "higher", "kind": "summary"})
    rel = reliability_summary([{"status": r["status"], "latency_ms": r["latency_ms"], "retries": r["retries"]} for r in rows])
    for key, direction in (("success_rate", "higher"), ("failure_rate", "lower"), ("timeout_rate", "lower"),
                           ("retry_rate", "lower"), ("avg_latency_ms", "lower"), ("p50_latency_ms", "lower"),
                           ("p95_latency_ms", "lower"), ("p99_latency_ms", "lower")):
        out.append({"name": key, "value": rel[key], "n": n, "direction": direction, "kind": "reliability"})
    in_t, out_t = sum(r["input_tokens"] for r in rows), sum(r["output_tokens"] for r in rows)
    calls = sum(r["model_calls"] for r in rows)
    cost = None
    if pricing and model in pricing:
        cost = sum(cost_estimate(model, r["input_tokens"], r["output_tokens"], pricing) or 0.0 for r in rows)
    cps = (cost / passed) if (cost is not None and passed) else None
    for name, val in (("input_tokens_total", in_t), ("output_tokens_total", out_t), ("total_tokens", in_t + out_t),
                      ("model_calls", calls), ("estimated_cost_usd", cost), ("cost_per_successful_task", cps)):
        out.append({"name": name, "value": None if val is None else float(val), "n": n, "direction": "lower", "kind": "cost"})
    return out
