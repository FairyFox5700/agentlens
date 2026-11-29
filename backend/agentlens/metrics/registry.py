"""Deterministic metric registry."""
from __future__ import annotations

from typing import Any

from agentlens.metrics import agent, rag, ranking, text
from agentlens.metrics.base import Metric


class MetricRegistry:
    def __init__(self) -> None:
        self._metrics: dict[str, Metric] = {}

    def register(self, metric: Metric) -> None:
        if metric.metric_id in self._metrics:
            raise ValueError(f"duplicate metric id {metric.metric_id}")
        self._metrics[metric.metric_id] = metric

    def get(self, metric_id: str) -> Metric:
        return self._metrics[metric_id]

    def ids(self) -> list[str]:
        return sorted(self._metrics)

    def for_application_type(self, app_type: str) -> list[Metric]:
        return [m for _, m in sorted(self._metrics.items()) if app_type in m.supported_application_types]

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "evaluator_id": m.evaluator_id,
                "evaluator_name": m.evaluator_name,
                "description": m.description,
                "supported_application_types": list(m.supported_application_types),
                "input_schema": m.input_schema,
                "output_schema": m.output_schema,
                "direction": m.direction,
                "deterministic": m.deterministic,
                "threshold": m.threshold,
            }
            for _, m in sorted(self._metrics.items())
        ]


def _build() -> MetricRegistry:
    r = MetricRegistry()
    for cls in (
        text.ExactMatch, text.Contains, text.TokenF1, text.LexicalCosine,
        ranking.RecallAtK, ranking.PrecisionAtK, ranking.HitRateAtK, ranking.MeanReciprocalRank, ranking.NdcgAtK,
        rag.Hallucination, rag.Groundedness, rag.CitationAccuracy, rag.ContextPrecision, rag.ContextRecall,
        agent.TaskCompletion, agent.ToolSelectionAccuracy, agent.ToolArgumentCorrectness,
        agent.ToolExecutionSuccess, agent.UnnecessaryToolCalls, agent.AgentDecisionCorrectness,
        agent.WorkflowCompletion, agent.ApprovalCompliance, agent.ErrorRecovery, agent.PolicyViolations,
    ):
        r.register(cls())
    return r


default_registry = _build()
