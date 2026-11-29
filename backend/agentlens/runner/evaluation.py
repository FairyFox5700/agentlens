"""Run configured deterministic metrics on one case and decide pass/fail from gate metrics."""
from __future__ import annotations

from typing import Any

from agentlens.domain import AppResult, TestCaseData
from agentlens.metrics.base import EvalContext
from agentlens.metrics.registry import default_registry

DEFAULTS: dict[str, dict[str, Any]] = {
    "llm": {"metrics": ["exact_match", "token_f1", "contains", "lexical_cosine"], "gate": ["exact_match"]},
    "rag": {"metrics": ["recall_at_k", "precision_at_k", "hit_rate_at_k", "mrr", "ndcg_at_k", "context_precision",
                        "context_recall", "groundedness", "hallucination", "citation_accuracy", "contains", "token_f1"],
            "gate": ["contains", "hallucination", "recall_at_k", "citation_accuracy"]},
    "agent": {"metrics": ["task_completion", "tool_selection", "tool_argument_correctness", "tool_execution_success",
                          "unnecessary_tool_calls", "agent_decision_correctness", "workflow_completion",
                          "approval_compliance", "error_recovery", "policy_violations"],
              "gate": ["task_completion", "workflow_completion", "tool_selection", "tool_argument_correctness",
                       "approval_compliance", "policy_violations", "agent_decision_correctness"]},
}


def default_eval_config(app_type: str) -> dict[str, Any]:
    d = DEFAULTS[app_type]
    return {"metrics": list(d["metrics"]), "gate": list(d["gate"]), "params": {"k": 3}}


def evaluate_case(case: TestCaseData, result: AppResult, app_type: str, cfg: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    if result.status != "ok":
        return {}, False
    ctx = EvalContext(params=dict(cfg.get("params", {})))
    scores: dict[str, Any] = {}
    gate_ids = set(cfg.get("gate", []))
    passed = True
    for mid in cfg["metrics"]:
        m = default_registry.get(mid)
        r = m.evaluate(case, result, ctx)
        scores[r.metric_name] = r.model_dump()
        scores[r.metric_name]["metric_id"] = mid
        if mid in gate_ids and r.passed is False:
            passed = False
    return scores, passed
