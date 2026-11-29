"""Pure regression-detection engine: no DB access, deterministic for the same inputs."""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

DEFAULT_POLICY: dict[str, Any] = {
    "min_samples": 30,            # both experiments need at least this many evaluated cases to reach a verdict
    "alpha": 0.05,                # significance level for the paired z-test
    "quality_abs_drop": 0.05,     # higher-is-better metrics: regression if candidate <= baseline - this
    "lower_better_abs_increase": 0.05,  # lower-is-better rate metrics (hallucination, failure rate, ...)
    "latency_rel_increase": 0.20,  # latency metrics: regression if (cand-base)/base >= this
    "token_rel_increase": 0.25,    # token / call / cost metrics
    "gate_latency": False,         # if True latency regressions also produce a 'regression' verdict
    "gate_cost": False,            # same for token/cost
    "require_significance": False,  # if True a regression verdict needs a significant paired test
    "metric_overrides": {},        # {"exact_match": {"abs": 0.1}, "p95_latency_ms": {"rel": 0.5}}
}
EPS = 1e-9
COST_NAMES = {"total_tokens", "input_tokens_total", "output_tokens_total", "model_calls", "estimated_cost_usd",
              "cost_per_successful_task"}
GATED_RELIABILITY = {"success_rate", "failure_rate", "timeout_rate"}


def merge_policy(custom: dict[str, Any] | None) -> dict[str, Any]:
    p = {**DEFAULT_POLICY, **(custom or {})}
    p["metric_overrides"] = dict(p.get("metric_overrides") or {})
    return p


def metric_category(name: str) -> str:
    if name.endswith("_latency_ms"):
        return "latency"
    if name in COST_NAMES:
        return "cost"
    return "quality"


def _normal_sf2(z: float) -> float:
    """Two-sided p-value for a standard normal statistic."""
    return math.erfc(abs(z) / math.sqrt(2.0))


def paired_z_test(base: Sequence[float], cand: Sequence[float]) -> dict[str, Any]:
    """Paired z-test on per-case differences (cand - base), normal approximation. Needs >= 2 pairs."""
    n = min(len(base), len(cand))
    if n < 2:
        return {"n": n, "mean_diff": None, "se": None, "z": None, "p_value": None, "ci95": None}
    d = [c - b for b, c in zip(base[:n], cand[:n], strict=True)]
    mean = sum(d) / n
    var = sum((x - mean) ** 2 for x in d) / (n - 1)
    se = math.sqrt(var / n)
    if se == 0.0:
        p = 1.0 if abs(mean) < EPS else 0.0
        return {"n": n, "mean_diff": mean, "se": 0.0, "z": None, "p_value": p, "ci95": [mean, mean]}
    z = mean / se
    return {"n": n, "mean_diff": mean, "se": se, "z": z, "p_value": _normal_sf2(z),
            "ci95": [mean - 1.96 * se, mean + 1.96 * se]}


def compare_metric(name: str, baseline: float | None, candidate: float | None, direction: str,
                   base_vals: Sequence[float] | None, cand_vals: Sequence[float] | None, n: int,
                   policy: dict[str, Any]) -> dict[str, Any]:
    cat = metric_category(name)
    ov = (policy.get("metric_overrides") or {}).get(name, {})
    if cat == "latency":
        rule, tol = "relative", float(ov.get("rel", policy["latency_rel_increase"]))
    elif cat == "cost":
        rule, tol = "relative", float(ov.get("rel", policy["token_rel_increase"]))
    elif direction == "higher":
        rule, tol = "absolute", float(ov.get("abs", policy["quality_abs_drop"]))
    else:
        rule, tol = "absolute", float(ov.get("abs", policy["lower_better_abs_increase"]))
    out: dict[str, Any] = {"metric": name, "baseline": baseline, "candidate": candidate, "delta": None,
                           "relative_change": None, "direction": direction, "category": cat, "rule": rule,
                           "tolerance": tol, "status": "not_comparable", "significant": False, "p_value": None,
                           "ci95": None, "n": n}
    if baseline is None or candidate is None:
        return out
    delta = candidate - baseline
    out["delta"] = delta
    out["relative_change"] = (delta / baseline) if baseline not in (0, 0.0) else None
    if n < int(policy["min_samples"]):
        out["status"] = "insufficient_data"
        return out
    worse = -delta if direction == "higher" else delta  # positive = got worse
    if rule == "absolute":
        magnitude = worse
    else:
        if baseline == 0:
            magnitude = math.inf if worse > 0 else (-math.inf if worse < 0 else 0.0)
        else:
            magnitude = worse / abs(baseline)
    if magnitude >= tol - EPS:
        status = "regressed"
    elif -magnitude >= tol - EPS:
        status = "improved"
    else:
        status = "unchanged"
    out["status"] = status
    if status != "unchanged" and base_vals is not None and cand_vals is not None:
        t = paired_z_test(base_vals, cand_vals)
        out["p_value"], out["ci95"] = t["p_value"], t["ci95"]
        out["significant"] = t["p_value"] is not None and t["p_value"] < float(policy["alpha"])
    return out


