"""End-to-end demo driven exclusively through the public HTTP API.

    seed -> baseline experiment -> degraded candidate -> regression comparison -> failing trace lookup -> dashboard

Works with a Starlette/FastAPI TestClient or an httpx.Client(base_url=...). Everything created is labeled seeded_demo.
"""
from __future__ import annotations

import json
import sys
import time
from typing import Any

ADAPTERS = {"llm": "mock-llm", "rag": "mock-rag", "agent": "mock-agent"}


def _wait(client: Any, headers: dict[str, str], experiment_id: str, wait_seconds: float) -> dict[str, Any]:
    deadline = time.time() + wait_seconds
    while True:
        e = client.get(f"/api/experiments/{experiment_id}", headers=headers).json()
        if e["status"] in ("completed", "failed", "cancelled") or time.time() > deadline:
            return e  # type: ignore[no-any-return]
        time.sleep(0.25)


def _check(r: Any, ok: tuple[int, ...] = (200, 201, 202)) -> Any:
    if r.status_code not in ok:
        raise RuntimeError(f"{r.request.method} {r.request.url} -> {r.status_code}: {r.text[:300]}")
    return r.json()


def run_demo(client: Any, headers: dict[str, str], app_type: str = "agent", wait_seconds: float = 120,
             baseline_accuracy: float = 1.0, candidate_accuracy: float = 0.4, seed: int = 7,
             run_tag: str = "") -> dict[str, Any]:
    adapter = ADAPTERS[app_type]
    seeded = _check(client.post("/api/demo/seed", headers=headers))
    dataset = next(d for d in seeded["datasets"] if d["application_type"] == app_type)

    def experiment(name: str, accuracy: float, label: str, baseline_id: str | None) -> dict[str, Any]:
        body = {"name": name + run_tag, "dataset_id": dataset["id"], "source": "seeded_demo", "seed": seed,
                "application": {"adapter": adapter, "label": label, "model": "mock-model", "prompt_version": "demo",
                                "params": {"accuracy": accuracy}},
                "run_config": {"workers": 2, "max_retries": 1}}
        if baseline_id:
            body["baseline_experiment_id"] = baseline_id
        e = _check(client.post("/api/experiments", headers=headers, json=body))
        _check(client.post(f"/api/experiments/{e['id']}/run", headers=headers))
        return _wait(client, headers, e["id"], wait_seconds)

    baseline = experiment("demo baseline", baseline_accuracy, f"{adapter}-v1-good", None)
    candidate = experiment("demo degraded candidate", candidate_accuracy, f"{adapter}-v2-degraded", baseline["id"])
    comparison = _check(client.get(f"/api/experiments/{candidate['id']}/comparison", headers=headers))
    regs = _check(client.get("/api/regressions", headers=headers))
    report = next((r for r in regs["items"] if r["candidate_experiment_id"] == candidate["id"]), None)
    fails = _check(client.get(f"/api/experiments/{candidate['id']}/results?passed=false&limit=200", headers=headers))
    affected = comparison["affected_cases"]
    # prefer a failing case whose trace has an attributable error span; fall back to any failing trace
    pick = None
    for a in affected:
        t = _check(client.get(f"/api/traces/{a['candidate_trace_id']}", headers=headers))
        if t["root_cause"] and t["root_cause"].get("tool_name"):
            pick = t  # a real failing tool call, attributable to an agent
            break
        if t["root_cause"] and pick is None:
            pick = t  # fallback: evaluation-gate failure on the workflow root span
    if pick is None and fails["items"]:
        pick = _check(client.get(f"/api/traces/{fails['items'][0]['trace_id']}", headers=headers))
    lookup = _check(client.get(f"/api/traces?trace_id={pick['trace_id']}", headers=headers))["items"][0] if pick else None
    dashboard = _check(client.get("/api/dashboard/summary", headers=headers))
    return {
        "dataset": dataset, "baseline": baseline, "candidate": candidate, "comparison": comparison,
        "regression_report_id": report["id"] if report else None, "failed_cases": fails["total"],
        "failing_trace": pick, "trace_lookup": lookup, "dashboard": dashboard,
    }


def summarize(out: dict[str, Any]) -> dict[str, Any]:
    def m(e: dict[str, Any], n: str) -> Any:
        return next((x["value"] for x in e["metrics"] if x["name"] == n), None)

    c = out["comparison"]
    t = out["failing_trace"] or {}
    return {
        "dataset_id": out["dataset"]["id"], "dataset_version": out["baseline"]["dataset_version"],
        "baseline_experiment_id": out["baseline"]["id"], "candidate_experiment_id": out["candidate"]["id"],
        "regression_report_id": out["regression_report_id"], "verdict": c["verdict"], "severity": c["severity"],
        "baseline_pass_rate": m(out["baseline"], "pass_rate"), "candidate_pass_rate": m(out["candidate"], "pass_rate"),
        "baseline_hallucination": m(out["baseline"], "hallucination"),
        "candidate_hallucination": m(out["candidate"], "hallucination"),
        "baseline_results_digest": out["baseline"]["results_digest"],
        "candidate_results_digest": out["candidate"]["results_digest"],
        "regressed_metrics": [x["metric"] for x in c["metrics"] if x["status"] == "regressed"],
        "flips": c["flips"], "failed_cases_in_candidate": out["failed_cases"],
        "failing_trace_id": t.get("trace_id"), "failing_trace_status": t.get("status"),
        "root_cause": t.get("root_cause"), "trace_span_count": t.get("span_count"),
        "dashboard": {k: out["dashboard"][k] for k in ("data_source", "regression_count", "avg_quality_score",
                                                       "hallucination_rate", "llm_requests", "active_alerts")}
        | {"experiments": out["dashboard"]["experiments"], "traces": out["dashboard"]["traces"]},
    }


def main() -> None:
    import argparse

    import httpx

    ap = argparse.ArgumentParser(description="AgentLens end-to-end demo over HTTP")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--type", default="agent", choices=["llm", "rag", "agent"])
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    with httpx.Client(base_url=a.base_url, timeout=60) as c:
        out = run_demo(c, {"X-API-Key": a.api_key}, a.type, run_tag=a.tag)
    print(json.dumps(summarize(out), indent=2, default=str))
    sys.exit(0 if out["comparison"]["verdict"] == "regression" else 1)


if __name__ == "__main__":
    main()
