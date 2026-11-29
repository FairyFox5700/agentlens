"""Slice 1: registry, aggregation (reliability + cost), percentile convention."""
import pytest

from agentlens.metrics.aggregate import cost_estimate, percentile, reliability_summary
from agentlens.metrics.registry import default_registry


def test_registry_contains_required_metrics():
    ids = set(default_registry.ids())
    required = {
        "exact_match", "token_f1", "contains", "recall_at_k", "precision_at_k", "mrr", "ndcg_at_k",
        "hit_rate_at_k", "context_precision", "context_recall", "groundedness", "hallucination",
        "citation_accuracy", "task_completion", "tool_selection", "tool_argument_correctness",
        "tool_execution_success", "unnecessary_tool_calls", "agent_decision_correctness",
        "workflow_completion", "approval_compliance", "error_recovery", "policy_violations",
    }
    assert required <= ids, required - ids


def test_registry_filters_by_application_type_and_rejects_duplicates():
    rag = {m.metric_id for m in default_registry.for_application_type("rag")}
    assert "recall_at_k" in rag and "tool_selection" not in rag
    agent = {m.metric_id for m in default_registry.for_application_type("agent")}
    assert "tool_selection" in agent and "recall_at_k" not in agent
    with pytest.raises(ValueError):
        default_registry.register(default_registry.get("exact_match"))
    with pytest.raises(KeyError):
        default_registry.get("nope")


def test_registry_describe_is_serializable():
    d = default_registry.describe()
    assert all({"evaluator_id", "evaluator_name", "description", "supported_application_types", "input_schema",
                "output_schema", "direction"} <= set(x) for x in d)


def test_percentile_nearest_rank():
    vals = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    assert percentile(vals, 50) == 50
    assert percentile(vals, 95) == 100
    assert percentile(vals, 99) == 100
    assert percentile([7], 95) == 7
    assert percentile([], 95) is None


def test_reliability_summary():
    rows = [
        {"status": "ok", "latency_ms": 100, "retries": 0},
        {"status": "ok", "latency_ms": 200, "retries": 1},
        {"status": "error", "latency_ms": 300, "retries": 2},
        {"status": "timeout", "latency_ms": 400, "retries": 0},
    ]
    s = reliability_summary(rows)
    assert s["success_rate"] == 0.5
    assert s["failure_rate"] == 0.25
    assert s["timeout_rate"] == 0.25
    assert s["retry_rate"] == 0.5  # 2 of 4 executions needed >=1 retry
    assert s["avg_latency_ms"] == 250
    assert s["p50_latency_ms"] == 200 and s["p95_latency_ms"] == 400 and s["p99_latency_ms"] == 400
    assert s["samples"] == 4


def test_reliability_empty():
    assert reliability_summary([])["samples"] == 0
    assert reliability_summary([])["success_rate"] is None


def test_cost_estimate_requires_configured_pricing():
    pricing = {"mock-model": {"input_per_1k": 1.0, "output_per_1k": 2.0}}
    assert cost_estimate("mock-model", 1000, 500, pricing) == pytest.approx(2.0)
    assert cost_estimate("unpriced", 1000, 500, pricing) is None  # never invent prices
    assert cost_estimate("mock-model", 1000, 500, None) is None