def _flatten(d: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
    else:
        out[prefix] = d
    return out


def config_diff(a: dict[str, Any], b: dict[str, Any]) -> dict[str, list[Any]]:
    fa, fb = _flatten(a), _flatten(b)
    return {k: [fa.get(k), fb.get(k)] for k in sorted(set(fa) | set(fb)) if fa.get(k) != fb.get(k)}


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.3f}"


def explain(metrics: list[dict[str, Any]], diff: dict[str, Any]) -> tuple[list[str], list[str]]:
    reg = [m for m in metrics if m["status"] == "regressed"]
    imp = [m for m in metrics if m["status"] == "improved"]
    expl: list[str] = []
    todo: list[str] = []

    def line(m: dict[str, Any]) -> str:
        return f"{m['metric']} {_fmt(m['baseline'])} -> {_fmt(m['candidate'])}"

    retrieval = [m for m in reg if m["metric"].split("@")[0] in ("recall", "precision", "hit_rate", "mrr", "ndcg")
                 or m["metric"].startswith("context_")]
    halluc = [m for m in reg if m["metric"] in ("hallucination", "groundedness", "citation_accuracy")]
    agent = [m for m in reg if m["metric"] in ("tool_selection", "tool_argument_correctness", "workflow_completion",
                                                "unnecessary_tool_calls", "tool_execution_success", "task_completion",
                                                "agent_decision_correctness")]
    policy = [m for m in reg if m["metric"] in ("approval_compliance", "policy_violations")]
    latency = [m for m in reg if m["category"] == "latency"]
    cost = [m for m in reg if m["category"] == "cost"]
    rel = [m for m in reg if m["metric"] in ("failure_rate", "timeout_rate", "success_rate")]
    used = {id(m) for m in retrieval + halluc + agent + policy + latency + cost + rel}
    quality = [m for m in reg if id(m) not in used]
    if quality:
        expl.append("Answer quality degraded: " + "; ".join(line(m) for m in quality))
        todo.append("Open the affected cases (pass->fail) and compare baseline vs candidate outputs side by side.")
    if retrieval:
        expl.append("Retrieval deteriorated: " + "; ".join(line(m) for m in retrieval))
        todo.append("Inspect retriever spans of affected traces: check returned document ids against expected_documents.")
    if halluc:
        expl.append("Hallucination / grounding worsened (hallucination rate up or groundedness down): "
                    + "; ".join(line(m) for m in halluc))
        todo.append("Review the claim-level evidence on hallucination scores; check for unsupported or contradicted claims "
                    "and fabricated citations.")
    if agent:
        expl.append("Agent tool use degraded: " + "; ".join(line(m) for m in agent))
        todo.append("Open failing traces and identify the first error span: wrong tool, wrong arguments, or tool crash.")
    if policy:
        expl.append("Policy / approval compliance worsened: " + "; ".join(line(m) for m in policy))
        todo.append("Audit calls to disallowed tools and approval-required tools executed without a granted approval.")
    if rel:
        expl.append("Reliability worsened: " + "; ".join(line(m) for m in rel))
        todo.append("Check error and timeout spans; look for upstream tool failures or retries.")
    if latency:
        expl.append("Latency increased: " + "; ".join(line(m) for m in latency))
        todo.append("Compare span durations between the runs to find the slower operation.")
    if cost:
        expl.append("Token / call consumption increased: " + "; ".join(line(m) for m in cost))
        todo.append("Check prompt length and the number of model calls per case.")
    if imp and not reg:
        expl.append("Improved: " + "; ".join(line(m) for m in imp))
    if diff.get("app_config"):
        keys = ", ".join(f"{k} {v[0]!r}->{v[1]!r}" for k, v in diff["app_config"].items())
        expl.append(f"Application configuration differs between the runs (possible cause): {keys}")
        todo.append("Revert or bisect the changed application settings (model, prompt version, parameters).")
    if reg and not expl:
        expl.append("Metrics regressed: " + "; ".join(line(m) for m in reg))
    return expl, todo


def build_report(*, candidate: dict[str, Any], baseline: dict[str, Any], cand_metrics: list[dict[str, Any]],
                 base_metrics: list[dict[str, Any]], cand_results: list[dict[str, Any]],
                 base_results: list[dict[str, Any]], policy: dict[str, Any] | None) -> dict[str, Any]:
    pol = merge_policy(policy)
    bm = {m["name"]: m for m in base_metrics}
    cm = {m["name"]: m for m in cand_metrics}
    brs = {r["case_id"]: r for r in base_results}
    crs = {r["case_id"]: r for r in cand_results}
    common = sorted(set(brs) & set(crs))
    n_base, n_cand = len(base_results), len(cand_results)
    n = min(n_base, n_cand)

    def per_case(name: str) -> tuple[list[float], list[float]]:
        a: list[float] = []
        b: list[float] = []
        for cid in common:
            if name == "pass_rate":
                x, y = float(brs[cid]["passed"]), float(crs[cid]["passed"])
            else:
                sx = (brs[cid].get("scores") or {}).get(name, {}).get("score")
                sy = (crs[cid].get("scores") or {}).get(name, {}).get("score")
                if sx is None or sy is None:
                    continue
                x, y = float(sx), float(sy)
            a.append(x)
            b.append(y)
        return a, b

    kind_rank = {"summary": 0, "deterministic": 1, "reliability": 2, "cost": 3}
    names = sorted((set(bm) & set(cm)), key=lambda k: (kind_rank.get(cm[k]["kind"], 9), k))
    metrics = []
    for name in names:
        direction = cm[name]["direction"]
        bv = cv = None
        if cm[name]["kind"] in ("summary", "deterministic"):
            bv, cv = per_case(name)
        c = compare_metric(name, bm[name]["value"], cm[name]["value"], direction, bv, cv, n, pol)
        c["kind"] = cm[name]["kind"]
        metrics.append(c)

    flips = {"pass_to_fail": 0, "fail_to_pass": 0, "unchanged": 0}
    affected: list[dict[str, Any]] = []
    for cid in common:
        b, c = brs[cid], crs[cid]
        if b["passed"] and not c["passed"]:
            flips["pass_to_fail"] += 1
            failed_metrics = sorted(k for k, v in (c.get("scores") or {}).items() if v.get("passed") is False)
            affected.append({"case_id": cid, "baseline_passed": True, "candidate_passed": False,
                             "baseline_trace_id": b.get("trace_id"), "candidate_trace_id": c.get("trace_id"),
                             "failed_metrics": failed_metrics, "candidate_status": c.get("status"),
                             "candidate_error": c.get("error")})
        elif not b["passed"] and c["passed"]:
            flips["fail_to_pass"] += 1
        else:
            flips["unchanged"] += 1

    def gated(m: dict[str, Any]) -> bool:
        if m["category"] == "latency":
            return bool(pol["gate_latency"])
        if m["category"] == "cost":
            return bool(pol["gate_cost"])
        return m["kind"] in ("summary", "deterministic") or m["metric"] in GATED_RELIABILITY

    g_reg = [m for m in metrics if m["status"] == "regressed" and gated(m)]
    g_imp = [m for m in metrics if m["status"] == "improved" and gated(m)]
    warnings = [f"{m['metric']} regressed ({m['baseline']} -> {m['candidate']}) but is not a gated metric"
                for m in metrics if m["status"] == "regressed" and not gated(m)]
    if pol["require_significance"]:
        confirmed = [m for m in g_reg if m["significant"]]
    else:
        confirmed = g_reg

    if n < int(pol["min_samples"]):
        verdict = "inconclusive"
        reason = (f"Sample size {n} is below the minimum of {pol['min_samples']} evaluated cases; "
                  "no significance or regression is claimed.")
    elif confirmed:
        verdict = "regression"
        reason = "Gated metrics regressed beyond threshold: " + ", ".join(m["metric"] for m in confirmed)
    elif g_imp:
        verdict = "improvement"
        reason = "Gated metrics improved beyond threshold: " + ", ".join(m["metric"] for m in g_imp)
    else:
        verdict = "no_change"
        reason = "No gated metric moved beyond its threshold."

    severity = "none"
    if verdict == "regression":
        pr = next((m for m in metrics if m["metric"] == "pass_rate"), None)
        frac = flips["pass_to_fail"] / max(len(common), 1)
        if (pr and pr["delta"] is not None and -pr["delta"] >= 0.25) or frac >= 0.25:
            severity = "critical"
        elif any(m["significant"] for m in confirmed):
            severity = "major"
        else:
            severity = "minor"
    elif warnings:
        severity = "minor"

    diff = {"app_config": config_diff(baseline["app_config"], candidate["app_config"]),
            "eval_config": config_diff(baseline["eval_config"], candidate["eval_config"]),
            "seed": [baseline["seed"], candidate["seed"]] if baseline["seed"] != candidate["seed"] else None}
    expl, todo = explain(metrics, diff) if verdict in ("regression", "improvement") or warnings else ([], [])
    if verdict == "inconclusive":
        todo = ["Run more cases (or a larger dataset version) before drawing conclusions."]
    return {
        "candidate_experiment_id": candidate["id"], "baseline_experiment_id": baseline["id"],
        "dataset_id": candidate["dataset_id"], "dataset_version": candidate["dataset_version"],
        "application_type": candidate["application_type"],
        "verdict": verdict, "verdict_reason": reason, "severity": severity, "policy": pol,
        "sample_sizes": {"baseline": n_base, "candidate": n_cand}, "metrics": metrics, "flips": flips,
        "affected_cases": affected, "config_diff": diff, "potential_explanation": expl,
        "recommended_investigation": todo, "warnings": warnings,
        "statistics": {"test": "paired z-test (normal approximation) on per-case score differences",
                       "alpha": pol["alpha"], "min_samples": pol["min_samples"], "paired_cases": len(common)},
    }
